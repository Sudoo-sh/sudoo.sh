// A project's Backups tab: the backups of all its branches (GET /backups?project=<id>), grouped by branch, newest
// first, with what the Backups page offers for each one (download, delete) and Restore into the instance it was taken
// from. What the caller may do is the branch's own permissions (role, project access and the branch's lock).

import { useQuery } from "@tanstack/react-query";
import { Archive, Box, Download, GitBranch, History, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useCall, useInstances } from "@/api/queries";
import type { Backup, Instance, Job, Permission, ProjectBranch, ProjectDetail } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import newWords from "@/i18n/restore-to-new";
import instanceWords from "@/i18n/instance";
import operations from "@/i18n/operations";
import words from "@/i18n/projects";
import { ago, bytes, count, dateTime } from "@/lib/format";
import { ActionsHead, Button, Callout, Empty, Skeleton, Switch, Tag } from "./app/basics";
import { useConfirm } from "./app/confirm";
import { useTypedConfirm } from "./app/typed-confirm";
import { Modal, useToast } from "./app/overlay";
import { ActionButtons, actionItems, type RowAction } from "./app/row-actions";
import { runsOdoo } from "@/lib/runs";
import { RowMenu } from "./app/row-menu";
import { CardStack } from "./app/effects";
import { useEffectsOn } from "@/lib/effects";
import { pathPart } from "@/lib/path-part";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";
import { JobDrawer } from "./JobDrawer";
import { KeepPolicy } from "./KeepPolicy";
import { restoreToNewAction, RestoreToNewDialog, useRestoreToNewOffered } from "./RestoreToNew";
import { BackToOdoosh } from "./OdooshMove";
import { useCan } from "./Session";
import { STAGE_ORDER, StageTag } from "./StageTag";

/** The backups of a project's instances (GET /backups?project=<id>), for those who may manage backups. */
export function useProjectBackups(projectId: string, enabled = true) {
  return useQuery({
    queryKey: ["backups", { project: projectId }],
    queryFn: () => api.get<Backup[]>(`/backups?project=${encodeURIComponent(projectId)}`),
    enabled,
  });
}

/** The kinds a person takes (or that keep a deleted instance): the rest are automatic. */
const OWN_KINDS: string[] = ["manual", "deletion"];

/** What backups are listed under: a branch, or an instance on its own (`alone`) in a project without a repository. */
type Place = Pick<ProjectBranch, "name" | "stage" | "instances" | "permissions"> & { alone?: boolean };

/** What the caller may do in a branch: its own permissions when the server sent them, else the role's. */
function useCanInBranch(branch: Pick<ProjectBranch, "permissions">) {
  const roleCan = useCan();
  return (permission: Permission) =>
    branch.permissions ? branch.permissions.includes(permission) : roleCan(permission);
}

export function ProjectBackups({ project }: { project: ProjectDetail }) {
  const { data: backups, isPending } = useProjectBackups(project.id);
  const roleCan = useCan();
  const { data: instances } = useInstances();
  const [jobId, setJobId] = useState<string | null>(null);
  const [automatic, setAutomatic] = useState(true);
  const t = useT(words).backups;
  const o = useT(operations).backups;
  const byName = useMemo(() => new Map((instances ?? []).map((i) => [i.name, i])), [instances]);

  // each branch (or instance, in a project without a repository) with its backups, newest first; the branches with the newest backups first within each stage
  const groups = useMemo(() => {
    const list = backups ?? [];
    const places: Place[] = project.repository
      ? project.branches_list
      : project.instances.names.map((name) => ({
          name,
          stage: byName.get(name)?.stage ?? "development",
          instances: [name],
          alone: true,
        }));
    return places
      .map((branch) => ({
        branch,
        // the person's own backups (manual, before a deletion) come first, then the automatic ones, each newest first
        rows: list
          .filter((b) => branch.instances.includes(b.instance) && (automatic || OWN_KINDS.includes(b.kind)))
          .sort((a, b) =>
            Number(OWN_KINDS.includes(b.kind)) === Number(OWN_KINDS.includes(a.kind))
              ? b.created - a.created
              : Number(OWN_KINDS.includes(b.kind)) - Number(OWN_KINDS.includes(a.kind)),
          ),
      }))
      .filter((group) => group.rows.length)
      .sort(
        (a, b) => STAGE_ORDER[a.branch.stage] - STAGE_ORDER[b.branch.stage] || b.rows[0]!.created - a.rows[0]!.created,
      );
  }, [backups, project, automatic, byName]);
  const total = groups.reduce((sum, g) => sum + g.rows.reduce((s, b) => s + b.size, 0), 0);
  const shown = groups.reduce((sum, g) => sum + g.rows.length, 0);

  return (
    <div className="stack tab-panel">
      <p className="small muted">
        {project.repository ? t.text : t.textInstances}
        {shown ? o.summary(count(shown, "backup"), bytes(total)) : ""}
      </p>
      <KeepPolicy enabled={roleCan("backups.manage")} odoo={!!project.odoo} />
      <Switch checked={automatic} onChange={setAutomatic} label={t.showAutomatic} hint={t.showAutomaticHint} />
      {isPending ? (
        <div className="card">
          <div className="card-body">
            <Skeleton height={140} />
          </div>
        </div>
      ) : !groups.length ? (
        <div className="card">
          <Empty icon={<Archive />} title={t.none}>
            {automatic || !(backups ?? []).length ? (project.repository ? t.noneText : t.noneTextInstances) : t.noOwn}
          </Empty>
        </div>
      ) : (
        groups.map(({ branch, rows }) => (
          <BranchBackups key={branch.name} branch={branch} rows={rows} instances={byName} onJob={setJobId} />
        ))
      )}
      {jobId && <JobDrawer id={jobId} onClose={() => setJobId(null)} />}
      {/* the way back to Odoo.sh goes through the repository and its branches */}
      {project.odoo && project.repository && <BackToOdoosh />}
    </div>
  );
}

