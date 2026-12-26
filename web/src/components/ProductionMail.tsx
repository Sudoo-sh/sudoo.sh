// A production instance's outgoing mail, in its Settings tab (mailcatcher/production.py): the status line, the switch
// Allowed / Blocked, "Send the queue now" and "Show failed e-mails". Each press opens a dialog with the instance's name
// typed and a reason; the server then asks "Confirm it's you" (api/client.ts) and audit-logs it. Shown only for
// production instances, while the panel has PRODUCTION_MAIL_SWITCH on.

import { ExternalLink, Mail, MailX, Send } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { openThroughPass } from "@/api/access-rules";
import {
  productionMailKey,
  useProductionMail,
  type ProductionMailResult,
  type ProductionMailState,
} from "@/api/production-mail";
import { useCall } from "@/api/queries";
import type { Instance } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/production-mail";
import { ago } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Button, Callout, Field, Switch, Tag } from "./app/basics";
import { Modal, useToast } from "./app/overlay";
import { Input } from "./ui/input";
import { Textarea } from "./ui/textarea";

type Press = "block" | "allow" | "queue";

/** The card; nothing when the panel does not offer it or the instance is not in production. */
export function ProductionMailCard({ instance }: { instance: Instance }) {
  const production = instance.stage === "production";
  const { data } = useProductionMail(instance.name, production);
  const t = useT(words);
  const [press, setPress] = useState<Press | null>(null);
  if (!production || !data?.available || !data.production) return null;
  const blocked = !!data.blocked;
  const figures = data.readable
    ? [t.servers(data.active_servers ?? 0), t.waiting(data.waiting ?? 0), t.failed(data.failed_24h ?? 0)]
    : [];
  const openFailed = () => {
    if (instance.url) openThroughPass(instance.name, instance.url, data.failed_path ?? "/odoo");
  };
  return (
    <section className="card production-mail">
      <div className="card-head">
        <h2 className="row" style={{ gap: 8 }}>
          {blocked ? <MailX size={18} strokeWidth={1.75} /> : <Mail size={18} strokeWidth={1.75} />}
          {t.title}
        </h2>
        <span className="spacer" />
        <Tag tone={blocked ? "negative" : "positive"}>{blocked ? t.blocked : t.allowed}</Tag>
        {data.can_change && (
          <Button
            size="sm"
            variant={blocked ? "primary" : "danger"}
            onClick={() => setPress(blocked ? "allow" : "block")}
          >
            {blocked ? t.allow : t.block}
          </Button>
        )}
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.intro}</p>
        <p className="small" data-testid="production-mail-status">
          {[t.status(blocked), ...figures].join(" · ")}
        </p>
        {!data.readable && <p className="small muted">{t.unreadable}</p>}
        {data.cron_off && <Callout tone="warning">{t.cronOff}</Callout>}
        {blocked && (
          <p className="small">
            {t.blockedBy(data.blocked_by ?? "—", ago(data.blocked_at ?? null), data.reason ?? "")}
          </p>
        )}
        {blocked && data.alert && <Callout tone="warning">{t.overdue(data.alert_hours ?? 0)}</Callout>}
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          {data.can_change && !blocked && !data.cron_off && (
            <Button size="sm" icon={<Send />} onClick={() => setPress("queue")}>
              {t.sendQueue}
            </Button>
          )}
          {instance.url && (
            <Button size="sm" variant="ghost" icon={<ExternalLink />} onClick={openFailed}>
              {t.showFailed}
            </Button>
          )}
        </div>
        {!data.can_change && <p className="xsmall faint">{t.noChange}</p>}
      </div>
      {press && <PressDialog instance={instance} state={data} press={press} onClose={() => setPress(null)} />}
    </section>
  );
}

function PressDialog({
  instance,
  state,
  press,
  onClose,
}: {
  instance: Instance;
  state: ProductionMailState;
  press: Press;
  onClose: () => void;
}) {
  const t = useT(words);
  const d = t.dialog;
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState("");
  const [discard, setDiscard] = useState(false);
  const name = instance.name;
  const send = useCall(() => {
    const base = { confirm_name: typed.trim(), reason: reason.trim() };
    if (press === "queue")
      return api.post<ProductionMailState & { result: ProductionMailResult }>(
        `/instances/${pathPart(name)}/production-mail/send-queue`,
        { ...base, confirm_send: true },
      );
    return api.post<ProductionMailState & { result: ProductionMailResult }>(
      `/instances/${pathPart(name)}/production-mail`,
      {
        ...base,
        blocked: press === "block",
        ...(press === "allow" ? { discard_stale: discard } : {}),
      },
    );
  }, [productionMailKey(name)]);
  const title = press === "block" ? d.blockTitle(name) : press === "allow" ? d.allowTitle(name) : d.queueTitle(name);
  const text = press === "block" ? d.blockText : press === "allow" ? d.allowText : d.queueText;
  const ready = typed.trim() === name && reason.trim().length > 0;
  const submit = () =>
    send.mutate(undefined, {
      onSuccess: (answer) => {
        const result = answer.result ?? {};
        const notes = [
          result.mismatches?.length ? t.done.mismatches(result.mismatches.length) : "",
          result.discarded ? t.done.discarded(result.discarded) : "",
        ].filter(Boolean);
        const done = press === "block" ? t.done.blocked : press === "allow" ? t.done.allowed : t.done.sent;
        toast("success", done, notes.join(" ") || undefined);
        onClose();
      },
      onError: (error) => toast("error", t.done.failed, errorText(error)),
    });
  const waiting = state.waiting ?? 0;
  const stale = state.stale_waiting ?? 0;
  return (
    <Modal
      title={title}
      description={text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{d.cancel}</Button>
          <Button
            variant={press === "allow" ? "primary" : "danger"}
            disabled={!ready}
            loading={send.isPending}
            onClick={submit}
          >
            {press === "block" ? t.block : press === "allow" ? t.allow : t.sendQueue}
          </Button>
        </>
      }
    >
      <div className="stack">
        {press !== "block" && state.readable && (
          <Callout tone={press === "queue" ? "warning" : "info"}>
            {waiting > 0 ? d.oldest(waiting, ago(state.oldest_waiting ?? null)) : d.nothingWaiting}
          </Callout>
        )}
        {press === "allow" && stale > 0 && (
          <Switch
            checked={discard}
            onChange={setDiscard}
            label={d.discard(stale, state.stale_hours ?? 24)}
            hint={d.discardHint}
          />
        )}
        <Field label={d.reason} hint={d.reasonHint}>
          <Textarea value={reason} maxLength={300} rows={2} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <Field label={d.typeName(name)}>
          <Input
            value={typed}
            autoComplete="off"
            spellCheck={false}
            dir="ltr"
            onChange={(e) => setTyped(e.target.value)}
          />
        </Field>
      </div>
    </Modal>
  );
}
