import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, errorText } from "@/api/client";
import { useAccount } from "@/api/queries";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import credential from "@/i18n/credential";
import passkeyWords from "@/i18n/passkeys";
import type { PasskeyCeremony } from "@/api/types";
import { getPasskey, PasskeyPromptError, passkeysSupported } from "@/lib/webauthn";
import { Input } from "@/components/ui/input";
import { Button, Field } from "./app/basics";
import { Modal } from "./app/overlay";

// The two refusals of POST /credential-step-up and its challenge (web/v1/instances.py, credential_gate.py) are 400s with
// these exact messages. Each is shown in its own language beside the field it is about; any other 400 gets the general
// line; every other answer (throttling, no second factor, mail failure) keeps the server's own text.
const WRONG_PASSWORD = "The password is not correct.";
const WRONG_CODE = "The code is not correct, or it has expired.";
export function failure(e: unknown, t: { wrong: string; wrongPassword: string; wrongCode: string }) {
  if (e instanceof ApiError && e.status === 400) {
    if (e.detail === WRONG_PASSWORD) return { field: "password" as const, text: t.wrongPassword };
    if (e.detail === WRONG_CODE) return { field: "code" as const, text: t.wrongCode };
    return { field: "form" as const, text: t.wrong };
  }
  return { field: "form" as const, text: errorText(e) };
}

/**
 * Password and a code from an enrolled second factor, checked by the server (POST /credential-step-up). The password is
 * handed to onDone once, for the request that follows, and is not stored, logged or put in an address.
 */
export function StepUpDialog({ onClose, onDone }: { onClose: () => void; onDone: (password: string) => void }) {
  const t = useT(credential).check;
  const c = useT(common).common;
  const { data: account } = useAccount();
  const enrolled = (account?.second_factors ?? []).filter((f) => f.enrolled).map((f) => f.name);
  const pk = useT(passkeyWords);
  // a passkey first when the account has one and this browser can use it: nothing to type but the password
  const passkey = (account?.passkeys?.count ?? 0) > 0 && passkeysSupported();
  const methods = [
    ...(passkey ? ["passkey"] : []),
    ...enrolled.filter((m) => m === "totp" || m === "email"),
    ...(enrolled.includes("totp") ? ["recovery"] : []),
  ];
  const [method, setMethod] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ field: "password" | "code" | "form"; text: string } | null>(null);
  const [sent, setSent] = useState(false);
  useEffect(() => {
    if (!method && methods.length) setMethod(methods[0]!);
  }, [method, methods]);
  const noPassword = account?.has_password === false;
  const none = account && !noPassword && methods.length === 0 && !(account.passkeys?.count ?? 0);
  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/credential-step-up/challenge", { password });
      setSent(true);
    } catch (e) {
      setError(failure(e, t));
    } finally {
      setBusy(false);
    }
  };
  const confirm = async () => {
    setBusy(true);
    setError(null);
    try {
      if (method === "passkey") {
        const started = await api.post<PasskeyCeremony>("/credential-step-up/passkey/options", {});
        const answer = await getPasskey(started.options);
        await api.post("/credential-step-up/passkey", { password, ceremony: started.ceremony, credential: answer });
      } else await api.post("/credential-step-up", { password, method, code });
      const given = password;
      setCode("");
      setPassword("");
      onDone(given);
    } catch (e) {
      setCode("");
      setError(e instanceof PasskeyPromptError ? { field: "form", text: pk.prompt[e.problem] } : failure(e, t));
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t.title}
      description={noPassword ? t.noPassword : none ? t.noFactor : method === "passkey" ? pk.check.text : t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          {none || noPassword ? null : (
            <Button
              variant="primary"
              loading={busy}
              disabled={busy || !password || (!code && method !== "passkey") || !method}
              onClick={confirm}
            >
              {method === "passkey" ? pk.check.use : t.confirm}
            </Button>
          )}
        </>
      }
    >
      {!none && !noPassword && (
        <form
          className="stack"
          autoComplete="off"
          onSubmit={(e) => {
            e.preventDefault();
            if (password && (code || method === "passkey") && method && !busy) void confirm();
          }}
        >
          <Field label={t.password} error={error?.field === "password" ? error.text : null}>
            <Input
              type="password"
              autoComplete="current-password"
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          {methods.length > 1 && (
            <Field label={t.method}>
              <select className="input" value={method} onChange={(e) => setMethod(e.target.value)}>
                {methods.map((m) => (
                  <option key={m} value={m}>
                    {m === "passkey" ? pk.check.method : (t.methods[m] ?? m)}
                  </option>
                ))}
              </select>
            </Field>
          )}
          {method === "email" && (
            <Button type="button" disabled={busy || !password} onClick={send}>
              {t.sendCode}
            </Button>
          )}
          {error?.field === "form" && (
            <p className="sub" role="alert">
              {error.text}
            </p>
          )}
          {sent && method === "email" && <p className="sub">{t.codeSent}</p>}
          {method !== "passkey" && (
            <Field label={t.code} error={error?.field === "code" ? error.text : null}>
              <Input
                className="mono"
                dir="ltr"
                inputMode={method === "recovery" ? "text" : "numeric"}
                autoComplete="one-time-code"
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </Field>
          )}
        </form>
      )}
    </Modal>
  );
}

/**
 * Ask for the check before a change that needs it: `const password = await check()` gives the typed password once the
 * server accepted the second factor, or null when the person closed the dialog. The dialog is drawn once, from `dialog`.
 */
export function useCheck() {
  const [open, setOpen] = useState(false);
  const waiting = useRef<((password: string | null) => void) | null>(null);
  const finish = useCallback((password: string | null) => {
    const resolve = waiting.current;
    waiting.current = null;
    setOpen(false);
    resolve?.(password);
  }, []);
  const check = useCallback(
    () =>
      new Promise<string | null>((resolve) => {
        waiting.current?.(null);
        waiting.current = resolve;
        setOpen(true);
      }),
    [],
  );
  const dialog = open ? <StepUpDialog onClose={() => finish(null)} onDone={(password) => finish(password)} /> : null;
  return [check, dialog] as const;
}
