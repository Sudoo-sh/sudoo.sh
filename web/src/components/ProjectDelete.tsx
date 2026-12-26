// The project's danger zone (its Settings tab): delete an empty project with its id typed, as before; or, with
// PROJECT_DELETE_WITH_INSTANCES on and a role it allows, the project together with all its instances. That dialog
// lists every instance (production marked), says each is backed up first, asks for the project's name (and
// "production", or a tick, as an instance deletion does) and, for an account without a second factor, a code sent by
// e-mail; "Confirm it's you" opens by itself when the server asks for it (api/client.ts). The deletion is a job:
// its drawer stays open, and the page goes back to Projects when it ends well (lib/project-delete.ts).

import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useCall, useJob } from "@/api/queries";
import type { Job, ProjectDetail } from "@/api/types";
import { Button, Callout, Field, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { JobDrawer } from "@/components/JobDrawer";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/project-delete";
import { pathPart } from "@/lib/path-part";
import { projectKind } from "@/lib/runs";
import {
  deleteMode,
  productionOf,
  withInstancesBody,
  withInstancesReady,
  type DeletionInput,
  type DeletionPlan,
} from "@/lib/project-delete";

const usePlan = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: [...keys.project(id), "deletion"],
    queryFn: () => api.get<DeletionPlan>(`/projects/${pathPart(id)}/deletion`),
    enabled,
  });

export function ProjectDangerZone({ project }: { project: ProjectDetail }) {
  const t = useT(words);
  const said = project.repository ? t : t.alone;
  const total = project.instances.total;
  const plan = usePlan(project.id, true);
  const mode = deleteMode(total, plan.data);
  const [open, setOpen] = useState(false);
  const [jobId, setJobId] = useState<string | null>(null);
  return (
    <section className="card danger-zone">
      <div className="card-head">
        <h2>{t.danger}</h2>
      </div>
      <div className="card-body row-wrap">
        <p className="small muted spacer">
          {mode === "empty" ? said.emptyText : mode === "with" ? said.withText : said.refusedText(total)}
        </p>
        <Button variant="danger" icon={<Trash2 />} disabled={mode === "refused"} onClick={() => setOpen(true)}>
          {mode === "with" ? t.deleteWithInstances : t.deleteProject}
        </Button>
      </div>
      {open && mode === "empty" && <DeleteEmpty project={project} onClose={() => setOpen(false)} />}
      {open && mode === "with" && plan.data && (
        <DeleteWithInstances
          project={project}
          plan={plan.data}
          onClose={() => setOpen(false)}
          onStarted={(job) => {
            setOpen(false);
            setJobId(job.id);
          }}
        />
      )}
      {jobId && <DeletionJob id={jobId} onClose={() => setJobId(null)} />}
    </section>
  );
}

function DeleteEmpty({ project, onClose }: { project: ProjectDetail; onClose: () => void }) {
  const t = useT(words);
  const c = useT(common).common;
  const toast = useToast();
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  const remove = useCall(() => api.del(`/projects/${pathPart(project.id)}`, { confirm: project.id }), [keys.projects]);
  return (
    <Modal
      title={t.title(project.name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Trash2 />}
            disabled={typed !== project.id}
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.deleted);
                  navigate("/projects", { viewTransition: true });
                },
                onError: (e) => toast("error", t.notDeleted, errorText(e)),
              })
            }
          >
            {t.deleteProject}
          </Button>
        </>
      }
    >
      <div className="stack">
        <p className="small muted">{(project.repository ? t : t.alone).emptyText}</p>
        <Field label={<>{t.typeId(<code key="id">{project.id}</code>)}</>}>
          <Input dir="ltr" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}

