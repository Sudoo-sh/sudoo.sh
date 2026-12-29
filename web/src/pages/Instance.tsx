import {
  Activity,
  Archive,
  ArrowUpCircle,
  ArrowRightLeft,
  Boxes,
  Box,
  Code2,
  FolderGit2,
  Package,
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
  Copy,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useCapacity, useFrameworks, useInstance } from "@/api/queries";
import { type Instance, type Permission } from "@/api/types";
import { AskAi } from "@/components/AskAi";
import { useConfirm } from "@/components/app/confirm";
import { Monogram } from "@/components/InstanceCard";
import { Installing } from "@/components/Installing";
import { NotAnswering } from "@/components/NotAnswering";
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
import { JobBanner } from "@/components/JobProgress";
import { ReadyToApply } from "@/components/ReadyToApply";
import { DeployQueued } from "@/components/DeployQueue";
import { DeletedBranch } from "@/components/DeletedBranch";
import { CommitHash } from "@/components/CommitHash";
import { ConnectButton } from "@/components/ConnectAs";
import { EngineMoveDialog, otherEngine, useOfferedEngines } from "@/components/EngineMove";
import { Page, usePageTitleParts } from "@/components/Shell";
import { Tour } from "@/components/Tour";
import { useMe } from "@/components/Session";
import { askTour, INSTANCE_TOUR } from "@/lib/tour";
import tourWords from "@/i18n/tour";
import { Button, Callout, Skeleton, Status, Tag } from "@/components/app/basics";
import { FromBackupNote } from "@/components/RestoreToNew";
import { Menu, MenuItem, MenuSeparator } from "@/components/app/overlay";
import { RowMenu, type RowItems } from "@/components/app/row-menu";
import { useHero } from "@/components/app/motion";
import { OverflowLinks } from "@/components/app/OverflowLinks";
import common from "@/i18n/common";
import { useDone } from "@/components/app/effects";
import { StateButton } from "@/components/app/state-button";
import { useLocale, useT } from "@/i18n";
import words from "@/i18n/instance";
import buildWords, { buildText } from "@/i18n/build-reasons";
import importWords from "@/i18n/import-site";
import { PartControls, useDropTarget, useLayout } from "@/components/Customise";
import { isHidden, renamed, shown as shownParts } from "@/lib/ui-layout";
import { AREAS } from "@/lib/ui-layout-registry";
import engineWords from "@/i18n/kubernetes";
import { ago, dateTime } from "@/lib/format";
import { CreatingInstance, MissingInstance } from "./InstanceCreating";
import { CapacityNote } from "@/components/NewInstanceParts";

import { useCanIn } from "./instance/permissions";
import { Overview } from "./instance/Overview";
import { BackupsCard } from "./instance/Backups";
import { CutoverChecklist } from "@/components/CutoverChecklist";
import { InboundMailCard } from "@/components/MailChecks";
import { RecoveryCard } from "@/components/RecoveryCard";
import { ActivityTab, JobList } from "./instance/ActivityTab";
export { JobList };
import { CodeTab } from "./instance/CodeTab";
import { LogsTab } from "./instance/LogsTab";
import { SettingsTab } from "./instance/SettingsTab";
import { AccessTab } from "./instance/AccessTab";
import {
  BranchDialog,
  ConnectDialog,
  DeleteDialog,
  heldCopy,
  SubmoduleDialog,
  InstallDialog,
  UpgradeDialog,
} from "./instance/dialogs";
export { DeleteDialog, SubmoduleDialog };
import { ReleasesDialog } from "./instance/ReleasesDialog";
import { useRun, useStopInstalling } from "./instance/run";
import { RollbackDialog, StopProductionDialog } from "./instance/productionDialogs";
import { RefreshCopyDialog } from "./instance/RefreshCopyDialog";
import { UnfinishedCopy } from "./instance/UnfinishedCopy";
import { isCopied } from "@/lib/copies";
import { pathPart } from "@/lib/path-part";
import { appNames, applicationOf, kindOf, runsOdoo, versionOf } from "@/lib/runs";
import { serverReason } from "@/lib/server-reasons";
export { useRun };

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

/** The tabs that work for whatever an instance runs; the others are for Odoo (web/framework_gate.py). */
const ANY_FRAMEWORK_TABS = ["", "activity", "backups", "logs", "shell", "domains", "settings", "access"];

const tabPart = (id: string) => `instance-tab:${id || "overview"}`;

