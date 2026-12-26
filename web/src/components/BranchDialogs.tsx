// What can be done to a project's branch, as dialogs: change its stage, create its instance, rebuild its staging
// instance from production, delete its instance. Used by a project's workspace (ProjectWorkspace.tsx).

import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { api, errorText } from "@/api/client";
import { keys, useCall, useInstance, usePlan, useVersions } from "@/api/queries";
import type { Instance, Job, ProjectBranch, ProjectDetail, ProjectMeta, Stage } from "@/api/types";
import { ModulePicker, useModuleChoice } from "@/components/ModulePicker";
import { ProductionChoice } from "@/components/ProductionSwitch";
import { PromotionChecklist, promotionKey, usePromotionCheck } from "@/components/PromotionChecklist";
import { STAGE_LABEL } from "@/components/StageTag";
import { Button, Callout, Field, Switch } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { Input } from "@/components/ui/input";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/projects";
import promotionWords from "@/i18n/promotion";
import moduleWords from "@/i18n/modules";
import { ago } from "@/lib/format";
import { odooSeries } from "@/lib/naming";
import { pathPart, pathParts } from "@/lib/path-part";
import { useStarterDataChoice } from "@/components/StarterDataRules";
import { CodeAccessNotice, useCodeAccessCheck } from "@/components/CodeAccessCheck";
import { projectVersion } from "@/lib/runs";

export function BranchCommit({ branch }: { branch: ProjectBranch }) {
  const t = useT(words).page;
  if (!branch.commit) return <span className="faint small">{t.noCommit}</span>;
  return (
    <div className="branch-commit">
      <span className="sha">{branch.commit.sha}</span>
      {branch.commit.subject && <bdi className="truncate">{branch.commit.subject}</bdi>}
      {branch.commit.when && <span className="faint xsmall nowrap">{ago(branch.commit.when)}</span>}
    </div>
  );
}

export type BranchDialog =
  | { kind: "lock"; branch: ProjectBranch }
  | { kind: "unlock"; branch: ProjectBranch }
  | { kind: "stage"; branch: ProjectBranch; stage: Stage }
  | { kind: "create"; branch: ProjectBranch }
  | { kind: "rebuild"; branch: ProjectBranch; instance: string }
  | { kind: "delete"; instance: Instance }
  | { kind: "compare"; branch: ProjectBranch; base: string }
  | { kind: "promotion"; branch: ProjectBranch }
  | { kind: "merge"; branch: ProjectBranch; target?: string }
  | { kind: "fork"; branch: ProjectBranch }
  | { kind: "switch"; branch: ProjectBranch };

export function StageDialog({
  project,
  meta,
  branch,
  stage,
  onClose,
  onCompare,
  onSwitch,
}: {
  project: ProjectDetail;
  meta: ProjectMeta;
  branch: ProjectBranch;
  stage: Stage;
  onClose: () => void;
  onCompare?: (base: string) => void;
  /** "Use this branch for production" instead (ProductionSwitch.tsx), when the project has a production instance */
  onSwitch?: () => void;
}) {
  const t = useT(words);
  const d = t.stageDialog;
  const c = useT(common).common;
  const toast = useToast();
  const p = useT(promotionWords).check;
  const [understood, setUnderstood] = useState(false);
  const [anyway, setAnyway] = useState(false);
  const production = stage === "production" || branch.stage === "production";
  const promoting = stage === "production" && branch.stage !== "production";
  const check = usePromotionCheck(project.id, branch.name, promoting);
  const stopped = promoting && Boolean(check.data?.blocking) && !anyway;
  const save = useCall(
    () =>
      api.put<ProjectBranch>(`/projects/${pathPart(project.id)}/branches/${pathParts(branch.name)}/stage`, {
        stage,
        confirm_production: production,
        ...(promoting && anyway ? { promote_anyway: true } : {}),
      }),
    // the branch's resources follow its stage: "branch-resources" and "project-resources" (ProjectResources.tsx)
    [
      keys.project(project.id),
      keys.projects,
      keys.instances,
      promotionKey(project.id, branch.name),
      ["branch-resources", project.id],
      ["project-resources", project.id],
    ],
  );
  return (
    <Modal
      wide={promoting}
      title={d.title(branch.name, STAGE_LABEL[stage])}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant={production ? "danger" : "primary"}
            loading={save.isPending}
            disabled={(production && !understood) || stopped}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.page.stageChanged(branch.name, STAGE_LABEL[stage]));
                  onClose();
                },
                onError: (e) => toast("error", t.page.stageNotChanged, errorText(e)),
              })
            }
          >
            {d.move}
          </Button>
        </>
      }
    >
      <div className="stack">
        {stage === "production" && (
          <Callout tone="warning">
            {d.production}
            {meta.production_limit ? <> {d.productionLimit(meta.production_limit)}</> : null}
          </Callout>
        )}
        {promoting && onSwitch && <ProductionChoice onSwitch={onSwitch} />}
        {branch.stage === "production" && <Callout tone="warning">{d.leaving}</Callout>}
        {stage === "staging" && branch.instances.length > 0 && <p className="small muted">{d.staging}</p>}
        {stage === "development" && branch.instances.length > 0 && branch.stage !== "production" && (
          <p className="small muted">{d.development}</p>
        )}
        <p className="small">{branch.instances.length ? d.instances(branch.instances.join(", ")) : d.noInstances}</p>
        {promoting && <PromotionChecklist project={project} branch={branch} onCompare={onCompare} />}
        {promoting && check.data?.blocking && (
          <div className="stack-xs">
            <Switch checked={anyway} onChange={setAnyway} label={p.promoteAnyway} />
            <p className="small muted">{p.promoteAnywayText}</p>
          </div>
        )}
        {production && <Switch checked={understood} onChange={setUnderstood} label={d.confirm} />}
      </div>
    </Modal>
  );
}

