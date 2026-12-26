// How projects are listed (the Projects page, and the Overview's projects): cards made for scanning, or one row per
// project in a list. A card has the banner and icon, the name with the person's star (PROJECT_PINS) and the health dot
// (PROJECT_HEALTH_DOT), the production's state, then its facts in a grid: production address, last deploy, branches,
// running instances and the Odoo version; the tags (PROJECT_TAGS_MAX), the people with access (PROJECT_CARD_PEOPLE)
// and the quick actions (PROJECT_QUICK_ACTIONS), each only for those whose role allows it. Search matches the name,
// repository, branches, addresses, company, version and tags (lib/search.ts), and highlights what matched.

import { HealthBadge } from "./ProjectHealth";
import { useQueryClient } from "@tanstack/react-query";
import {
  ExternalLink,
  GitBranch,
  GitCommitHorizontal,
  Rocket,
  ScrollText,
  Settings2,
  Star,
  Tags as TagsIcon,
} from "lucide-react";
import { Fragment, useId, useMemo, useState, type CSSProperties, type ReactNode } from "react";
import { useColumns } from "@/components/Customise";
import { Link, useNavigate } from "react-router";
import { api, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { Instance, InstanceStatus, Project, ProjectListSettings } from "@/api/types";
import { Button, Skeleton } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { ActionButtons, actionItems, type RowAction } from "@/components/app/row-actions";
import { RowMenu } from "@/components/app/row-menu";
import { ProjectBanner, ProjectIcon } from "@/components/ProjectArt";
import { useCan, useMe } from "@/components/Session";
import { useT } from "@/i18n";
import cardWords from "@/i18n/project-cards";
import words from "@/i18n/projects";
import { ago, fullDateTime } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Avatar } from "@/components/Avatar";
import { LikeBurst } from "@/components/app/effects";
import { RequestDialog } from "@/components/ClientAccess";
import { healthOf } from "@/lib/project-health";
import { matches, matchRanges } from "@/lib/search";
import { useEffectSurface } from "@/visual-effects/surfaces";
import { otherVersion, projectKind, projectRuns, projectVersion } from "@/lib/runs";

const ALL_ON: ProjectListSettings = {
  pins: true,
  tags: true,
  tags_max: 8,
  people: 4,
  health: true,
  quick_actions: true,
};

/** What the project lists show on this panel (the session says; an older panel: everything). */
export function useListSettings(): ProjectListSettings {
  const me = useMe() as ReturnType<typeof useMe> | null;
  return me?.project_list ?? ALL_ON;
}

export type ProductionState = "live" | "updating" | "failed" | "paused" | "off" | "none";
export type ProjectSort = "recent" | "name" | "attention";
export const PROJECT_SORTS: readonly ProjectSort[] = ["recent", "name", "attention"];
export const PRODUCTION_STATES: readonly ProductionState[] = ["live", "updating", "failed", "paused", "off", "none"];

const RUNNING: InstanceStatus[] = ["online", "starting"];
const WORKING: InstanceStatus[] = ["busy", "creating"];
const ASLEEP: InstanceStatus[] = ["paused", "switched_off", "stopped"];
const isFailed = (i: Instance) => !!i.update_failure || i.status === "unreachable";

/** The state of a project's production: the worst of its production instances (a failure first). */
export function productionOf(members: Instance[]): { state: ProductionState; instance: Instance | null } {
  const live = members.filter((i) => i.stage === "production");
  const pick = (test: (i: Instance) => boolean) => live.find(test) ?? null;
  const failing = pick(isFailed);
  if (failing) return { state: "failed", instance: failing };
  if (!live.length) return { state: "none", instance: null };
  const running = pick((i) => RUNNING.includes(i.status));
  if (running) return { state: "live", instance: running };
  const working = pick((i) => WORKING.includes(i.status));
  if (working) return { state: "updating", instance: working };
  const paused = pick((i) => i.status === "paused");
  if (paused) return { state: "paused", instance: paused };
  return { state: "off", instance: live[0]! };
}