/** The tabs the role may open, as the interface layout orders, names and hides them (the open tab always shows); in
 *  Customise mode each one carries its handle, eye and Rename. */
function InstanceTabs({ tabs, tab, tabLink }: { tabs: typeof TABS; tab: string; tabLink: (tab: string) => string }) {
  const layout = useLayout();
  const locale = useLocale();
  const all = useT(words);
  const area = AREAS.instanceTabs;
  const ids = tabs.map((t) => tabPart(t.id));
  const order = shownParts(ids, area.id, layout.rules, layout.editing ? ids : [tabPart(tab)]);
  return (
    <>
      {order.map((part) => {
        const t = tabs.find((item) => tabPart(item.id) === part)!;
        const original = all.tabs[t.label];
        return (
          <InstanceTabLink
            key={t.id}
            part={part}
            to={tabLink(t.id)}
            active={tab === t.id}
            icon={t.icon}
            label={renamed(layout.rules, part, locale) ?? original}
            original={original}
            hidden={layout.editing && isHidden(layout.rules, part)}
          />
        );
      })}
    </>
  );
}

function InstanceTabLink({
  part,
  to,
  active,
  icon,
  label,
  original,
  hidden,
}: {
  part: string;
  to: string;
  active: boolean;
  icon: React.ReactNode;
  label: string;
  original: string;
  hidden: boolean;
}) {
  const layout = useLayout();
  const drop = useDropTarget(AREAS.instanceTabs, part);
  const link = (
    <Link to={to} viewTransition className={active ? "active" : ""} aria-current={active ? "page" : undefined}>
      {icon} {label}
    </Link>
  );
  if (!layout.editing) return link;
  return (
    <span className="tab-part" data-hidden={hidden || undefined} {...drop}>
      {link}
      <PartControls area={AREAS.instanceTabs} id={part} name={original} horizontal />
    </span>
  );
}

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

/** What the failed update said: in the reader's language where the reason came as data, else the server's sentence. */
function UpdateFailureText({ failure }: { failure: NonNullable<Instance["update_failure"]> }) {
  const b = useT(words).banners;
  const found = useT(buildWords);
  const why = failure.build && buildText(found, failure.build);
  if (!why) return serverReason(failure.message);
  const next = failure.next_try;
  // no pause after the first failed download: due from the moment it failed
  const now = !!next && !!failure.failed_at && next <= failure.failed_at;
  return [why.reason, why.kept, why.todo, next && (now ? b.triedNext : b.triedAfter(dateTime(next)))]
    .filter(Boolean)
    .join(" ");
}

export function InstancePage() {
  const { name = "", tab = "" } = useParams();
  const tabs = useT(words).tabs;
  const layout = useLayout();
  const locale = useLocale();
  // the open tab names the browser tab's title before the instance ("Logs · acme-main · Sudoo.sh"), as the
  // interface layout names it; the overview keeps the instance and its project
  const known = TABS.find((item) => item.id === tab);
  usePageTitleParts(tab && known ? [renamed(layout.rules, tabPart(tab), locale) ?? tabs[known.label]] : null);
  return <InstanceView name={name} tab={tab} />;
}

/** An instance's page: its head, banners and tabs. On its own at /i/<name>/<tab>, or inside a project's branch pane
 *  (`embedded`), where `tabLink` keeps the tabs' links in the project, the project is not named again, and a deleted
 *  instance leads back to `afterDelete`. */
