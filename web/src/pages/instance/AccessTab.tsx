// The Access tab of an instance's page (pages/Instance.tsx): the Odoo sign-in, the database password shown for a
// moment, and the instance's access rules.

import { KeyRound } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "@/api/client";
import { useAccount, useCredentials } from "@/api/queries";
import { type Instance } from "@/api/types";
import { Button, CopyField } from "@/components/app/basics";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/instance";
import credential from "@/i18n/credential";
import { pathPart } from "@/lib/path-part";
import { kindOf } from "@/lib/runs";
import { NewPassword } from "./NewPassword";

/** What a read gives back, kept only in this component's state: it is dropped after a short time and on leaving. */
const HIDE_AFTER_SECONDS = 30;

function Revealed({ value, onHide }: { value: string; onHide: () => void }) {
  const t = useT(credential).access;
  const [left, setLeft] = useState(HIDE_AFTER_SECONDS);
  useEffect(() => {
    const tick = window.setInterval(() => setLeft((n) => n - 1), 1000);
    return () => window.clearInterval(tick);
  }, []);
  useEffect(() => {
    if (left <= 0) onHide();
  }, [left, onHide]);
  useEffect(() => {
    // leaving the tab or the page hides it too
    const away = () => document.hidden && onHide();
    document.addEventListener("visibilitychange", away);
    return () => document.removeEventListener("visibilitychange", away);
  }, [onHide]);
  return (
    <div className="stack">
      <CopyField value={value} secret />
      <span className="xsmall faint">
        {t.hidesIn(Math.max(left, 0))}{" "}
        <Button size="sm" variant="ghost" onClick={onHide}>
          {t.hideNow}
        </Button>
      </span>
    </div>
  );
}

export function AccessTab({ instance, openJob }: { instance: Instance; openJob: (id: string) => void }) {
  const t = useT(words).access;
  const k = useT(credential).access;
  const { data: account } = useAccount();
  const { data } = useCredentials(instance.name, true);
  const [value, setValue] = useState<{ kind: "admin" | "master"; secret: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [reason, setReason] = useState("incident");
  const [reference, setReference] = useState("");
  const isSuper = account?.role === "super_admin";
  // reading a password needs "Confirm it's you": the server asks for it, the shared dialog opens and the read is sent
  // again (api/client.ts). Nothing typed here is a password.
  const read = async (kind: "admin" | "master") => {
    setProblem(null);
    try {
      const body = kind === "master" ? { reason, reference } : {};
      const got = await api.post<{ admin_password?: string; master_password?: string }>(
        `/instances/${pathPart(instance.name)}/${pathPart(kind)}-password/reveal`,
        body,
      );
      const secret = kind === "admin" ? got.admin_password : got.master_password;
      setValue(secret ? { kind, secret } : null);
    } catch (e) {
      setValue(null);
      setProblem(errorText(e) || k.unreadable);
    }
  };
  const hide = useCallback(() => setValue(null), []);
  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <h2>{instance.odoo ? t.title : t.signIn}</h2>
          <span className="spacer" />
          <span className="sub">{t.recorded}</span>
        </div>
        <div className="card-body">
          <dl className="dl">
            <dt>{t.address}</dt>
            <dd>{instance.url ? <CopyField value={instance.url} /> : "—"}</dd>
            <dt>{t.login}</dt>
            <dd>{data ? <CopyField value={data.login} /> : "—"}</dd>
            <dt>{t.password}</dt>
            <dd>
              {value?.kind === "admin" ? (
                <Revealed value={value.secret} onHide={hide} />
              ) : (
                <Button
                  className="h-auto max-w-full whitespace-normal py-1.5"
                  icon={<KeyRound />}
                  onClick={() => void read("admin")}
                >
                  {instance.odoo ? k.showAdmin : k.showAdministrator}
                </Button>
              )}
            </dd>
            {!instance.odoo && (
              <>
                <dt />
                <dd>
                  <NewPassword instance={instance} onStart={hide} openJob={openJob} />
                </dd>
              </>
            )}
            {instance.odoo && (
              <>
                <dt>{t.master}</dt>
                <dd>
                  {isSuper ? (
                    value?.kind === "master" ? (
                      <Revealed value={value.secret} onHide={hide} />
                    ) : (
                      <div className="stack">
                        <select
                          className="input"
                          aria-label={k.reason}
                          value={reason}
                          onChange={(e) => setReason(e.target.value)}
                        >
                          {Object.entries(k.reasons).map(([id, label]) => (
                            <option key={id} value={id}>
                              {label}
                            </option>
                          ))}
                        </select>
                        <Input
                          dir="ltr"
                          placeholder={k.ticket}
                          aria-label={k.ticket}
                          value={reference}
                          onChange={(e) => setReference(e.target.value)}
                        />
                        <Button
                          className="h-auto max-w-full whitespace-normal py-1.5"
                          icon={<KeyRound />}
                          onClick={() => void read("master")}
                        >
                          {k.showMaster}
                        </Button>
                      </div>
                    )
                  ) : (
                    <span className="xsmall faint">{k.masterOnly}</span>
                  )}
                  {isSuper && (
                    <>
                      {" "}
                      <span className="xsmall faint">{t.forManager}</span>
                    </>
                  )}
                </dd>
              </>
            )}
            <dt>{t.ports}</dt>
            <dd className="mono small" dir="ltr">
              {data
                ? Object.entries(data.ports)
                    .map(([name, v]) => `${name} ${v}`)
                    .join(" · ")
                : "—"}
            </dd>
          </dl>
          {data?.admin_password_state === "uncertain" && (
            <p className="sub">{k.uncertain(instance.odoo ? "Odoo" : kindOf(instance))}</p>
          )}
          {data?.admin_password_state === "pending" && <p className="sub">{k.pending}</p>}
          {problem && (
            <p className="sub" role="alert">
              {problem}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