export interface ProjectRow {
  project: Project;
  state: ProductionState;
  production: Instance | null;
  /** the production Odoo's address, or null */
  address: string | null;
  running: number;
  paused: number;
  /** branches the caller sees: production's and those its instances follow */
  branches: string[];
  /** every address of its instances (production and staging first) */
  addresses: string[];
  /** a Workspace project of the store: the customer company */
  workspace: string | null;
  /** when its last deploy ended (ISO), or null */
  deployedAt: string | null;
  /** its production ended its lifetime (stopped, waiting for deletion) */
  expired: boolean;
  /** its instances the caller sees, production first */
  members: Instance[];
  /** the caller pinned it (PROJECT_PINS) */
  pinned: boolean;
}

const RANK: Record<Stage3, number> = { production: 0, staging: 1, development: 2 };
type Stage3 = "production" | "staging" | "development";

/** The rows of `projects`, with what their instances say. */
export function useProjectRows(projects: Project[] | undefined, instances: Map<string, Instance>): ProjectRow[] {
  return useMemo(
    () =>
      (projects ?? []).map((project) => {
        const members = project.instances.names
          .map((n) => instances.get(n))
          .filter((i): i is Instance => !!i)
          .sort((a, b) => (RANK[a.stage as Stage3] ?? 3) - (RANK[b.stage as Stage3] ?? 3));
        const { state, instance } = productionOf(members);
        const branches = [
          ...new Set([...project.production_branches, ...members.map((i) => i.git.branch ?? "").filter(Boolean)]),
        ];
        const addresses = [
          ...new Set(
            members.flatMap((i) =>
              [i.url, i.managed_name?.url, i.managed_name?.hostname].filter((a): a is string => !!a),
            ),
          ),
        ];
        return {
          project,
          state,
          production: instance,
          address: instance?.url ?? null,
          running: members.filter((i) => RUNNING.includes(i.status)).length,
          paused: members.filter((i) => ASLEEP.includes(i.status)).length,
          branches,
          addresses,
          workspace: project.workspace ? (project.workspace.customer ?? project.workspace.product ?? "") : null,
          deployedAt: project.last_deploy?.at ?? null,
          expired: !!instance?.expired_at,
          members,
          pinned: !!project.pinned,
        };
      }),
    [projects, instances],
  );
}

/** The instance that says the version of a project that is not Odoo: its production, else its first. */
const mainMember = (row: Pick<ProjectRow, "production" | "members">) => row.production ?? row.members[0];