function BranchBackups({
  branch,
  rows,
  instances,
  onJob,
}: {
  branch: Place;
  rows: Backup[];
  instances: Map<string, Instance>;
  onJob: (id: string) => void;
}) {
  const can = useCanInBranch(branch);
  const toast = useToast();
  const o = useT(operations).backups;
  const t = useT(words).backups;
  const remove = useCall((file: string) => api.del(`/backups/${encodeURIComponent(file)}`), [["backups"]]);
  const [restoring, setRestoring] = useState<{ backup: Backup; instance: Instance } | null>(null);
  const [copying, setCopying] = useState<Backup | null>(null);
  const toNew = useRestoreToNewOffered();
  const [confirm, askDialog] = useConfirm();
  const several = branch.instances.length > 1;
  const effects = useEffectsOn();
  const n = useT(newWords);
  const c = useT(common).common;
  const actionsOf = (backup: Backup): RowAction[] => {
    const instance = instances.get(backup.instance);
    const manage = can("backups.manage");
    return [
      ...(manage
        ? [
            {
              id: "download",
              label: o.download,
              icon: <Download />,
              href: `/api/v1/backups/${encodeURIComponent(backup.file)}`,
              download: true,
              button: { variant: "soft" as const },
            },
          ]
        : []),
      ...(can("instances.restore") && instance
        ? [
            {
              id: "restore",
              label: o.restore,
              icon: <History />,
              disabled: !!instance.current_job,
              run: () => setRestoring({ backup, instance }),
            },
            ...(runsOdoo(instance) && toNew ? [restoreToNewAction(n, () => setCopying(backup))] : []),
          ]
        : []),
      ...(manage
        ? [
            {
              id: "delete",
              label: o.delete,
              icon: <Trash2 />,
              danger: true,
              button: { words: null },
              run: () =>
                void confirm(o.confirmDelete(backup.file), { action: o.delete, danger: true }).then((yes) => {
                  if (yes)
                    remove.mutate(backup.file, {
                      onSuccess: () => toast("success", o.deleted),
                      onError: (e) => toast("error", o.delete, errorText(e)),
                    });
                }),
            },
          ]
        : []),
    ];
  };
  return (
    <section className="card" aria-label={branch.name}>
      {askDialog}
      <div className="card-head">
        {branch.alone ? <Box /> : <GitBranch />}
        <div className="spacer">
          <h2 className="row-wrap" style={{ gap: 8 }}>
            {branch.alone ? (
              <Link to={`/i/${encodeURIComponent(branch.name)}/backups`} viewTransition>
                <bdi dir="ltr">{branch.name}</bdi>
              </Link>
            ) : (
              <bdi dir="ltr">{branch.name}</bdi>
            )}
            <StageTag stage={branch.stage} />
          </h2>
          <div className="sub">
            {branch.alone
              ? null
              : branch.instances.length
                ? branch.instances.map((name, i) => (
                    <span key={name}>
                      {i > 0 && " · "}
                      <Link to={`/i/${pathPart(name)}/backups`} viewTransition>
                        <bdi>{name}</bdi>
                      </Link>
                    </span>
                  ))
                : t.noInstance}
            {!branch.alone && " · "}
            {o.local(rows.length)}
          </div>
        </div>
        {effects && rows.length > 1 && (
          // the newest few, piled up; they fan out under the pointer or the keyboard focus
          <CardStack
            label={t.latest}
            items={[...rows]
              .sort((a, b) => b.created - a.created)
              .map((backup) => ({
                key: backup.file,
                content: (
                  <span>
                    <b>{o.kinds[backup.kind] ?? backup.kind}</b>
                    <span className="faint"> · {ago(backup.created)}</span>
                  </span>
                ),
              }))}
          />
        )}
      </div>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{o.kind}</TableHead>
            <TableHead>{o.taken}</TableHead>
            {several && <TableHead>{t.instance}</TableHead>}
            <TableHead>{o.size}</TableHead>
            <TableHead>{o.details}</TableHead>
            <ActionsHead />
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((backup) => {
            const actions = actionsOf(backup);
            return (
              <RowMenu key={backup.file} label={c.actionsFor(dateTime(backup.created))} items={actionItems(actions)}>
                <TableRow>
                  <TableCell>
                    <Tag tone={backup.kind === "daily" ? "accent" : undefined}>
                      {o.kinds[backup.kind] ?? backup.kind}
                    </Tag>
                  </TableCell>
                  <TableCell className="small nowrap">
                    {dateTime(backup.created)} <span className="faint">· {ago(backup.created)}</span>
                  </TableCell>
                  {several && (
                    <TableCell className="small">
                      <bdi>{backup.instance}</bdi>
                    </TableCell>
                  )}
                  <TableCell className="small tabular nowrap">{bytes(backup.size)}</TableCell>
                  <TableCell className="small">
                    <span className="mono">
                      {backup.db} · {backup.series ?? <span className="faint">?</span>}
                      {backup.edition === "enterprise" ? " Enterprise" : ""}
                    </span>
                  </TableCell>
                  <TableCell className="actions nowrap">
                    <ActionButtons spaced actions={actions} />
                  </TableCell>
                </TableRow>
              </RowMenu>
            );
          })}
        </TableBody>
      </Table>
      {copying && (
        <RestoreToNewDialog
          instance={copying.instance}
          file={copying.file}
          takenAt={copying.created}
          onClose={() => setCopying(null)}
        />
      )}
      {restoring && (
        <RestoreDialog
          backup={restoring.backup}
          instance={restoring.instance}
          onClose={() => setRestoring(null)}
          onJob={onJob}
        />
      )}
    </section>
  );
}

