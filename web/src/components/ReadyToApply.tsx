// A long upgrade that was rehearsed and waits for approval (instances/seamless_upgrade.py, SEAMLESS_LONG_UPGRADE_*):
// "Ready to apply (~N min)" with Apply now and Apply at, on the instance's page. Apply now asks first, then runs the
// upgrade with a short hold (POST /instances/<name>/deploy/apply); Apply at sends a time ({at}), inside the branch's
// deploy windows when it has any; Cancel the time sends {at: null}. A production instance confirms in the request.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, PackageCheck, Zap } from "lucide-react";
import { useId, useState } from "react";
import { api, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { InstanceDeploy } from "@/api/types";
import { Button } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { CommitHash } from "@/components/CommitHash";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/seamless";
import { localToIso } from "@/lib/deploy-windows";
import { dateTime } from "@/lib/format";

const deployKey = (name: string) => [...keys.instance(name), "deploy"] as const;

export function ReadyToApply({
  name,
  production,
  canApply,
  busy,
  repository,
}: {
  repository?: string | null;
  name: string;
  production: boolean;
  canApply: boolean;
  busy: boolean;
}) {
  const t = useT(words).ready;
  const toast = useToast();
  const client = useQueryClient();
  const [dialog, setDialog] = useState<null | "now" | "at">(null);
  const { data } = useQuery({
    queryKey: deployKey(name),
    queryFn: () => api.get<InstanceDeploy>(`/instances/${encodeURIComponent(name)}/deploy`),
    // the instance's own events change while a rehearsal runs or ends: read again then (busy flips)
    refetchInterval: busy ? 5000 : false,
  });
  const apply = useMutation({
    mutationFn: (body: { at?: string | null }) =>
      api.post(`/instances/${encodeURIComponent(name)}/deploy/apply`, {
        ...body,
        ...(production ? { confirm_production: true } : {}),
      }),
    onSuccess: (_answer, body) => {
      toast("success", !("at" in body) ? t.started : body.at ? t.saved : t.cancelled);
      setDialog(null);
      void client.invalidateQueries({ queryKey: deployKey(name) });
      void client.invalidateQueries({ queryKey: keys.instance(name) });
    },
    onError: (failure) => toast("error", t.failed, errorText(failure)),
  });
  const pending = data?.pending_upgrade;
  if (!pending) return null;
  const minutes = Math.max(1, pending.estimate_minutes);
  return (
    <section className="card pad ready-to-apply" data-testid="ready-to-apply" aria-labelledby={`${name}-ready`}>
      <h2 className="ready-head" id={`${name}-ready`}>
        <PackageCheck aria-hidden="true" />
        {t.title(minutes)}
      </h2>
      <p className="small muted">{t.text}</p>
      <p className="ready-facts small">
        <span>
          {t.commits}: <CommitHash sha={pending.previous} repository={repository} /> →{" "}
          <CommitHash sha={pending.target} repository={repository} />
        </span>
        {pending.modules.length > 0 && (
          <span>
            {t.modules}: <bdi dir="ltr">{pending.modules.join(", ")}</bdi>
          </span>
        )}
      </p>
      {pending.apply_at && <p className="small">{t.scheduled(dateTime(pending.apply_at))}</p>}
      {canApply && (
        <div className="row-wrap" style={{ gap: 8 }}>
          <Button variant="primary" icon={<Zap />} disabled={busy} onClick={() => setDialog("now")}>
            {t.applyNow}
          </Button>
          <Button icon={<CalendarClock />} disabled={busy} onClick={() => setDialog("at")}>
            {t.applyAt}
          </Button>
          {pending.apply_at && (
            <Button variant="ghost" loading={apply.isPending} onClick={() => apply.mutate({ at: null })}>
              {t.cancel}
            </Button>
          )}
        </div>
      )}
      {dialog === "now" && (
        <Modal
          title={t.nowTitle}
          description={t.nowText(minutes)}
          onClose={() => setDialog(null)}
          footer={
            <>
              <Button variant="ghost" onClick={() => setDialog(null)}>
                {t.close}
              </Button>
              <Button variant="primary" loading={apply.isPending} onClick={() => apply.mutate({})}>
                {t.confirm}
              </Button>
            </>
          }
        >
          {production ? <p className="small">{t.productionNote}</p> : null}
        </Modal>
      )}
      {dialog === "at" && (
        <ApplyAt pending={apply.isPending} onSend={(at) => apply.mutate({ at })} onClose={() => setDialog(null)} />
      )}
    </section>
  );
}

function ApplyAt({
  pending,
  onSend,
  onClose,
}: {
  pending: boolean;
  onSend: (at: string) => void;
  onClose: () => void;
}) {
  const t = useT(words).ready;
  const id = useId();
  const [when, setWhen] = useState("");
  const at = localToIso(when);
  return (
    <Modal
      title={t.atTitle}
      description={t.atText}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t.close}
          </Button>
          <Button variant="primary" disabled={!at} loading={pending} onClick={() => at && onSend(at)}>
            {t.schedule}
          </Button>
        </>
      }
    >
      <label className="stack-sm" htmlFor={`${id}-when`}>
        <span className="small">{t.when}</span>
        <Input
          id={`${id}-when`}
          type="datetime-local"
          dir="ltr"
          value={when}
          onChange={(e) => setWhen(e.target.value)}
        />
      </label>
    </Modal>
  );
}
