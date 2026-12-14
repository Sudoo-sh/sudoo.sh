import {
  Activity,
  Archive,
  ArrowUpCircle,
  ArrowRightLeft,
  Boxes,
  Box,
  Code2,
  FolderGit2,
  FolderKanban,
  Gauge,
  DownloadCloud,
  GitBranch,
  Globe,
  KeyRound,
  Mail,
  Undo2,
  Layers,
  MoreHorizontal,
  Pause,
  Play,
  Power,
  RefreshCw,
  RotateCw,
  ScrollText,
  Settings2,
  ShieldCheck,
  ServerCog,
  SquareTerminal,
  Trash2,
  Zap,
  CircleHelp,
} from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { api, errorText } from "@/api/client";
import { keys, useCall, useCapacity, useInstance } from "@/api/queries";
import { isWaiting, type Instance, type Job, type Permission, type WaitingRequest } from "@/api/types";
import { Monogram } from "@/components/InstanceCard";
import { StageTag } from "@/components/StageTag";
import { DomainsCore } from "@/components/DomainsCore";
import { PremiumSlot } from "@/premium/components";
import { usePremium } from "@/premium/loader";
import { ShellTab } from "@/components/shell/ShellTab";
import { ToolsTab } from "@/components/ToolsTab";
import { UpgradeTab } from "@/components/UpgradeTab";
import { MailTab } from "@/components/MailTab";
import { LockBanner } from "@/components/ProjectAccess";
import { ClosedNotice } from "@/components/ClientAccess";
import { OdooUpdateFailure, OdooUpdateNotice } from "@/components/OdooUpdates";
import { JobDrawer } from "@/components/JobDrawer";
import { ended, opensDrawer } from "@/lib/quiet-actions";
import { JobBanner } from "@/components/JobProgress";
import { CommitHash } from "@/components/CommitHash";
import { ConnectButton } from "@/components/ConnectAs";
import { EngineMoveDialog, otherEngine, useOfferedEngines } from "@/components/EngineMove";
import { Page } from "@/components/Shell";
import { Tour } from "@/components/Tour";
import { useMe } from "@/components/Session";
import { askTour, INSTANCE_TOUR } from "@/lib/tour";
import tourWords from "@/i18n/tour";
import { Button, Callout, Skeleton, Status, Tag } from "@/components/app/basics";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { FromBackupNote } from "@/components/RestoreToNew";
import { Menu, MenuItem, MenuSeparator, Modal, useToast } from "@/components/app/overlay";
import { TabInk, useHero } from "@/components/app/motion";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import queueWords from "@/i18n/capacity-queue";
import engineWords from "@/i18n/kubernetes";
import { ago, dateTime } from "@/lib/format";
import { CreatingInstance, MissingInstance } from "./InstanceCreating";
import { CapacityNote } from "./NewInstance";

import { useCanIn } from "./instance/permissions";
import { Overview } from "./instance/Overview";
import { BackupsCard } from "./instance/Backups";
import { ActivityTab, JobList } from "./instance/ActivityTab";
export { JobList };
import { CodeTab } from "./instance/CodeTab";
import { LogsTab } from "./instance/LogsTab";
import { SettingsTab } from "./instance/SettingsTab";
import { AccessTab } from "./instance/AccessTab";
import { BranchDialog, ConnectDialog, DeleteDialog, SubmoduleDialog, UpgradeDialog } from "./instance/dialogs";
export { DeleteDialog, SubmoduleDialog };
type Action = { action: string; body?: Record<string, unknown>; title: string };