export function CreateDialog({
  project,
  branch,
  production,
  onClose,
  onJob,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  production: string | null;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const t = useT(words);
  const d = t.createDialog;
  const c = useT(common).common;
  const toast = useToast();
  const [demo, setDemo] = useState(project.options.development_demo_data);
  const [name, setName] = useState("");
  // the name field shows the name the server would give (GET /instance-plan) until someone types in it
  const [nameEdited, setNameEdited] = useState(false);
  const { data: plan } = usePlan(project.repository?.url ?? "", branch.name, "");
  // the branch's own Odoo version, else the project's; another one chosen here becomes the branch's
  const recorded = branch.odoo_version ?? projectVersion(project);
  const [version, setVersion] = useState(recorded);
  const { data: versions } = useVersions();
  const offered = (versions ?? []).map((v) => v.version);
  const choices = offered.includes(recorded) ? offered : [recorded, ...offered];
  const enterprise = project.odoo?.edition === "enterprise";
  const edition = enterprise ? "Enterprise" : "Community";
  // the branch as the project reads it now: an instance made meanwhile (for a new branch, by someone else) stops this one
  const started = project.branches_list.find((b) => b.name === branch.name)?.instances ?? branch.instances;
  const blocked = (branch.stage === "staging" && !production) || started.length > 0;
  // staging copies production's data, only into the same Odoo series: in another one it starts empty
  const { data: productionInstance } = useInstance(production ?? "", branch.stage === "staging" && !!production);
  const productionVersion = productionInstance?.odoo?.version;
  const otherSeries =
    branch.stage === "staging" && !!productionVersion && odooSeries(productionVersion) !== odooSeries(version);
  // Odoo apps and other modules installed with the repository's (the switch below)
  const apps = useModuleChoice({ version, edition: enterprise ? "enterprise" : "community" });
  // the starter data template (a staging instance that copies production's data has none)
  const starter = useStarterDataChoice(project.id, branch.name, !(branch.stage === "staging" && !otherSeries));
  const [modules, setModules] = useState(true);
  const m = useT(moduleWords);
  // the repository, the branch and every submodule's repository can be read: Create waits for the answer, and while
  // something is wrong (CREATE_ACCESS_CHECK; components/CodeAccessCheck.tsx)
  const codeAccess = useCodeAccessCheck(project.repository?.url ?? "", branch.name);
  const create = useCall(
    () =>
      api.post<Job>(`/projects/${pathPart(project.id)}/branches/${pathParts(branch.name)}/instances`, {
        ...(nameEdited && name.trim() ? { name: name.trim() } : {}),
        // sent when changed, and for a staging instance that starts empty (another series than production's)
        ...(version !== recorded || otherSeries ? { odoo_version: version } : {}),
        ...(branch.stage === "development" ? { demo } : {}),
        install_modules: modules,
        ...apps.request,
        ...starter.request,
      }),
    [keys.project(project.id), keys.instances],
  );
  return (
    <Modal
      wide
      title={d.title(branch.name)}
      description={d.text(STAGE_LABEL[branch.stage], version, edition)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            icon={<Plus />}
            loading={create.isPending}
            disabled={blocked || apps.tooMany || starter.blocked || codeAccess.blocking}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: (job) => {
                  toast("success", t.page.created(job.instance), t.page.createdText);
                  onClose();
                  onJob(job.id);
                },
                onError: (e) => toast("error", t.page.notCreated, errorText(e)),
              })
            }
          >
            {d.create}
          </Button>
        </>
      }
    >
      <div className="stack">
        {started.length > 0 && <Callout tone="warning">{d.started(started[0]!)}</Callout>}
        <CodeAccessNotice access={codeAccess} />
        {branch.stage === "production" && <Callout tone="info">{d.production}</Callout>}
        {branch.stage === "staging" &&
          (!production ? (
            <Callout tone="warning">{d.stagingWithout}</Callout>
          ) : otherSeries ? (
            <Callout tone="warning">{d.otherSeries(production, productionVersion ?? "", version)}</Callout>
          ) : (
            <Callout tone="info">{d.staging(production)}</Callout>
          ))}
        {branch.stage === "development" && <p className="small muted">{d.development}</p>}
        <Field label={d.version} hint={d.versionHint}>
          <SelectBox dir="ltr" value={version} onValueChange={setVersion}>
            {choices.map((v) => (
              <option
                key={v}
                value={v}
                disabled={enterprise && v !== recorded && versions?.find((o) => o.version === v)?.enterprise === false}
              >
                {v}
              </option>
            ))}
          </SelectBox>
        </Field>
        <Field label={d.name} hint={d.nameHint}>
          <Input
            dir="ltr"
            clearable
            value={nameEdited ? name : (plan?.name ?? "")}
            maxLength={40}
            onChange={(e) => {
              setNameEdited(true);
              setName(e.target.value);
            }}
          />
        </Field>
        {starter.field}
        {branch.stage === "development" && !starter.decidesDemo && (
          <Switch checked={demo} onChange={setDemo} label={d.demo} hint={d.demoHint} />
        )}
        <Switch checked={modules} onChange={setModules} label={d.modules} hint={d.modulesHint} />
        <Field label={m.title}>
          <ModulePicker
            choice={apps}
            note={branch.stage === "staging" && production && !otherSeries ? m.fromBackup : undefined}
          />
        </Field>
      </div>
    </Modal>
  );
}

