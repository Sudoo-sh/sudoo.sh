import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { ArrowLeft, Fingerprint, KeyRound, LockKeyhole, Mail, ShieldCheck, Smartphone } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, api, errorText, setConfirmHandler } from "@/api/client";
import { keys } from "@/api/queries";
import type { PasskeyCeremony } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import confirmWords from "@/i18n/confirm";
import passkeyWords from "@/i18n/passkeys";
import { watchPresence } from "@/lib/presence";
import { getPasskey, PasskeyPromptError, passkeysSupported } from "@/lib/webauthn";
import { Input } from "@/components/ui/input";
import { Button, Field } from "./app/basics";
import { OtpInput, type CodeResult } from "./app/OtpInput";
import { Modal } from "./app/overlay";

/** GET /session/confirm (web/v1/confirm.py): whether this session is confirmed and the account's methods. How long a
 *  confirmation lasts is never told or shown; `idle_minutes` is for the quiet lock when the person is away. */
export interface ConfirmState {
  confirmed: boolean;
  methods: string[];
  idle_minutes: number;
}
export const confirmKey = ["session-confirm"] as const;
const IDLE_DEFAULT_MINUTES = 5;

const RESEND_SECONDS = 30;
/** The methods shown first, in this order; the rest are under "Other ways". */
const FIRST = ["passkey", "totp", "email", "password"];

/** The methods the server named, that this browser can use, in the order they are offered. */
export function offered(methods: string[], passkeys = passkeysSupported()) {
  const known = methods.filter((m) => m in ICONS && (m !== "passkey" || passkeys));
  const first = FIRST.filter((m) => known.includes(m));
  return { first, other: known.filter((m) => !first.includes(m)) };
}

const ICONS: Record<string, ReactNode> = {
  passkey: <Fingerprint aria-hidden="true" />,
  totp: <Smartphone aria-hidden="true" />,
  email: <Mail aria-hidden="true" />,
  recovery: <KeyRound aria-hidden="true" />,
  password: <LockKeyhole aria-hidden="true" />,
};

/**
 * The host of "Confirm it's you", drawn once next to the router: a sensitive change refused with 403
 * "confirm_required" opens the dialog (api/client.ts) and is sent again once it is confirmed.
 */
export function ConfirmHost() {
  const client = useQueryClient();
  const [asked, setAsked] = useState<{ methods: string[]; resolve: (ok: boolean) => void } | null>(null);
  useEffect(() => {
    setConfirmHandler((methods) => new Promise<boolean>((resolve) => setAsked({ methods, resolve })));
    return () => setConfirmHandler(null);
  }, []);
  // signed in (the session the app already read; nothing is fetched here): the idle limit, and the quiet lock when the
  // person is away (no input for the limit, the tab hidden longer, the computer asleep: lib/presence.ts)
  const signedIn = !!useQuery({ queryKey: keys.session, enabled: false }).data;
  const { data: state } = useQuery({
    queryKey: confirmKey,
    queryFn: () => api.get<ConfirmState>("/session/confirm"),
    staleTime: Infinity,
    enabled: signedIn,
  });
  const idle = useRef(IDLE_DEFAULT_MINUTES);
  idle.current = state?.idle_minutes ?? IDLE_DEFAULT_MINUTES;
  useEffect(() => {
    if (!signedIn) return;
    return watchPresence(
      () => idle.current * 60_000,
      () => lockQuietly(client),
    );
  }, [signedIn, client]);
  if (!asked) return null;
  const finish = (state: ConfirmState | null) => {
    if (state) client.setQueryData(confirmKey, state);
    asked.resolve(state !== null);
    setAsked(null);
  };
  return <ConfirmDialog methods={asked.methods} onClose={() => finish(null)} onDone={finish} />;
}

/** End the confirmation now, without a word to the person (DELETE /session/confirm); a failure changes nothing. */
export async function lockQuietly(client: QueryClient) {
  try {
    await api.del("/session/confirm");
  } catch {
    // signed out meanwhile, or offline: the server ends it on its own (CONFIRM_IDLE_MINUTES)
  }
  client.setQueryData<ConfirmState>(confirmKey, (old) => old && { ...old, confirmed: false });
}

