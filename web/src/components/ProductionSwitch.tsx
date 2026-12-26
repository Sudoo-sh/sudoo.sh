// "Use this branch for production" (GET/POST /projects/<id>/branches/<branch>/production-switch,
// web/v1/branch_flows.py): the production instance keeps its database, files and address and takes this branch's
// code. Opened from the stage dialog, where it is explained side by side with moving the branch's own instance. The
// dialog says every step, the pre-promotion checklist, the warning that only the backup undoes a database change, and
// asks for the project's name typed and a confirmation; "Confirm it's you" comes from the shared dialog
// (api/client.ts) when the server asks for it. When the switch has started, it reminds to set the GitHub default
// branch, with the steps (the panel never changes it).

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Replace } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { Job, ProductionSwitchOffer, ProjectBranch, ProjectDetail } from "@/api/types";
import { PromotionChecklist } from "@/components/PromotionChecklist";
import { Button, Callout, Field, Skeleton, Switch } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import appWords from "@/i18n/app-projects";
import common from "@/i18n/common";
import words from "@/i18n/branch-flows";
import promotionWords from "@/i18n/promotion";
import { pathParts } from "@/lib/path-part";

const path = (project: string, branch: string) =>
  `/projects/${encodeURIComponent(project)}/branches/${pathParts(branch)}/production-switch`;

export function useProductionSwitch(project: string, branch: string, enabled = true) {
  return useQuery({
    queryKey: ["project", project, "production-switch", branch] as const,
    queryFn: () => api.get<ProductionSwitchOffer>(path(project, branch)),
    enabled,
    staleTime: 10_000,
    retry: false,
  });
}

/** The two ways to make a branch production, side by side (inside the stage dialog). */
export function ProductionChoice({ onSwitch }: { onSwitch: () => void }) {
  const t = useT(words).switch;
  return (
    <section className="stack-sm" aria-label={t.chooseTitle} data-testid="production-choice">
      <h3>{t.chooseTitle}</h3>
      <div className="form-grid">
        <div className="card card-body stack-xs">
          <b>{t.moveTitle}</b>
          <p className="small muted">{t.moveText}</p>
        </div>
        <div className="card card-body stack-xs">
          <b>{t.switchTitle}</b>
          <p className="small muted">{t.switchText}</p>
          <div>
            <Button size="sm" icon={<Replace />} onClick={onSwitch}>
              {t.useSwitch}
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}

export function ProductionSwitchDialog({
  project,
  branch,
  onClose,
  onJob,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const t = useT(words).switch;
  const c = useT(common).common;
  const p = useT(promotionWords).check;
  const app = useT(appWords).switch;
  const toast = useToast();
  const query = useProductionSwitch(project.id, branch.name);
  const offer = query.data;
  const [typed, setTyped] = useState("");
  const [understood, setUnderstood] = useState(false);
  const [anyway, setAnyway] = useState(false);
  const [started, setStarted] = useState(false);
  const start = useCall(
    () =>
      api.post<Job>(path(project.id, branch.name), {
        confirm: typed.trim(),
        confirm_production: true,
        ...(anyway ? { promote_anyway: true } : {}),
      }),
    [keys.project(project.id), keys.instances],
  );
  const blocked = Boolean(offer?.checklist?.blocking) && !anyway;
  const ready = Boolean(offer?.available && offer.may) && typed.trim() === project.name && understood && !blocked;
  const production = offer?.production;
  return (
    <Modal
      wide
      title={t.title(branch.name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{started ? c.close : c.cancel}</Button>
          {!started && offer?.available && offer.may && (
            <Button
              variant="danger"
              loading={start.isPending}
              disabled={!ready}
              onClick={() =>
                start.mutate(undefined, {
                  onSuccess: (job) => {
                    setStarted(true);
                    toast("success", t.started);
                    onJob(job.id);
                  },
                  onError: (e) => toast("error", t.notStarted, errorText(e)),
                })
              }
            >
              {t.start}
            </Button>
          )}
        </>
      }
    >
      {query.isPending ? (
        <div className="stack" aria-busy="true" aria-label={t.loading}>
          <Skeleton height={48} />
          <Skeleton height={120} />
        </div>
      ) : query.error ? (
        <Callout tone="warning">
          {t.failed}: {errorText(query.error)}
        </Callout>
      ) : offer && !offer.available ? (
        <Callout tone="info">{offer.reason ? t.reasons[offer.reason] : offer.reason_text}</Callout>
      ) : offer && production ? (
        <div className="stack">
          <p className="small">
            {t.now(production.branch ?? "", production.instance ?? "")}{" "}
            {production.address && t.keeps(production.address)}
          </p>
          <section className="stack-xs">
            <h3>{t.steps}</h3>
            <ol className="small stack-xs">
              {(project.code
                ? [app.step1, app.step2, app.step3(branch.name), app.step4, app.step5]
                : [t.step1, offer.maintenance ? t.step2on : t.step2off, t.step3(branch.name), t.step4, t.step5]
              ).map((step) => (
                <li key={step}>{step}</li>
              ))}
              <li>{t.step6(branch.name)}</li>
            </ol>
            <p className="small muted">{t.rollback}</p>
          </section>
          <Callout tone="warning">{t.warning}</Callout>
          <PromotionChecklist project={project} branch={branch} merge />
          {offer.checklist?.blocking && (
            <div className="stack-xs">
              <Switch checked={anyway} onChange={setAnyway} label={p.promoteAnyway} disabled={started} />
              <p className="small muted">{p.promoteAnywayText}</p>
            </div>
          )}
          {started ? (
            <Callout tone="info">
              <b>{t.reminderTitle}</b> {t.reminderText(branch.name)}
              <ol className="small">
                {t.reminderSteps(branch.name).map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
              <Button asChild size="sm" variant="ghost" icon={<ArrowUpRight />}>
                <a href={offer.default_branch.url} target="_blank" rel="noreferrer">
                  {t.openSettings}
                </a>
              </Button>
            </Callout>
          ) : (
            <>
              <Field label={t.typeName(project.name)}>
                <Input
                  autoComplete="off"
                  spellCheck={false}
                  value={typed}
                  onChange={(e) => setTyped(e.target.value)}
                  aria-invalid={typed !== "" && !project.name.startsWith(typed) ? true : undefined}
                />
              </Field>
              <Switch checked={understood} onChange={setUnderstood} label={t.confirm} />
            </>
          )}
        </div>
      ) : null}
    </Modal>
  );
}