function DeleteWithInstances({
  project,
  plan,
  onClose,
  onStarted,
}: {
  project: ProjectDetail;
  plan: DeletionPlan;
  onClose: () => void;
  onStarted: (job: Job) => void;
}) {
  const t = useT(words);
  const c = useT(common).common;
  const toast = useToast();
  const [input, setInput] = useState<DeletionInput>({ name: "", stage: "", productionTicked: false, code: "" });
  const [sentTo, setSentTo] = useState<string | null>(null);
  const production = productionOf(plan);
  const unfinished = plan.instances.filter((instance) => instance.unfinished).map((instance) => instance.name);
  const remove = useCall(
    () => api.del<Job>(`/projects/${pathPart(project.id)}`, withInstancesBody(plan, project.name, input)),
    [keys.project(project.id)],
  );
  const send = useCall(() => api.post<{ sent_to: string }>(`/projects/${pathPart(project.id)}/deletion/code`));
  const set = (change: Partial<DeletionInput>) => setInput((value) => ({ ...value, ...change }));
  return (
    <Modal
      wide
      title={t.title(project.name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Trash2 />}
            disabled={!withInstancesReady(plan, project.name, input)}
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: (job) => {
                  toast("success", t.started, t.startedText);
                  onStarted(job);
                },
                onError: (e) => toast("error", t.notDeleted, errorText(e)),
              })
            }
          >
            {t.deleteWithInstances}
          </Button>
        </>
      }
    >
      <div className="stack project-delete">
        <p className="small muted">{t.withText}</p>
        {plan.blockers.length > 0 && (
          <Callout tone="warning">
            <strong>{t.blocked}</strong>: {plan.blockers.join("; ")}
          </Callout>
        )}
        <div className="stack-sm">
          <h3 className="small">{t.listTitle(plan.instances.length)}</h3>
          <ul className="project-delete-list" aria-label={t.listTitle(plan.instances.length)}>
            {plan.instances.map((instance) => (
              <li key={instance.name} data-production={instance.production || undefined}>
                <span className="name" dir="ltr">
                  {instance.name}
                </span>
                <span className="muted small" dir="ltr">
                  {instance.branch || (project.odoo ? t.noBranch : projectKind(project))}
                </span>
                <span className="tags">
                  {instance.production && <Tag tone="negative">{t.production}</Tag>}
                  {instance.blocked && <Tag tone="caution">{t.blockedReason[instance.blocked]}</Tag>}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <Callout>
          {t.backups} {t.order}
        </Callout>
        {unfinished.length > 0 && <Callout tone="warning">{t.unfinished(unfinished.join(", "))}</Callout>}
        {production.length > 0 && <Callout tone="danger">{t.productionWarning(production.join(", "))}</Callout>}
        <Field label={<>{t.typeName(<code key="n">{project.name}</code>)}</>}>
          <Input
            dir="ltr"
            autoFocus
            autoComplete="off"
            spellCheck={false}
            value={input.name}
            aria-invalid={input.name !== "" && !project.name.startsWith(input.name) ? true : undefined}
            onChange={(e) => set({ name: e.target.value })}
          />
        </Field>
        {production.length > 0 && plan.production_typed && (
          <Field label={<>{t.typeProduction(<code key="p">production</code>)}</>}>
            <Input
              dir="ltr"
              autoComplete="off"
              spellCheck={false}
              value={input.stage}
              aria-invalid={input.stage !== "" && !"production".startsWith(input.stage) ? true : undefined}
              onChange={(e) => set({ stage: e.target.value })}
            />
          </Field>
        )}
        {production.length > 0 && !plan.production_typed && (
          <label className="check-row project-delete-tick">
            <Checkbox
              checked={input.productionTicked}
              onCheckedChange={(value) => set({ productionTicked: value === true })}
            />
            <span>{t.tickProduction}</span>
          </label>
        )}
        {plan.email_code && (
          <Field label={t.codeTitle} hint={sentTo ? t.sentTo(sentTo) : t.codeText}>
            <div className="row">
              <Input
                dir="ltr"
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={7}
                value={input.code}
                onChange={(e) => set({ code: e.target.value })}
              />
              <Button
                loading={send.isPending}
                onClick={() =>
                  send.mutate(undefined, {
                    onSuccess: (answer) => setSentTo(answer.sent_to),
                    onError: (e) => toast("error", t.notSent, errorText(e)),
                  })
                }
              >
                {sentTo ? t.sendAgain : t.sendCode}
              </Button>
            </div>
          </Field>
        )}
      </div>
    </Modal>
  );
}

/** The deletion's job: its drawer; once it has deleted everything, back to Projects; when it stopped, say so. */
function DeletionJob({ id, onClose }: { id: string; onClose: () => void }) {
  const t = useT(words);
  const toast = useToast();
  const navigate = useNavigate();
  const { data: job } = useJob(id);
  const status = job?.status;
  useEffect(() => {
    if (status === "success") {
      toast("success", t.deleted);
      navigate("/projects", { viewTransition: true });
    } else if (status === "failed") toast("error", t.failed, t.failedText);
  }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  return <JobDrawer id={id} onClose={onClose} />;
}