/** What a search looks through: the name, repository, branches, addresses, company and Odoo version. */
export const searchFields = (row: ProjectRow): string[] => [
  row.project.name,
  row.project.repository?.full_name ?? "",
  ...row.branches,
  ...row.addresses.map((a) => a.replace(/^https?:\/\//, "")),
  row.workspace ?? "",
  projectVersion(row.project) || projectRuns(row.project, mainMember(row)),
  ...(row.project.tags ?? []),
];

export const searchRows = (rows: ProjectRow[], query: string) =>
  rows.filter((row) => matches(query, searchFields(row)));

/** Failed first, then a production stopped at the end of its lifetime, paused, off, updating, live, none. */
const ATTENTION: Record<ProductionState, number> = { failed: 0, paused: 2, off: 3, updating: 4, live: 5, none: 6 };
const attentionOf = (row: ProjectRow) =>
  row.expired ? 1 : ATTENTION[row.state] - (row.project.attention.length ? 0.5 : 0);

/** Sorted by `sort`; with `pinsFirst`, the pinned projects come first (each group sorted the same way). Projects shut
 *  to this person (closed or locked by their client) always come last: nothing in them can be opened from here. */
export function sortRows(rows: ProjectRow[], sort: ProjectSort, pinsFirst = false): ProjectRow[] {
  const byName = (a: ProjectRow, b: ProjectRow) => a.project.name.localeCompare(b.project.name);
  const recent = (a: ProjectRow, b: ProjectRow) => (b.deployedAt ?? "").localeCompare(a.deployedAt ?? "");
  const pins = (a: ProjectRow, b: ProjectRow) => (pinsFirst ? Number(b.pinned) - Number(a.pinned) : 0);
  const shutLast = (a: ProjectRow, b: ProjectRow) => Number(!!a.project.shut) - Number(!!b.project.shut);
  return [...rows].sort(
    (a, b) =>
      shutLast(a, b) ||
      pins(a, b) ||
      (sort === "name"
        ? byName(a, b)
        : sort === "attention"
          ? attentionOf(a) - attentionOf(b) || recent(a, b) || byName(a, b)
          : recent(a, b) || byName(a, b)),
  );
}

/** `text` with the parts the query matched marked. */
export function Highlight({ text, query }: { text: string; query: string }) {
  const ranges = matchRanges(text, query);
  if (!ranges.length) return <>{text}</>;
  const parts: ReactNode[] = [];
  let at = 0;
  ranges.forEach(([start, end], i) => {
    if (start > at) parts.push(text.slice(at, start));
    parts.push(<mark key={i}>{text.slice(start, end)}</mark>);
    at = end;
  });
  if (at < text.length) parts.push(text.slice(at));
  return <>{parts}</>;
}

const shortAddress = (url: string) => url.replace(/^https?:\/\//, "").replace(/\/$/, "");

export function StateBadge({ state }: { state: ProductionState }) {
  const t = useT(words).browse.states;
  return (
    <span className="pl-state" data-state={state}>
      <span className="dot" aria-hidden />
      {t[state]}
    </span>
  );
}

function Address({ row, query }: { row: ProjectRow; query: string }) {
  const t = useT(words).browse;
  if (!row.address) return <span className="pl-none">{t.noAddress}</span>;
  return (
    <a className="pl-address truncate" href={row.address} target="_blank" rel="noreferrer" dir="ltr">
      <Highlight text={shortAddress(row.address)} query={query} />
    </a>
  );
}

function Deploy({ row, compact }: { row: ProjectRow; compact?: boolean }) {
  const t = useT(words).browse;
  const deploy = row.project.last_deploy;
  if (!deploy) return <span className="pl-none">{t.noDeploy}</span>;
  const who = deploy.commit?.author || (deploy.by && deploy.by !== "system" ? deploy.by : null);
  return (
    <span className="pl-deploy" title={deploy.at ? fullDateTime(deploy.at) : undefined}>
      {deploy.status === "failed" && <span className="pl-failed-dot" aria-hidden />}
      {!compact && deploy.commit?.subject && (
        <bdi className="pl-subject truncate" dir="auto">
          {deploy.commit.subject}
        </bdi>
      )}
      <span className="pl-meta">
        {deploy.commit?.sha && (
          <code className="pl-sha" dir="ltr">
            {deploy.commit.sha.slice(0, 7)}
          </code>
        )}
        <span>{deploy.at ? ago(deploy.at) : ""}</span>
        {who && !compact && (
          <span className="truncate">
            {t.deployBy("")}
            <bdi>{who}</bdi>
          </span>
        )}
      </span>
    </span>
  );
}

function Source({ row, query }: { row: ProjectRow; query: string }) {
  const t = useT(words).browse;
  if (!row.project.repository)
    return (
      <span className="pl-source truncate">
        {row.project.odoo && <span className="pl-badge">{t.plain}</span>}
        <bdi>
          <Highlight text={projectRuns(row.project, mainMember(row))} query={query} />
        </bdi>
      </span>
    );
  return row.workspace ? (
    <span className="pl-source truncate">
      <span className="pl-badge">{t.workspace}</span>
      <bdi>
        <Highlight text={row.workspace} query={query} />
      </bdi>
    </span>
  ) : (
    <span className="pl-source truncate" dir="ltr">
      <GitBranch aria-hidden />
      <bdi className="truncate">
        <Highlight text={row.project.repository.full_name} query={query} />
      </bdi>
    </span>
  );
}

function Instances({ row }: { row: ProjectRow }) {
  const all = useT(words);
  const t = all.browse;
  if (!row.running && !row.paused) return <span className="pl-none">{all.list.noInstances}</span>;
  return (
    <span className="pl-counts">
      {row.running > 0 && <span>{t.running(row.running)}</span>}
      {row.paused > 0 && <span>{t.paused(row.paused)}</span>}
    </span>
  );
}

/** The person's star on a project: pinned projects come first in their lists (PROJECT_PINS). */
export function PinButton({ project }: { project: Project }) {
  const t = useT(cardWords);
  const toast = useToast();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  // each press that stars the project bursts once (LikeBurst); unstarring is quiet
  const [bursts, setBursts] = useState(0);
  const on = !!project.pinned;
  const toggle = async () => {
    if (!on) setBursts((n) => n + 1);
    setBusy(true);
    try {
      if (on) await api.del(`/projects/${pathPart(project.id)}/pin`);
      else await api.put(`/projects/${pathPart(project.id)}/pin`, {});
      await client.invalidateQueries({ queryKey: keys.projects });
    } catch (error) {
      toast("error", t.pinFailed, errorText(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <button
      type="button"
      className="pl-pin"
      aria-pressed={on}
      aria-label={on ? t.unpin(project.name) : t.pin(project.name)}
      title={on ? t.pinned : undefined}
      disabled={busy}
      onClick={() => void toggle()}
    >
      <Star aria-hidden className="like-star" key={bursts} data-pop={bursts > 0 || undefined} />
      {bursts > 0 && <LikeBurst key={`burst-${bursts}`} />}
    </button>
  );
}

/** Green, amber or red from the production instance's state and checks; the tooltip says why (PROJECT_HEALTH_DOT). */
export function HealthDot({ row }: { row: ProjectRow }) {
  const t = useT(cardWords).health;
  const id = useId();
  const { level, reasons } = healthOf(row.production, {
    deployFailed: row.project.last_deploy?.status === "failed",
    attention: row.project.attention.some((name) => name !== row.production?.name),
  });
  const text = reasons.map((reason) => t.reasons[reason]).join(" ");
  return (
    <span className="pl-health" data-level={level}>
      <button type="button" className="pl-health-dot" aria-label={t.label(t.levels[level])} aria-describedby={id} />
      <span role="tooltip" id={id} className="pl-tip">
        <strong>{t.label(t.levels[level])}</strong> {text}
      </span>
    </span>
  );
}

/** Up to PROJECT_CARD_PEOPLE people with access, as initials, and "+N" for the others. */
function People({ project }: { project: Project }) {
  const t = useT(cardWords).people;
  const people = project.people;
  if (!people || !people.total) return <span />;
  const more = people.total - people.shown.length;
  return (
    <span
      className="pl-people avatar-group"
      role="img"
      aria-label={t.label(people.total)}
      title={people.shown.map((p) => p.display_name).join(", ")}
    >
      {/* under the pointer the avatars spread apart and each shows its name (styles/_effects.scss) */}
      {people.shown.map((p, i) => (
        <span
          key={p.name}
          className="avatar-group-item"
          data-name={p.display_name}
          style={{ "--i": i } as CSSProperties}
        >
          <Avatar name={p.display_name} picture={p.picture_url} className="pl-avatar" />
        </span>
      ))}
      {more > 0 && (
        <span
          className="pl-avatar pl-more"
          aria-hidden
          title={t.more(more)}
          style={{ "--i": people.shown.length } as CSSProperties}
        >
          +{more}
        </span>
      )}
    </span>
  );
}

function Tags({ project, query }: { project: Project; query: string }) {
  const t = useT(cardWords).tags;
  if (!project.tags?.length) return null;
  return (
    <ul className="pl-tags" aria-label={t.label}>
      {project.tags.map((tag) => (
        <li key={tag} className="pl-tag">
          <bdi>
            <Highlight text={tag} query={query} />
          </bdi>
        </li>
      ))}
    </ul>
  );
}

/** Open Odoo, deploy, logs, settings and tags, each only when the role allows it (the server checks again): the
 *  buttons of a project's card and the right-click menu of the card and of its row in the list. None when
 *  PROJECT_QUICK_ACTIONS is off. */
function useProjectActions(row: ProjectRow, onTags?: (project: Project) => void) {
  const shown = useListSettings();
  const t = useT(cardWords);
  const a = t.actions;
  const can = useCan();
  const toast = useToast();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const { project, production } = row;
  const canDeploy = !!production && !!project.repository && production.source !== "plain" && can("instances.update");
  const deploy = async () => {
    if (!production) return;
    setBusy(true);
    try {
      const job = await api.post<{ id?: string }>(`/instances/${pathPart(production.name)}/actions/update`, {});
      toast("success", a.deployStarted, a.deployStartedText);
      await client.invalidateQueries({ queryKey: keys.instances });
      setConfirm(false);
      if (job && typeof job === "object" && "id" in job && job.id)
        navigate(`/i/${pathPart(production.name)}/activity?job=${encodeURIComponent(job.id)}`);
    } catch (error) {
      toast("error", a.deployFailed, errorText(error));
    } finally {
      setBusy(false);
    }
  };
  const word = (text: string) => <span className="pl-action-word">{text}</span>;
  const actions: RowAction[] = [];
  if (shown.quick_actions && !project.shut) {
    const open = project.odoo ? a.open : a.openOther(projectKind(project));
    if (row.address)
      actions.push({
        id: "open",
        label: open,
        icon: <ExternalLink aria-hidden />,
        href: row.address,
        newTab: true,
        button: { words: word(open), name: project.odoo ? a.openLabel(project.name) : a.openOtherLabel(project.name) },
      });
    if (canDeploy)
      actions.push({
        id: "deploy",
        label: a.deploy,
        icon: <Rocket aria-hidden />,
        run: () => setConfirm(true),
        button: { words: word(a.deploy), name: a.deployLabel(project.name) },
      });
    if (production && can("instances.logs"))
      actions.push({
        id: "logs",
        label: a.logs,
        icon: <ScrollText aria-hidden />,
        to: `/i/${pathPart(production.name)}/logs`,
        button: { words: word(a.logs), name: a.logsLabel(project.name) },
      });
    if (can("projects.manage"))
      actions.push({
        id: "settings",
        label: a.settings,
        icon: <Settings2 aria-hidden />,
        to: `/projects/${pathPart(project.id)}/settings`,
        button: { words: word(a.settings), name: a.settingsLabel(project.name) },
      });
    if (onTags && shown.tags)
      actions.push({
        id: "tags",
        label: t.tags.edit,
        icon: <TagsIcon aria-hidden />,
        run: () => onTags(project),
        button: { words: null, name: t.tags.editLabel(project.name), title: t.tags.edit },
      });
  }
  const dialog = confirm && production && (
    <Modal
      title={a.deployTitle(project.name)}
      description={a.deployText(production.git.branch ?? project.production_branches[0] ?? "")}
      onClose={() => setConfirm(false)}
      footer={
        <>
          <Button variant="ghost" onClick={() => setConfirm(false)} disabled={busy}>
            {a.cancel}
          </Button>
          <Button variant="primary" loading={busy} onClick={() => void deploy()}>
            {a.deployConfirm}
          </Button>
        </>
      }
    />
  );
  return { actions, dialog, label: a.label(project.name) };
}

/** A project as a card: the whole card opens the project; the star, the address and the actions stay above it. */
export function ProjectCard({
  row,
  query = "",
  tour,
  onTags,
}: {
  row: ProjectRow;
  query?: string;
  tour?: string;
  /** an administrator edits its tags (the page opens the window) */
  onTags?: (project: Project) => void;
}) {
  const b = useT(words).browse;
  const frost = useEffectSurface("frost");
  const t = useT(cardWords);
  const shown = useListSettings();
  const { project } = row;
  const { actions, dialog, label: actionsLabel } = useProjectActions(row, onTags);
  const [asking, setAsking] = useState(false);
  const shut = project.shut;
  if (shut) {
    // shut to this person (the admin setting closed_projects_shut): the name, the ribbon with the client's reason
    // and Ask for access; nothing of what is inside, and no link to it
    const label = shut.state === "locked" ? t.shut.locked : t.shut.closed;
    return (
      <article className="card pl-card pl-shut" data-state="shut" data-tour={tour}>
        <div className="pl-banner" aria-hidden>
          <ProjectBanner project={project} />
        </div>
        <span className="pl-ribbon" title={shut.reason || label} tabIndex={0} role="note">
          {label}
        </span>
        <div className="pl-head">
          <ProjectIcon project={project} size="lg" />
          <div className="pl-title">
            <div className="pl-title-line">
              <span className="pl-name truncate">
                <bdi>
                  <Highlight text={project.name} query={query} />
                </bdi>
              </span>
            </div>
            <div className="pl-title-sub">{shut.by ? t.shut.by(shut.by) : null}</div>
          </div>
        </div>
        {shut.reason && <p className="muted">{shut.reason}</p>}
        <p className="muted">{t.shut.note}</p>
        <Button variant="default" className="pl-ask" onClick={() => setAsking(true)}>
          {t.shut.ask}
        </Button>
        {asking && (
          <RequestDialog projectId={project.id} branch={null} where={project.name} onClose={() => setAsking(false)} />
        )}
      </article>
    );
  }
  return (
    <RowMenu
      label={actionsLabel}
      items={actionItems(actions)}
      to={`/projects/${pathPart(project.id)}`}
      address={row.address}
    >
      <article
        className="card pl-card"
        data-state={row.state}
        data-pinned={row.pinned || undefined}
        data-tour={tour}
        {...frost}
      >
        <div className="pl-banner" aria-hidden>
          <ProjectBanner project={project} />
        </div>
        <div className="pl-head">
          <ProjectIcon project={project} size="lg" />
          <div className="pl-title">
            <div className="pl-title-line">
              {shown.health && <HealthDot row={row} />}
              <Link to={`/projects/${pathPart(project.id)}`} viewTransition data-row-link className="pl-name truncate">
                <bdi>
                  <Highlight text={project.name} query={query} />
                </bdi>
              </Link>
              {shown.pins && <PinButton project={project} />}
            </div>
            <div className="pl-title-sub">
              <StateBadge state={row.state} />
              <HealthBadge health={project.health} />
              <Source row={row} query={query} />
            </div>
          </div>
        </div>
        <dl className="pl-facts">
          <div className="pl-fact-wide">
            <dt>{t.facts.production}</dt>
            <dd>
              <Address row={row} query={query} />
            </dd>
          </div>
          <div className="pl-fact-wide">
            <dt>{t.facts.deploy}</dt>
            <dd className="pl-commit">
              <GitCommitHorizontal aria-hidden className="pl-icon" />
              <Deploy row={row} />
            </dd>
          </div>
          <div>
            <dt>{t.facts.branches}</dt>
            <dd>{b.branches(project.branches.total)}</dd>
          </div>
          <div>
            <dt>{t.facts.running}</dt>
            <dd>{t.runningOf(row.running, row.members.length)}</dd>
          </div>
          <div>
            <dt>{project.odoo ? t.facts.version : projectKind(project)}</dt>
            <dd>
              <span className="pl-version" dir="ltr">
                <Highlight
                  text={
                    project.odoo
                      ? `${project.odoo.version}${project.odoo.edition === "enterprise" ? " EE" : ""}`
                      : otherVersion(project, mainMember(row)) || "—"
                  }
                  query={query}
                />
              </span>
            </dd>
          </div>
        </dl>
        {shown.tags && <Tags project={project} query={query} />}
        <div className="pl-foot">
          <People project={project} />
          {actions.length > 0 && (
            <div className="pl-actions" role="group" aria-label={actionsLabel}>
              <ActionButtons actions={actions} />
            </div>
          )}
        </div>
        {dialog}
      </article>
    </RowMenu>
  );
}

export function ProjectCardSkeleton() {
  return (
    <div className="card pl-card" aria-hidden>
      <div className="pl-banner" />
      <div className="pl-head">
        <Skeleton height={64} width={64} />
        <Skeleton height={18} width="55%" />
      </div>
      <Skeleton height={14} width="70%" />
      <Skeleton height={14} width="85%" />
      <Skeleton height={14} width="60%" />
      <Skeleton height={28} width="100%" />
    </div>
  );
}

/** The list view's columns after the project's name (always first), in their default order; the interface layout
 *  and each person's own choice hide or move them (components/Customise.tsx useColumns). */
export const PROJECT_COLUMNS = ["status", "address", "deploy", "branches", "instances"] as const;
const PROJECT_NAME_TRACK = "minmax(180px, 2fr)";
const PROJECT_TRACKS: Record<string, string> = {
  status: "130px",
  address: "minmax(140px, 1.6fr)",
  deploy: "minmax(130px, 1.2fr)",
  branches: "80px",
  instances: "minmax(110px, 1fr)",
};

/** A project's row of the list view, with the menu a right click on it opens. */
function ListRow({
  row,
  onTags,
  children,
}: {
  row: ProjectRow;
  onTags?: (project: Project) => void;
  children: ReactNode;
}) {
  const { actions, dialog, label } = useProjectActions(row, onTags);
  const to = row.project.shut ? undefined : `/projects/${pathPart(row.project.id)}`;
  return (
    <>
      <RowMenu label={label} items={actionItems(actions)} to={to} address={to && row.address}>
        <div className="pl-tr" role="row" data-state={row.state}>
          {children}
        </div>
      </RowMenu>
      {dialog}
    </>
  );
}

/** The list view: one row per project with the same facts in columns; the headers sort it. */
export function ProjectTable({
  rows,
  query,
  sort,
  onSort,
  onTags,
}: {
  rows: ProjectRow[];
  query: string;
  sort: ProjectSort;
  onSort: (sort: ProjectSort) => void;
  /** an administrator edits a project's tags from its right-click menu */
  onTags?: (project: Project) => void;
}) {
  const t = useT(words).browse;
  const c = t.columns;
  const shown = useListSettings();
  const columns = useColumns("projects", PROJECT_COLUMNS).shown;
  const tracks = columns.map((id) => PROJECT_TRACKS[id]).join(" ");
  const changed = columns.join() !== PROJECT_COLUMNS.join();
  const header = (label: string, by?: ProjectSort) =>
    by ? (
      <div role="columnheader" aria-sort={sort === by ? (by === "name" ? "ascending" : "descending") : "none"}>
        <button type="button" className="pl-sort" data-active={sort === by || undefined} onClick={() => onSort(by)}>
          {label}
        </button>
      </div>
    ) : (
      <div role="columnheader">{label}</div>
    );
  return (
    <div
      className="card pl-table"
      role="table"
      aria-label={t.searchLabel}
      style={changed ? ({ "--pl-columns": `${PROJECT_NAME_TRACK} ${tracks}` } as CSSProperties) : undefined}
    >
      <div className="pl-tr pl-thead" role="row">
        {header(c.project, "name")}
        {columns.map((id) => (
          <Fragment key={id}>
            {id === "status"
              ? header(c.status, "attention")
              : id === "deploy"
                ? header(c.deploy, "recent")
                : header(c[id as keyof typeof c])}
          </Fragment>
        ))}
      </div>
      {rows.map((row) => (
        <ListRow key={row.project.id} row={row} onTags={onTags}>
          <div role="cell" className="pl-cell-name">
            <ProjectIcon project={row.project} size="sm" />
            <div className="pl-cell-text">
              <span className="pl-title-line">
                {shown.health && <HealthDot row={row} />}
                <Link
                  to={`/projects/${pathPart(row.project.id)}`}
                  viewTransition
                  data-row-link
                  className="pl-name truncate"
                >
                  <bdi>
                    <Highlight text={row.project.name} query={query} />
                  </bdi>
                </Link>
                {shown.pins && <PinButton project={row.project} />}
              </span>
              <Source row={row} query={query} />
            </div>
          </div>
          {columns.map((id) => (
            <Fragment key={id}>
              {id === "status" && (
                <div role="cell" className="pl-cell-status">
                  <StateBadge state={row.state} />
                </div>
              )}
              {id === "address" && (
                <div role="cell" className="pl-cell-address">
                  <Address row={row} query={query} />
                </div>
              )}
              {id === "deploy" && (
                <div role="cell" className="pl-cell-deploy">
                  <Deploy row={row} compact />
                </div>
              )}
              {id === "branches" && (
                <div role="cell" className="pl-num pl-cell-branches">
                  {row.project.branches.total}
                </div>
              )}
              {id === "instances" && (
                <div role="cell" className="pl-cell-instances">
                  <Instances row={row} />
                </div>
              )}
            </Fragment>
          ))}
        </ListRow>
      ))}
    </div>
  );
}