/** Restoring a backup into the instance it was taken from, asked first (as on the instance's own page). */
function RestoreDialog({
  backup,
  instance,
  onClose,
  onJob,
}: {
  backup: Backup;
  instance: Instance;
  onClose: () => void;
  onJob: (id: string) => void;
}) {
  const all = useT(instanceWords);
  const t = all.backups;
  const o = useT(operations).backups;
  const c = useT(common).common;
  const toast = useToast();
  const production = instance.stage === "production";
  const typed = useTypedConfirm(instance.name, "restore", production);
  const restore = useCall(
    () =>
      api.post<Job>(`/instances/${pathPart(instance.name)}/actions/restore`, {
        file: backup.file,
        ...(production ? { confirm_production: true } : {}),
      }),
    [keys.instance(instance.name), keys.jobs(instance.name), ["backups"]],
  );
  const when = dateTime(backup.created);
  return (
    <Modal
      title={t.restoreTitle(when)}
      description={`${o.kinds[backup.kind] ?? backup.kind} · ${bytes(backup.size)}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            loading={restore.isPending}
            disabled={!typed.ready}
            onClick={() =>
              restore.mutate(undefined, {
                onSuccess: (job) => {
                  toast("success", all.run.started(all.jobs.restore), all.run.startedText);
                  onClose();
                  onJob(job.id);
                },
                onError: (e) => toast("error", all.run.notStarted(all.jobs.restore), errorText(e)),
              })
            }
          >
            {t.restore}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Callout tone="warning">
          {production && (
            <>
              <b>{t.productionWarning}</b>{" "}
            </>
          )}
          {t.restoreText(
            <b key="db" className="mono">
              {backup.db}
            </b>,
            when,
          )}
        </Callout>
        <p className="small muted">
          {t.restoreAfter(<b key="r">{t.rollbackWord}</b>, <bdi key="n">{instance.name}</bdi>)}
        </p>
        {typed.field}
      </div>
    </Modal>
  );
}
