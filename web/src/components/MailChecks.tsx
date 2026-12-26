// Mail checks of an instance (src/sudoo/web/v1/mail_checks.py): a test inbound e-mail into a staging or development
// instance, and production's outgoing mail status.

import { useQuery } from "@tanstack/react-query";
import { MailPlus } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import type { InboundMail, Instance, MailStatus } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/readiness";
import { ago, number } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Button, CopyField, Field } from "./app/basics";
import { useToast } from "./app/overlay";
import { Input } from "./ui/input";
import { Textarea } from "./ui/textarea";

/** Test inbound e-mail: shown on a staging or development instance's Mail tab while MAIL_INBOUND_TEST is on. */
export function InboundMailCard({ instance, canSend }: { instance: Instance; canSend: boolean }) {
  const t = useT(words).inbound;
  const toast = useToast();
  const { data } = useQuery({
    queryKey: ["inbound-mail", instance.name],
    queryFn: () => api.get<InboundMail>(`/instances/${pathPart(instance.name)}/inbound-mail`),
  });
  const [alias, setAlias] = useState("");
  const [from, setFrom] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const send = useCall(() =>
    api.post(`/instances/${pathPart(instance.name)}/inbound-mail`, { alias, from, subject, body }),
  );
  if (!data?.enabled) return null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {data.address && (
          <Field label={t.address}>
            <CopyField value={data.address} />
          </Field>
        )}
        {canSend && (
          <>
            <div className="form-grid">
              <Field label={t.alias} hint={t.aliasHint}>
                <Input dir="ltr" value={alias} onChange={(e) => setAlias(e.target.value)} />
              </Field>
              <Field label={t.from}>
                <Input dir="ltr" type="email" value={from} onChange={(e) => setFrom(e.target.value)} />
              </Field>
            </div>
            <Field label={t.subject}>
              <Input value={subject} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
            </Field>
            <Field label={t.body}>
              <Textarea value={body} onChange={(e) => setBody(e.target.value)} />
            </Field>
            <div>
              <Button
                icon={<MailPlus />}
                disabled={!alias || !from || !subject}
                loading={send.isPending}
                onClick={() =>
                  send.mutate(undefined, {
                    onSuccess: () => toast("success", t.sent),
                    onError: (e) => toast("error", t.notSent, errorText(e)),
                  })
                }
              >
                {t.send}
              </Button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

/** Outgoing mail of a production instance: sent, failed and waiting e-mails, today against the limit, last error. */
export function MailStatusCard({ instance }: { instance: Instance }) {
  const t = useT(words).mailStatus;
  const { data } = useQuery({
    queryKey: ["mail-status", instance.name],
    queryFn: () => api.get<MailStatus>(`/instances/${pathPart(instance.name)}/mail-status`),
    enabled: instance.stage === "production",
    refetchInterval: 60_000,
  });
  if (!data?.enabled) return null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="sub">{t.text(data.days ?? 7)}</span>
      </div>
      <div className="card-body">
        {!data.measured ? (
          <p className="small muted">{t.notMeasured}</p>
        ) : (
          <dl className="dl small">
            <dt>{t.sent}</dt>
            <dd>{number(data.sent)}</dd>
            <dt>{t.failed}</dt>
            <dd className={data.failed ? "bad" : undefined}>{number(data.failed)}</dd>
            <dt>{t.queued}</dt>
            <dd>{number(data.queued)}</dd>
            <dt>{t.today}</dt>
            <dd>{data.daily_limit ? t.todayOf(data.sent_today ?? 0, data.daily_limit) : number(data.sent_today)}</dd>
            <dt>{t.lastError}</dt>
            <dd>
              {data.last_error ? (
                <>
                  {data.last_error.text} <span className="faint">({ago(data.last_error.at)})</span>
                </>
              ) : (
                <span className="faint">{t.noError}</span>
              )}
            </dd>
          </dl>
        )}
      </div>
    </section>
  );
}