export function useRun(name: string, openJob: (id: string) => void) {
  const toast = useToast();
  const t = useT(words).run;
  const q = useT(queueWords);
  // the job of a quiet action (lib/quiet-actions.ts), followed until it ends: the drawer opens only if it fails
  const [watched, setWatched] = useState<string | null>(null);
  const { data: outcome } = useQuery({
    queryKey: keys.job(watched ?? ""),
    queryFn: () => api.get<Job>(`/jobs/${watched}`),
    enabled: !!watched,
    // the live stream updates it; asking again now and then covers a stream that is not connected
    refetchInterval: (query) => (ended(query.state.data?.status) ? false : 3000),
  });
  useEffect(() => {
    if (!watched || !outcome || outcome.id !== watched || !ended(outcome.status)) return;
    setWatched(null);
    if (outcome.status === "failed") openJob(outcome.id); // why it failed; a paused instance shows in its status
  }, [watched, outcome, openJob]);
  return useCall(
    async ({ action, body, title }: Action) => {
      try {
        const job = await api.post<Job | WaitingRequest>(`/instances/${name}/actions/${action}`, body ?? {});
        if (isWaiting(job)) {
          // over a running limit with CAPACITY_QUEUE on: the request waits in line instead of being refused
          toast("success", q.queued(name, job.position), q.queuedText);
          return job;
        }
        toast("success", t.started(title), t.startedText);
        if (opensDrawer(action)) openJob(job.id);
        else setWatched(job.id);
        return job;
      } catch (error) {
        toast("error", t.notStarted(title), errorText(error));
        throw error;
      }
    },
    [keys.instance(name), keys.jobs(name), ["capacity-queue"]],
  );
}

const BACKUP_RIGHTS: Permission[] = ["backups.manage", "instances.operate", "instances.restore"];
// `anyOf`: shown when the caller has one of these in the instance's stage (project roles: a developer has no backups in production)
const TABS: {
  id: string;
  label: keyof (typeof words)["en"]["tabs"];
  icon: React.ReactNode;
  permission?: Permission;
  anyOf?: Permission[];
}[] = [
  { id: "", label: "overview", icon: <Activity /> },
  { id: "activity", label: "activity", icon: <Layers /> },
  { id: "code", label: "code", icon: <Code2 /> },
  { id: "logs", label: "logs", icon: <ScrollText />, permission: "instances.logs" },
  { id: "backups", label: "backups", icon: <Archive />, anyOf: BACKUP_RIGHTS },
  { id: "domains", label: "domains", icon: <Globe /> },
  { id: "settings", label: "settings", icon: <Settings2 />, permission: "instances.operate" },
  { id: "access", label: "access", icon: <KeyRound />, permission: "instances.credentials" },
  { id: "mail", label: "mail", icon: <Mail />, permission: "caught_mail.view" },
  { id: "shell", label: "shell", icon: <SquareTerminal />, permission: "instances.shell" },
  { id: "tools", label: "tools", icon: <Gauge />, permission: "instances.profile" },
  { id: "upgrade", label: "upgrade", icon: <ArrowUpCircle />, permission: "instances.upgrade" },
];

/** The "?" that replays this page's tour, and the tour itself (not shown when the instance is embedded in another page). */
function InstanceTourButton() {
  const me = useMe();
  const words = useT(tourWords);
  if (!me.tours.enabled) return null;
  return (
    <>
      <Button
        variant="ghost"
        size="sm"
        icon={<CircleHelp />}
        aria-label={words.takeTour}
        title={words.takeTour}
        onClick={() => askTour(INSTANCE_TOUR.id)}
      />
      <Tour def={INSTANCE_TOUR} />
    </>
  );
}

export function InstancePage() {
  const { name = "", tab = "" } = useParams();
  return <InstanceView name={name} tab={tab} />;
}

/** An instance's page: its head, banners and tabs. On its own at /i/<name>/<tab>, or inside a project's branch pane
 *  (`embedded`), where `tabLink` keeps the tabs' links in the project, the project is not named again, and a deleted
 *  instance leads back to `afterDelete`. */