export function InstanceView({
  name,
  tab: asked,
  tabLink = (id: string) => `/i/${pathPart(name)}${id ? `/${pathPart(id)}` : ""}`,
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
  const stopInstalling = useStopInstalling(name);
  const capacity = useCapacity();
  const all = useT(words);
  // the title an instance card's name moves into when the page opens (components/app/motion.tsx useHero)
  const hero = useHero<HTMLElement>(`instance:${name}`);
  const t = all.head;
  const more = useT(common).common.more;
  const layout = useLayout();
  const locale = useLocale();
  const j = all.jobs;
  const b = all.banners;
  const r = all.refresh;
  const imported = useT(importWords);
  const [dialog, setDialog] = useState<
    | null
    | "upgrade"
    | "install"
    | "branch"
    | "delete"
    | "submodule"
    | "rollback"
    | "connect"
    | "pause"
    | "switch-off"
    | "restart"
    | "engine"
    | "releases"
    | "refresh-copy"
  >(null);
  // CONFIRM_PRODUCTION_RESTART (missing: on): Restart on a production instance asks first
  const askRestart = useMe().confirm_production_restart !== false;
  const [confirm, question] = useConfirm();
  const e = useT(engineWords);
  const navigate = useNavigate();
  // a copy is a new instance: only while the panel offers new ones of what this one runs
  const { data: frameworks } = useFrameworks(!!instance && !instance.odoo);
  const copyOffered = !!frameworks?.some((f) => f.offered && f.id === instance?.runtime?.framework);
  const { data: offered } = useOfferedEngines(instance?.odoo?.version ?? "", !!instance?.odoo && can("instances.move"));

  const finished = (action: string) => (run.finished?.action === action ? run.finished : null);
  const restarted = useDone(finished("restart")?.id, !!finished("restart")?.ok);
  const updated = useDone(finished("update")?.id, !!finished("update")?.ok);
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
  const odoo = runsOdoo(instance); // false: another framework, with only what works for it (web/framework_gate.py)
  const updates = odoo ? instance.source !== "plain" : true; // whether there is newer code to get
  const noCode = odoo && !instance.git.repository;
  const plain = instance.source === "plain"; // no repository: nothing to update, no branch, no submodules
  const asleep = ["paused", "switched_off", "stopped"].includes(instance.status);
  // a copy of production that is not safe yet: the server neither starts nor updates it (built_code.must_be_finished)
  // nor an instance another one's data was not made ready in (unfinished_copy), nor one whose import was cut off
  const unfinished = !!instance.safe_copy?.unfinished || !!instance.unfinished_copy || !!instance.import_unfinished;
  const production = instance.stage === "production";
  const allowedTabs = TABS.filter(
    (t) =>
      (!t.permission || can(t.permission)) &&
      (!t.anyOf || t.anyOf.some((p) => can(p))) &&
      (odoo || ANY_FRAMEWORK_TABS.includes(t.id)) &&
      !(plain && t.id === "code") &&
      !(production && t.id === "mail"),
  );
  // an address may name a tab this instance does not have, or the person may not open: it shows the first one
  const has = asked === lead?.id || asked === trail?.id || allowedTabs.some((item) => item.id === asked);
  const tab = has ? asked : (lead?.id ?? "");
  // the tabs as the interface layout orders, names and hides them; the open tab always shows
  const arrangedTabs = shownParts(
    allowedTabs.map((item) => tabPart(item.id)),
    AREAS.instanceTabs.id,
    layout.rules,
    [tabPart(tab)],
  ).map((part) => {
    const item = allowedTabs.find((each) => tabPart(each.id) === part)!;
    return { id: item.id, icon: item.icon, label: renamed(layout.rules, part, locale) ?? all.tabs[item.label] };
  });
  // on a production instance, what replaces or stops its data says so: the dialogs ask first, the request confirms
  const act = (action: string, title: string, body?: Record<string, unknown>) =>
    run.mutate({
      action,
      title,
      body: production && PRODUCTION_CONFIRMED.includes(action) ? { ...body, confirm_production: true } : body,
    });
  const restart = () => (production && askRestart ? setDialog("restart") : act("restart", j.restart));
  // Restart and Get latest code say what they are doing while their job runs (the job names itself by its English
  // title), and that it is done for a moment after it succeeded
  const runs = (action: string, title: string) =>
    (run.isPending && run.variables?.action === action) || instance.current_job?.action === title;

  // the "..." menu, and the menu a right click on the instance's name and details opens
  const moreItems: RowItems | undefined =
    can("instances.update") || can("instances.operate")
      ? (close) => {
          const item = (fn: () => void) => () => {
            close();
            fn();
          };
          return (
            <>
              {/* the header's own buttons, when the header is too narrow for them */}
              {can("instances.update") && !asleep && (
                <MenuItem className="header-secondary-item" disabled={busy} onSelect={item(restart)}>
                  <RotateCw /> {t.restart}
                </MenuItem>
              )}
              {can("instances.update") && updates && (
                <MenuItem
                  className="header-secondary-item"
                  disabled={busy || noCode || unfinished}
                  onSelect={item(() => act("update", j.update))}
                >
                  <DownloadCloud /> {t.getLatest}
                </MenuItem>
              )}
              {!odoo && can("instances.update") && (
                <MenuItem disabled={busy || unfinished} onSelect={item(() => setDialog("releases"))}>
                  <ArrowUpCircle /> {t.changeRelease}
                </MenuItem>
              )}
              {isCopied(instance) && copyOffered && can("instances.create") && can("instances.restore") && (
                <MenuItem
                  onSelect={item(() =>
                    navigate(`/new?copy=${encodeURIComponent(instance.name)}`, { viewTransition: true }),
                  )}
                >
                  <Copy /> {t.safeCopy}
                </MenuItem>
              )}
              {instance.safe_copy && can("instances.restore") && (
                <MenuItem disabled={busy} onSelect={item(() => setDialog("refresh-copy"))}>
                  <RefreshCw /> {t.refreshCopy}
                </MenuItem>
              )}
              {odoo && !plain && (
                <MenuItem
                  disabled={busy || !instance.git.repository}
                  onSelect={item(() => act("update-submodules", j.updateSubmodules))}
                >
                  <RefreshCw /> {t.updateSubmodules}
                </MenuItem>
              )}
              {can("instances.operate") && (
                <>
                  {odoo && (
                    <>
                      <MenuItem disabled={busy || unfinished} onSelect={item(() => setDialog("install"))}>
                        <Package /> {t.installModules}
                      </MenuItem>
                      <MenuItem disabled={busy} onSelect={item(() => setDialog("upgrade"))}>
                        <Zap /> {t.upgradeModules}
                      </MenuItem>
                    </>
                  )}
                  {!odoo ? null : plain ? (
                    <MenuItem disabled={busy} onSelect={item(() => setDialog("connect"))}>
                      <FolderGit2 /> {t.connectRepository}
                    </MenuItem>
                  ) : (
                    <MenuItem disabled={busy || !instance.git.repository} onSelect={item(() => setDialog("branch"))}>
                      <GitBranch /> {t.switchBranch}
                    </MenuItem>
                  )}
                  {odoo && (
                    <>
                      <MenuItem disabled={busy} onSelect={item(() => act("update-images", j.updateImages))}>
                        <ArrowUpCircle /> {t.updateImages}
                      </MenuItem>
                      <MenuSeparator />
                    </>
                  )}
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
                      onSelect={item(() => (production ? setDialog("switch-off") : act("switch-off", j.switchOff)))}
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
        }
      : undefined;

  return (
    <Page>
      <div className="page-head">
        <RowMenu label={t.moreActions} items={moreItems}>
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
                    to={`/projects/${pathPart(instance.project.id)}`}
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
                <Tag mono>{versionOf(instance)}</Tag>
                <Tag>{kindOf(instance)}</Tag>
                {instance.engine === "kubernetes" && (
                  <span title={e.onKubernetes}>
                    <Tag tone="accent" icon={<Boxes />}>
                      {e.kubernetes}
                    </Tag>
                  </span>
                )}
                {!odoo ? (
                  <span className="row mono xsmall" style={{ gap: 4 }}>
                    {instance.git.branch ? (
                      <>
                        <GitBranch size={14} strokeWidth={1.5} /> <bdi dir="ltr">{instance.git.branch}</bdi>
                      </>
                    ) : (
                      <>
                        <Box size={14} strokeWidth={1.5} /> <bdi dir="ltr">{appNames(instance)}</bdi>
                      </>
                    )}
                  </span>
                ) : plain ? (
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
                    <Globe size={14} strokeWidth={1.5} />{" "}
                    <bdi dir="ltr">{instance.url.replace(/^https?:\/\//, "")}</bdi>
                  </a>
                )}
              </div>
            </div>
          </div>
        </RowMenu>
        {/* one way to open Odoo; on narrow screens Restart and Get latest code move into the "more" menu
            (.header-secondary, styles/_layout.scss) */}
        <div className="actions">
          {!embedded && <InstanceTourButton />}
          {instance.url && !asleep && (!instance.lock || can("instances.logs")) && (
            <ConnectButton instance={instance} connectAs={odoo && can("instances.connect")} />
          )}
          {can("instances.update") &&
            (asleep ? (
              <Button
                variant="primary"
                icon={<Play />}
                disabled={busy || unfinished || !!capacity?.blocked}
                onClick={() => act("start", j.start)}
              >
                {t.start}
              </Button>
            ) : (
              <StateButton
                className="header-secondary"
                icon={<RotateCw />}
                labels={{ idle: t.restart, busy: t.restarting, done: t.restarted }}
                running={runs("restart", "Restart")}
                done={restarted}
                disabled={busy || unfinished}
                onClick={restart}
              />
            ))}
          {can("instances.update") && updates && (
            <StateButton
              className="header-secondary"
              icon={<DownloadCloud />}
              labels={{ idle: t.getLatest, busy: t.gettingLatest, done: t.gotLatest }}
              running={runs("update", "Get latest code")}
              done={updated}
              disabled={busy || noCode || unfinished}
              onClick={() => act("update", j.update)}
            />
          )}
          {/* several servers (premium): Move to another server */}
          <PremiumSlot name="instance.actions" props={{ instance, busy, onJob: setJobId }} />
          {moreItems && (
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
              {moreItems}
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
      {instance.installing && (
        <Installing
          found={instance.installing}
          onStop={
            can("instances.operate")
              ? async () => {
                  const { stop, stopText } = all.install;
                  if (await confirm({ title: stop, text: stopText, action: stop, danger: true })) stopInstalling();
                }
              : undefined
          }
        />
      )}
      {question}
      {instance.not_answering && !busy && (
        <NotAnswering
          found={instance.not_answering}
          onWay={
            can("instances.operate")
              ? async (way, ask) => {
                  if (await confirm({ ...ask, title: ask.action, danger: true })) act("unblock", j.unblock, { way });
                }
              : undefined
          }
        />
      )}
      {instance.unfinished_copy && !busy && (
        <UnfinishedCopy
          instance={instance}
          mayRestore={can("instances.restore")}
          onBackups={
            arrangedTabs.some((each) => each.id === "backups")
              ? () => navigate(tabLink("backups"), { viewTransition: true })
              : null
          }
          onJob={setJobId}
        />
      )}
      {instance.import_unfinished && !busy && (
        <Callout tone="danger">
          <b>{imported.unfinishedTitle}</b> {imported.unfinishedText}
        </Callout>
      )}
      {instance.safe_copy?.unfinished && !instance.import_unfinished && !busy && (
        <Callout tone="danger">
          <b>{r.unfinishedTitle}</b> {r.unfinishedText}
          {can("instances.restore") && (
            <div style={{ marginTop: 8 }}>
              <Button size="sm" icon={<RefreshCw />} onClick={() => setDialog("refresh-copy")}>
                {r.run}
              </Button>
            </div>
          )}
        </Callout>
      )}
      {instance.rollback && (!unfinished || instance.import_unfinished) && can("instances.restore") && (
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
        <DeletedBranch
          instance={instance}
          busy={busy}
          canBackUp={can("instances.operate") && BACKUP_RIGHTS.some((p) => can(p))}
          canOperate={can("instances.operate")}
          canDelete={can("instances.delete")}
          onBackUp={() => act("backup", j.backup)}
          onSwitchOff={() => (production ? setDialog("switch-off") : act("switch-off", j.switchOff))}
          onDelete={() => setDialog("delete")}
        />
      )}
      {instance.update_failure && (
        <Callout tone={instance.update_failure.rolled_back ? "warning" : "danger"}>
          <b>
            {instance.update_failure.rolled_back ? b.updateUndone : b.updateNotUndone}
            {instance.update_failure.failed_at ? ` ${ago(instance.update_failure.failed_at)}` : ""}.
          </b>{" "}
          <UpdateFailureText failure={instance.update_failure} />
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
      {instance.update_failure && instance.project && (
        <AskAi project={instance.project.id} kind="instance" target={instance.name} />
      )}
      {odoo && !plain && (
        <DeployQueued name={instance.name} production={production} canUpdate={can("instances.update")} busy={busy} />
      )}
      {odoo && !plain && (
        <ReadyToApply
          name={instance.name}
          production={production}
          canApply={can("instances.update")}
          busy={busy}
          repository={instance.git.repository}
        />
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
          version={versionOf(instance)}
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

      {/* the tabs that fit stay in the row, the others are under More (as a project's tabs); the interface layout
          orders, renames and hides them (the open tab always shows), and Customise mode draws them with their controls */}
      {layout.editing ? (
        <nav className="tabs" aria-label={instance.name}>
          {lead && (
            <Link to={tabLink(lead.id)} viewTransition className={tab === lead.id ? "active" : ""}>
              {lead.icon} {lead.label}
            </Link>
          )}
          <InstanceTabs tab={tab} tabLink={tabLink} tabs={allowedTabs} />
          {trail && (
            <Link to={tabLink(trail.id)} viewTransition className={tab === trail.id ? "active" : ""}>
              {trail.icon} {trail.label}
            </Link>
          )}
        </nav>
      ) : (
        <OverflowLinks
          label={instance.name}
          more={more}
          tour={embedded ? undefined : "instance-tabs"}
          links={[
            ...(lead ? [{ to: tabLink(lead.id), label: lead.label, icon: lead.icon, current: tab === lead.id }] : []),
            ...arrangedTabs.map((t) => ({ to: tabLink(t.id), label: t.label, icon: t.icon, current: tab === t.id })),
            ...(trail
              ? [{ to: tabLink(trail.id), label: trail.label, icon: trail.icon, current: tab === trail.id }]
              : []),
          ]}
        />
      )}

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
        {tab === "logs" && can("instances.logs") && <LogsTab instance={instance} asleep={asleep} />}
        {tab === "domains" && (
          <PremiumSlot name="instance.domains" props={{ instance }} fallback={<DomainsCore instance={instance} />} />
        )}
        {tab === "settings" && can("instances.operate") && <SettingsTab instance={instance} plain={plain} />}
        {tab === "access" && can("instances.credentials") && <AccessTab instance={instance} openJob={setJobId} />}
        {odoo && tab === "mail" && can("caught_mail.view") && !production && (
          <div className="stack">
            <InboundMailCard instance={instance} canSend={can("instances.operate")} />
            <MailTab instance={instance} />
          </div>
        )}
        {tab === "shell" && can("instances.shell") && <ShellTab instance={instance} />}
        {odoo && tab === "tools" && can("instances.profile") && <ToolsTab instance={instance} />}
        {odoo && tab === "upgrade" && can("instances.upgrade") && (
          <div className="stack">
            {production && <CutoverChecklist instance={instance} />}
            <UpgradeTab instance={instance} onJob={setJobId} />
          </div>
        )}
        {tab === "backups" && BACKUP_RIGHTS.some((p) => can(p)) && (
          <div className="stack">
            <BackupsCard instance={instance} busy={busy} act={act} />
            {production && odoo && <RecoveryCard instance={instance} canRestore={can("instances.restore")} />}
          </div>
        )}
      </div>

      {jobId && <JobDrawer id={jobId} onClose={() => setJobId(null)} />}
      {dialog === "upgrade" && (
        <UpgradeDialog onClose={() => setDialog(null)} onRun={(modules) => act("upgrade", j.upgrade, { modules })} />
      )}
      {dialog === "install" && (
        <InstallDialog
          instance={instance}
          onClose={() => setDialog(null)}
          onRun={(modules) => act("install-modules", j.installModules, { modules })}
        />
      )}
      {dialog === "releases" && (
        <ReleasesDialog
          instance={instance}
          onClose={() => setDialog(null)}
          onRun={(releases) => act("change-release", j.changeRelease, { releases })}
        />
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
          version={versionOf(instance)}
          onClose={() => setDialog(null)}
          onRun={(body) => act("add-submodule", j.addSubmodule, body)}
        />
      )}
      {dialog === "delete" && (
        <DeleteDialog
          name={name}
          runs={applicationOf(instance)}
          production={production}
          copy={heldCopy(instance)}
          cutOffImport={instance.import_unfinished ? { last_state_at: instance.import_last_state_at } : null}
          after={afterDelete}
          onClose={() => setDialog(null)}
        />
      )}
      {(dialog === "pause" || dialog === "switch-off" || dialog === "restart") && (
        <StopProductionDialog
          name={name}
          runs={applicationOf(instance)}
          action={dialog}
          onClose={() => setDialog(null)}
          onRun={() => act(dialog, { pause: j.pause, "switch-off": j.switchOff, restart: j.restart }[dialog])}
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
      {dialog === "refresh-copy" && instance.safe_copy && (
        <RefreshCopyDialog
          copy={instance.safe_copy}
          onClose={() => setDialog(null)}
          onRun={() => act("refresh-copy", j.refreshCopy)}
        />
      )}
      {dialog === "rollback" && instance.rollback && (
        <RollbackDialog instance={instance} onClose={() => setDialog(null)} onRun={() => act("rollback", j.rollback)} />
      )}
    </Page>
  );
}

// restart: only reached on production after its question (CONFIRM_PRODUCTION_RESTART), or with the setting off,
// when the server does not ask for the flag
const PRODUCTION_CONFIRMED = [
  "pause",
  "switch-off",
  "restart",
  "restore",
  "restore-from-storage",
  "rollback",
  "switch-branch",
  "change-release",
  "unblock",
  "install-modules",
];