export function RebuildDialog({
  project,
  instance,
  production,
  onClose,
  onJob,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  instance: string;
  production: string | null;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const t = useT(words);
  const d = t.rebuildDialog;
  const c = useT(common).common;
  const toast = useToast();
  const branch = useMemo(() => project.branches_list.find((b) => b.instances.includes(instance)), [project, instance]);
  const typed = useTypedConfirm(instance, "rebuild");
  const rebuild = useCall(
    () =>
      api.post<Job>(`/projects/${pathPart(project.id)}/branches/${pathParts(branch?.name ?? "")}/rebuild`, {
        instance,
      }),
    [keys.instance(instance), keys.jobs(instance)],
  );
  return (
    <Modal
      title={d.title(instance)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<RotateCcw />}
            loading={rebuild.isPending}
            disabled={!production || !typed.ready}
            onClick={() =>
              rebuild.mutate(undefined, {
                onSuccess: (job) => {
                  toast("success", t.page.rebuildStarted);
                  onClose();
                  onJob(job.id);
                },
                onError: (e) => toast("error", t.page.rebuildNotStarted, errorText(e)),
              })
            }
          >
            {d.rebuild}
          </Button>
        </>
      }
    >
      <div className="stack">
        {production ? <p>{d.text(production)}</p> : <Callout tone="warning">{t.createDialog.stagingWithout}</Callout>}
        <Callout tone="warning">{d.lost}</Callout>
        {production && typed.field}
      </div>
    </Modal>
  );
}

export function DeleteInstanceDialog({
  instance,
  onClose,
  onJob,
}: {
  instance: Instance;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const production = instance.stage === "production";
  const typed = useTypedConfirm(instance.name, "delete", production);
  const toast = useToast();
  const all = useT(words);
  const t = all.page;
  const c = useT(common).common;
  const remove = useCall(() => api.del<Job>(`/instances/${pathPart(instance.name)}`, typed.deletion), [keys.jobs()]);
  return (
    <Modal
      title={t.deleteInstance}
      description={instance.name}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Trash2 />}
            loading={remove.isPending}
            disabled={!typed.ready}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: (job) => {
                  onClose();
                  if (job) onJob(job.id);
                },
                onError: (e) => toast("error", t.deleteInstance, errorText(e)),
              })
            }
          >
            {t.deleteInstance}
          </Button>
        </>
      }
    >
      <div className="stack">
        {production && <Callout tone="danger">{all.stageDialog.production}</Callout>}
        {typed.field}
      </div>
    </Modal>
  );
}