export function InstanceView({
  name,
  tab,
  tabLink = (id: string) => `/i/${name}${id ? `/${id}` : ""}`,
  embedded = false,
  afterDelete = "/",
  lead,
  trail,
}: {
  name: string;
  tab: string;
  tabLink?: (tab: string) => string;
  embedded?: boolean;
  afterDelete?: string;
  /** a tab of the page around it, first of the tabs (a project branch's History) */
  lead?: { id: string; label: string; icon: React.ReactNode; content: React.ReactNode };
  /** a tab of the page around it, last of the tabs (a project branch's Branch settings, as on Odoo.sh) */
  trail?: { id: string; label: string; icon: React.ReactNode; content: React.ReactNode };
}) {
  const { data: instance, isPending, error, refetch } = useInstance(name);
  const can = useCanIn(instance);
  // an alert links to /i/<name>/activity?job=<id>: that job opens at once
  const [jobId, setJobId] = useState<string | null>(() => new URLSearchParams(window.location.search).get("job"));
  const severalServers = usePremium().data?.packages.some((p) => p.id === "servers" && p.status === "active") ?? false;
  const run = useRun(name, setJobId);
  const capacity = useCapacity();
  const all = useT(words);
  // the title an instance card's name moves into when the page opens (components/app/motion.tsx useHero)
  const hero = useHero<HTMLElement>(`instance:${name}`);
  const t = all.head;
  const j = all.jobs;
  const b = all.banners;
  const [dialog, setDialog] = useState<
    null | "upgrade" | "branch" | "delete" | "submodule" | "rollback" | "connect" | "pause" | "switch-off" | "engine"
  >(null);
  const e = useT(engineWords);
  const { data: offered } = useOfferedEngines(instance?.odoo.version ?? "", !!instance && can("instances.move"));

  if (error && !instance) return <MissingInstance name={name} error={error} onRetry={refetch} />;
  if (instance?.status === "creating" && instance.current_job) return <CreatingInstance instance={instance} />;
  if (isPending || !instance)
    return (
      <Page>
        <Skeleton height={64} width="50%" />
        <Skeleton height={300} />
      </Page>
    );

  const busy = !!instance.current_job;
  const plain = instance.source === "plain"; // no repository: nothing to update, no branch, no submodules
  const asleep = ["paused", "switched_off", "stopped"].includes(instance.status);
  const production = instance.stage === "production";
  // on a production instance, what replaces or stops its data says so: the dialogs ask first, the request confirms
  const act = (action: string, title: string, body?: Record<string, unknown>) =>
    run.mutate({
      action,
      title,
      body: production && PRODUCTION_CONFIRMED.includes(action) ? { ...body, confirm_production: true } : body,
    });

  return (
    <Page>
      <div className="page-head">
        <div className="hero spacer">
          {!embedded && <Monogram name={instance.name} large />}
          <div className="titles" style={{ minWidth: 0 }} data-tour={embedded ? undefined : "instance-head"}>
            <div className="row-wrap" style={{ gap: 12 }}>
              {embedded ? (
                <h2 className="truncate instance-title">
                  <bdi>{instance.name}</bdi>
                </h2>
              ) : (
                <h1 className="truncate">
                  <bdi className="hero-text" ref={hero}>
                    {instance.name}
                  </bdi>
                </h1>
              )}
              <StageTag stage={instance.stage} />
              <Status status={instance.status} />
            </div>
            <div className="row-wrap small muted">
              {instance.project && !embedded && (
                <Link
                  to={`/projects/${instance.project.id}`}
                  viewTransition
                  className="row xsmall"
                  style={{ gap: 4 }}
                  title={t.project}
                >
                  <FolderKanban size={14} strokeWidth={1.5} /> <bdi>{instance.project.name}</bdi>
                </Link>
              )}
              {instance.server && (severalServers || instance.server.id !== "main") && (
                <span className="row xsmall" style={{ gap: 4 }} title={t.server}>
                  <ServerCog size={14} strokeWidth={1.5} />{" "}
                  <bdi>
                    {instance.server.region
                      ? `${instance.server.name} · ${instance.server.region}`
                      : instance.server.name}
                  </bdi>
                </span>
              )}
              <Tag mono>{instance.odoo.version}</Tag>
              <Tag>{instance.odoo.edition === "enterprise" ? "Enterprise" : "Community"}</Tag>
              {instance.engine === "kubernetes" && (
                <span title={e.onKubernetes}>
                  <Tag tone="accent" icon={<Boxes />}>
                    {e.kubernetes}
                  </Tag>
                </span>
              )}
              {plain ? (
                <span className="row xsmall" style={{ gap: 4 }}>
                  <Box size={14} strokeWidth={1.5} /> {t.plain}
                </span>
              ) : (
                <span className="row mono xsmall" style={{ gap: 4 }}>
                  <GitBranch size={14} strokeWidth={1.5} /> <bdi dir="ltr">{instance.git.branch}</bdi>
                </span>
              )}
              {/* the commit its current build runs: the short hash copies, its arrow opens the commit on GitHub */}
              {!plain && instance.git.commit && (
                <CommitHash
                  icon
                  sha={
                    instance.recent_commits?.find((c) => c.sha === instance.git.commit!.sha)?.full_sha ||
                    instance.git.commit.sha
                  }
                  repository={instance.git.repository}
                />
              )}
              {instance.from_backup && <FromBackupNote from={instance.from_backup} />}
              {instance.url && (!instance.lock || can("instances.logs")) && (
                <a
                  href={instance.url}
                  target="_blank"
                  rel="noreferrer"
                  className="row truncate mono xsmall"
                  style={{ gap: 4 }}
                >
                  <Globe size={14} strokeWidth={1.5} /> <bdi dir="ltr">{instance.url.replace(/^https?:\/\//, "")}</bdi>
                </a>
              )}
            </div>
          </div>
        </div>
        {/* one way to open Odoo; on narrow screens Restart and Get latest code move into the "more" menu
            (.header-secondary, styles/_layout.scss) */}
        <div className="actions">
          {!embedded && <InstanceTourButton />}
          {instance.url && !asleep && (!instance.lock || can("instances.logs")) && (
            <ConnectButton instance={instance} connectAs={can("instances.connect")} />
          )}
          {can("instances.update") &&
            (asleep ? (
              <Button
                variant="primary"
                icon={<Play />}
                disabled={busy || !!capacity?.blocked}
                onClick={() => act("start", j.start)}
              >
                {t.start}
              </Button>
            ) : (
              <Button
                className="header-secondary"
                icon={<RotateCw />}
                disabled={busy}
                onClick={() => act("restart", j.restart)}
              >
                {t.restart}
              </Button>
            ))}
          {can("instances.update") && !plain && (
            <Button
              className="header-secondary"
              icon={<DownloadCloud />}
              disabled={busy || !instance.git.repository}
              onClick={() => act("update", j.update)}
            >
              {t.getLatest}
            </Button>
          )}
          {/* several servers (premium): Move to another server */}
          <PremiumSlot name="instance.actions" props={{ instance, busy, onJob: setJobId }} />
          {(can("instances.update") || can("instances.operate")) && (
            <Menu
              trigger={(toggle) => (
                <Button
                  icon={<MoreHorizontal />}
                  onClick={toggle}
                  aria-label={t.moreActions}
                  data-tour="instance-more"
                />
              )}
            >
              {(close) => {
                const item = (fn: () => void) => () => {
                  close();
                  fn();
                };
                return (
                  <>
                    {/* the header's own buttons, when the header is too narrow for them */}
                    {can("instances.update") && !asleep && (
                      <MenuItem
                        className="header-secondary-item"
                        disabled={busy}
                        onSelect={item(() => act("restart", j.restart))}
                      >
                        <RotateCw /> {t.restart}
                      </MenuItem>
                    )}
                    {can("instances.update") && !plain && (
                      <MenuItem
                        className="header-secondary-item"
                        disabled={busy || !instance.git.repository}
                        onSelect={item(() => act("update", j.update))}
                      >
                        <DownloadCloud /> {t.getLatest}
                      </MenuItem>
                    )}
                    {!plain && (
                      <MenuItem
                        disabled={busy || !instance.git.repository}
                        onSelect={item(() => act("update-submodules", j.updateSubmodules))}
                      >
                        <RefreshCw /> {t.updateSubmodules}
                      </MenuItem>
                    )}
                    {can("instances.operate") && (
                      <>
                        <MenuItem disabled={busy} onSelect={item(() => setDialog("upgrade"))}>
                          <Zap /> {t.upgradeModules}
                        </MenuItem>
                        {plain ? (
                          <MenuItem disabled={busy} onSelect={item(() => setDialog("connect"))}>
                            <FolderGit2 /> {t.connectRepository}
                          </MenuItem>
                        ) : (
                          <MenuItem
                            disabled={busy || !instance.git.repository}
                            onSelect={item(() => setDialog("branch"))}
                          >
                            <GitBranch /> {t.switchBranch}
                          </MenuItem>
                        )}
                        <MenuItem disabled={busy} onSelect={item(() => act("update-images", j.updateImages))}>
                          <ArrowUpCircle /> {t.updateImages}
                        </MenuItem>
                        <MenuSeparator />
                        {!asleep && (
                          <MenuItem
                            disabled={busy}
                            onSelect={item(() => (production ? setDialog("pause") : act("pause", j.pause)))}
                          >
                            <Pause /> {t.pause}
                          </MenuItem>
                        )}
                        {instance.status !== "switched_off" && (
                          <MenuItem
                            disabled={busy}
                            onSelect={item(() =>
                              production ? setDialog("switch-off") : act("switch-off", j.switchOff),
                            )}
                          >
                            <Power /> {t.switchOff}
                          </MenuItem>
                        )}
                      </>
                    )}
                    {can("instances.move") && otherEngine(instance, offered) && (
                      <MenuItem disabled={busy} onSelect={item(() => setDialog("engine"))}>
                        <ArrowRightLeft /> {e.move}
                      </MenuItem>
                    )}
                    {can("instances.delete") && (
                      <MenuItem danger disabled={busy} onSelect={item(() => setDialog("delete"))}>
                        <Trash2 /> {t.delete}
                      </MenuItem>
                    )}
                  </>
                );
              }}
            </Menu>
          )}
        </div>
      </div>

      {instance.lock && <LockBanner lock={instance.lock} allowed={can("instances.logs")} />}
      {instance.project && (
        <ClosedNotice
          projectId={instance.project.id}
          projectName={instance.project.name}
          branch={instance.git.branch}
          access={instance.client_access && { ...instance.client_access, lets_you_through: can("instances.logs") }}
        />
      )}
      {instance.current_job && (
        <JobBanner job={instance.current_job} onOpen={() => setJobId(instance.current_job!.id)} />
      )}
      {instance.rollback && can("instances.restore") && (
        <div className="rollback-banner" role="status">
          <Undo2 />
          <div className="text small">
            <b>{b.restored(ago(instance.rollback.taken_at))}</b>
            {b.keptUntil(dateTime(instance.rollback.until))}
          </div>
          <Button variant="primary" icon={<Undo2 />} disabled={busy} onClick={() => setDialog("rollback")}>
            {b.rollback}
          </Button>
        </div>
      )}
      {asleep && !busy && can("instances.update") && <CapacityNote />}
      {instance.git.branch_deleted_on_github && (
        <Callout tone="warning">
          {b.branchGone(
            <b key="b">
              <bdi dir="ltr">{instance.git.branch}</bdi>
            </b>,
          )}
        </Callout>
      )}
      {instance.update_failure && (
        <Callout tone={instance.update_failure.rolled_back ? "warning" : "danger"}>
          <b>
            {instance.update_failure.rolled_back ? b.updateUndone : b.updateNotUndone}
            {instance.update_failure.failed_at ? ` ${ago(instance.update_failure.failed_at)}` : ""}.
          </b>{" "}
          {instance.update_failure.message}
          {instance.update_failure.job && (
            <div>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setJobId(instance.update_failure!.job!.split("/").pop()!)}
              >
                {b.showJob}
              </Button>
            </div>
          )}
        </Callout>
      )}
      {instance.odoo_updates?.failure && (
        <OdooUpdateFailure
          failure={instance.odoo_updates.failure}
          ago={ago}
          showJob={b.showJob}
          onShowJob={(id) => setJobId(id)}
        />
      )}
      {instance.newer_odoo_image && (
        <OdooUpdateNotice
          version={instance.odoo.version}
          updates={instance.odoo_updates}
          canUpdate={can("instances.operate")}
          busy={busy}
          onUpdate={() => act("update-images", j.updateImages)}
        />
      )}
      {instance.gateway_error && <Callout tone="danger">{instance.gateway_error}</Callout>}
      {instance.drift && (
        <Callout tone="danger">
          <b>{b.drift(instance.drift.detected_at ? ago(instance.drift.detected_at) : "")}</b>{" "}
          {instance.drift.action === "restore" ? b.driftRestore : b.driftWarn}
          <ul className="drift-list mono xsmall" dir="ltr">
            {instance.drift.items.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          {instance.drift.action === "warn" && can("instances.operate") && (
            <Button icon={<ShieldCheck />} disabled={busy} onClick={() => act("repair", j.repair)}>
              {b.restoreConfig}
            </Button>
          )}
        </Callout>
      )}

      <nav className="tabs" aria-label={instance.name} data-tour={embedded ? undefined : "instance-tabs"}>
        {lead && (
          <Link
            to={tabLink(lead.id)}
            viewTransition
            className={tab === lead.id ? "active" : ""}
            aria-current={tab === lead.id ? "page" : undefined}
          >
            {lead.icon} {lead.label}
          </Link>
        )}
        {TABS.filter(
          (t) =>
            (!t.permission || can(t.permission)) &&
            (!t.anyOf || t.anyOf.some((p) => can(p))) &&
            !(plain && t.id === "code") &&
            !(production && t.id === "mail"),
        ).map((t) => (
          <Link
            key={t.id}
            to={tabLink(t.id)}
            viewTransition
            className={tab === t.id ? "active" : ""}
            aria-current={tab === t.id ? "page" : undefined}
          >
            {t.icon} {all.tabs[t.label]}
          </Link>
        ))}
        {trail && (
          <Link
            to={tabLink(trail.id)}
            viewTransition
            className={tab === trail.id ? "active" : ""}
            aria-current={tab === trail.id ? "page" : undefined}
          >
            {trail.icon} {trail.label}
          </Link>
        )}
        <TabInk />
      </nav>

      <div className="rise tab-panel" key={tab}>
        {lead && tab === lead.id && lead.content}
        {trail && tab === trail.id && trail.content}
        {tab === "" && <Overview instance={instance} busy={busy} act={act} />}
        {tab === "activity" && <ActivityTab name={name} onOpen={setJobId} />}
        {tab === "code" && !plain && (
          <CodeTab
            instance={instance}
            canAdd={can("instances.update")}
            canRemove={can("instances.operate")}
            busy={busy}
            onAdd={() => setDialog("submodule")}
            act={act}
          />
        )}
        {tab === "logs" && can("instances.logs") && <LogsTab name={name} />}
        {tab === "domains" && (
          <PremiumSlot name="instance.domains" props={{ instance }} fallback={<DomainsCore instance={instance} />} />
        )}
        {tab === "settings" && can("instances.operate") && <SettingsTab instance={instance} plain={plain} />}
        {tab === "access" && can("instances.credentials") && <AccessTab instance={instance} />}
        {tab === "mail" && can("caught_mail.view") && !production && <MailTab instance={instance} />}
        {tab === "shell" && can("instances.shell") && <ShellTab instance={instance} />}
        {tab === "tools" && can("instances.profile") && <ToolsTab instance={instance} />}
        {tab === "upgrade" && can("instances.upgrade") && <UpgradeTab instance={instance} onJob={setJobId} />}
        {tab === "backups" && BACKUP_RIGHTS.some((p) => can(p)) && (
          <BackupsCard instance={instance} busy={busy} act={act} />
        )}
      </div>

      {jobId && <JobDrawer id={jobId} onClose={() => setJobId(null)} />}
      {dialog === "upgrade" && (
        <UpgradeDialog onClose={() => setDialog(null)} onRun={(modules) => act("upgrade", j.upgrade, { modules })} />
      )}
      {dialog === "branch" && (
        <BranchDialog
          instance={instance}
          onClose={() => setDialog(null)}
          onRun={(branch) => act("switch-branch", j.switchBranch, { branch })}
        />
      )}
      {dialog === "connect" && (
        <ConnectDialog onClose={() => setDialog(null)} onRun={(body) => act("connect-repository", j.connect, body)} />
      )}
      {dialog === "submodule" && (
        <SubmoduleDialog
          version={instance.odoo.version}
          onClose={() => setDialog(null)}
          onRun={(body) => act("add-submodule", j.addSubmodule, body)}
        />
      )}
      {dialog === "delete" && (
        <DeleteDialog name={name} production={production} after={afterDelete} onClose={() => setDialog(null)} />
      )}
      {(dialog === "pause" || dialog === "switch-off") && (
        <StopProductionDialog
          name={name}
          action={dialog}
          onClose={() => setDialog(null)}
          onRun={() => act(dialog, dialog === "pause" ? j.pause : j.switchOff)}
        />
      )}
      {dialog === "engine" && otherEngine(instance, offered) && (
        <EngineMoveDialog
          instance={instance}
          to={otherEngine(instance, offered)!}
          onClose={() => setDialog(null)}
          onRun={() =>
            act("change-engine", e.moveJob, {
              engine: otherEngine(instance, offered),
              ...(production ? { confirm_production: true } : {}),
            })
          }
        />
      )}
      {dialog === "rollback" && instance.rollback && (
        <RollbackDialog instance={instance} onClose={() => setDialog(null)} onRun={() => act("rollback", j.rollback)} />
      )}
    </Page>
  );
}

const PRODUCTION_CONFIRMED = ["pause", "switch-off", "restore", "rollback"];

/** Pausing or switching off a production instance takes its users offline: asked once more. */
function StopProductionDialog({
  name,
  action,
  onClose,
  onRun,
}: {
  name: string;
  action: "pause" | "switch-off";
  onClose: () => void;
  onRun: () => void;
}) {
  const all = useT(words);
  const t = all.stop;
  const c = useT(common).common;
  const verb = action === "pause" ? all.head.pause : all.head.switchOff;
  return (
    <Modal
      title={action === "pause" ? t.pauseTitle(name) : t.switchOffTitle(name)}
      description={t.production}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={action === "pause" ? <Pause /> : <Power />}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {verb}
          </Button>
        </>
      }
    >
      <Callout tone="warning">{action === "pause" ? t.pauseText : t.switchOffText}</Callout>
    </Modal>
  );
}

function RollbackDialog({ instance, onClose, onRun }: { instance: Instance; onClose: () => void; onRun: () => void }) {
  const rollback = instance.rollback!;
  const t = useT(words).backups;
  const c = useT(common).common;
  const typed = useTypedConfirm(instance.name, "rollback", instance.stage === "production");
  return (
    <Modal
      title={t.rollbackTitle}
      description={t.rollbackTo(dateTime(rollback.taken_at))}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Undo2 />}
            disabled={!typed.ready}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {t.rollbackWord}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Callout tone="warning">
          {instance.stage === "production" && (
            <>
              <b>{t.productionWarning}</b>{" "}
            </>
          )}
          {t.rollbackText(dateTime(rollback.taken_at))}
        </Callout>
        <p className="small muted">{t.rollbackAfter(dateTime(rollback.until), <bdi key="n">{instance.name}</bdi>)}</p>
        {typed.field}
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- activity