/** Cards for the methods the account has (one only: straight to it), then the chosen method's step. */
export function ConfirmDialog({
  methods,
  onClose,
  onDone,
}: {
  methods: string[];
  onClose: () => void;
  onDone: (state: ConfirmState) => void;
}) {
  const t = useT(confirmWords);
  const c = useT(common).common;
  const { first, other } = offered(methods);
  const all = [...first, ...other];
  const [method, setMethod] = useState<string | null>(all.length === 1 ? all[0]! : null);
  const intro = t.choose;
  return (
    <Modal
      title={
        <span className="confirm-title">
          <ShieldCheck aria-hidden="true" /> {t.title}
        </span>
      }
      description={method ? t.methods[method]?.text : intro}
      onClose={onClose}
      footer={<Button onClick={onClose}>{c.cancel}</Button>}
    >
      <div className="confirm-body">
        {all.length === 0 ? (
          <p className="sub">{t.none}</p>
        ) : method ? (
          <>
            <MethodStep key={method} method={method} onDone={onDone} />
            {all.length > 1 && (
              <Button
                variant="ghost"
                size="sm"
                icon={<ArrowLeft className="flip-rtl" />}
                onClick={() => setMethod(null)}
              >
                {t.otherMethod}
              </Button>
            )}
          </>
        ) : (
          <>
            <Cards methods={first} onPick={setMethod} />
            {other.length > 0 && (
              <>
                <h3 className="confirm-other">{t.otherWays}</h3>
                <Cards methods={other} onPick={setMethod} />
              </>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}

function Cards({ methods, onPick }: { methods: string[]; onPick: (method: string) => void }) {
  const t = useT(confirmWords);
  return (
    <ul className="confirm-cards" role="list">
      {methods.map((m, i) => (
        <li key={m}>
          <button type="button" className="confirm-card" data-method={m} autoFocus={i === 0} onClick={() => onPick(m)}>
            <span className="confirm-card-icon">{ICONS[m]}</span>
            <span className="confirm-card-words">
              <b>{t.methods[m]?.title ?? m}</b>
              <span>{t.methods[m]?.text}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** One method: a passkey prompt, six boxes for a code (sent first for e-mail), or a recovery code or password. */
function MethodStep({ method, onDone }: { method: string; onDone: (state: ConfirmState) => void }) {
  const t = useT(confirmWords);
  const pk = useT(passkeyWords);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shake, setShake] = useState(false);
  const [codeResult, setCodeResult] = useState<CodeResult | null>(null);
  const submit = async (body: Record<string, unknown>) => {
    setBusy(true);
    setError("");
    try {
      const state = await api.post<ConfirmState>("/session/confirm", { method, ...body });
      setCodeResult("success");
      onDone(state);
    } catch (e) {
      setValue("");
      if (e instanceof PasskeyPromptError) setError(pk.prompt[e.problem]);
      else if (e instanceof ApiError && e.status === 400)
        setError(method === "password" ? t.wrongPassword : method === "passkey" ? e.detail : t.wrongCode);
      else setError(errorText(e));
      setCodeResult("error");
      setShake(true);
      setTimeout(() => setShake(false), 350);
      setBusy(false);
    }
  };
  const alert = error ? (
    <p className="confirm-error" role="alert">
      {error}
    </p>
  ) : null;
  if (method === "passkey") {
    const go = async () => {
      setBusy(true);
      setError("");
      try {
        const started = await api.post<PasskeyCeremony>("/session/confirm/passkey/options", {});
        const answer = await getPasskey(started.options);
        await submit({ ceremony: started.ceremony, credential: answer });
      } catch (e) {
        setError(e instanceof PasskeyPromptError ? pk.prompt[e.problem] : errorText(e));
        setBusy(false);
      }
    };
    return (
      <div className="stack">
        <Button variant="primary" icon={<Fingerprint />} loading={busy} onClick={go} autoFocus>
          {busy ? t.passkeyWaiting : t.passkeyGo}
        </Button>
        {alert}
      </div>
    );
  }
  if (method === "totp" || method === "email")
    return (
      <div className="stack">
        {method === "email" ? <EmailSender /> : <p className="sub">{t.appText}</p>}
        <OtpInput
          value={value}
          onChange={(code) => {
            setValue(code);
            if (codeResult) setCodeResult(null);
          }}
          onComplete={(code) => !busy && submit({ code })}
          shake={shake}
          state={codeResult ?? undefined}
          label={t.codeLabel}
        />
        {busy && <p className="sub confirm-checking">{t.checking}</p>}
        {alert}
      </div>
    );
  const secret = method === "password";
  return (
    <form
      className="stack"
      autoComplete="off"
      onSubmit={(e) => {
        e.preventDefault();
        if (value && !busy) void submit(secret ? { password: value } : { code: value });
      }}
    >
      <Field label={secret ? t.passwordLabel : t.recoveryLabel} hint={secret ? undefined : t.recoveryText}>
        <Input
          type={secret ? "password" : "text"}
          className={secret ? undefined : "mono"}
          dir="ltr"
          autoComplete={secret ? "current-password" : "one-time-code"}
          autoFocus
          spellCheck={false}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            if (codeResult) setCodeResult(null);
          }}
          aria-invalid={error ? true : undefined}
          data-code-state={secret ? undefined : (codeResult ?? undefined)}
        />
      </Field>
      {alert}
      <Button type="submit" variant="primary" loading={busy} disabled={!value || busy}>
        {t.confirm}
      </Button>
    </form>
  );
}

/** Sends the e-mailed code when shown, then offers to send it again after RESEND_SECONDS. */
function EmailSender() {
  const t = useT(confirmWords);
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [wait, setWait] = useState(0);
  const started = useRef(false);
  const send = useCallback(async () => {
    setError("");
    setWait(RESEND_SECONDS);
    try {
      const answer = await api.post<{ sent_to?: string }>("/session/confirm/email", {});
      setSentTo(answer.sent_to ?? "");
    } catch (e) {
      setError(errorText(e));
      if (!(e instanceof ApiError && e.status === 429)) setWait(0);
    }
  }, []);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void send();
  }, [send]);
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);
  return (
    <div className="confirm-sent">
      <p className="sub" aria-live="polite">
        {error ? error : sentTo === null ? t.sending : t.sentTo(sentTo)}
      </p>
      <Button variant="ghost" size="sm" disabled={wait > 0} onClick={send}>
        {wait > 0 ? t.sendAgainIn(wait) : t.sendAgain}
      </Button>
    </div>
  );
}
