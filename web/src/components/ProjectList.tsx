// How projects are listed (the Projects page, and the Overview's projects): cards made for scanning, or one row per
// project in a list. Each shows the same few facts, one per line: the name with its production's state (the only
// colour), the production address, the last deploy (commit, hash, when, who), then the repository (or, for a
// Workspace project of the store, the customer company), branches, instances and the Odoo version. Search matches
// the name, repository, branches, addresses, company and version (lib/search.ts), and highlights what matched.

import { GitBranch, GitCommitHorizontal } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { Link } from "react-router";
import { useOrders, useSales } from "@/api/sales";
import type { Instance, InstanceStatus, Project } from "@/api/types";
import { useCan } from "@/components/Session";
import { Skeleton } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/projects";
import { ago, fullDateTime } from "@/lib/format";
import { matches, matchRanges } from "@/lib/search";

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
}

const RANK: Record<Stage3, number> = { production: 0, staging: 1, development: 2 };
type Stage3 = "production" | "staging" | "development";

/** The rows of `projects`, with what their instances say (and, for those who may see the orders, which ones the
 *  store made for a customer's Workspace). */
export function useProjectRows(projects: Project[] | undefined, instances: Map<string, Instance>): ProjectRow[] {
  const workspaces = useWorkspaces();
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
          workspace: workspaces.get(project.id) ?? null,
          deployedAt: project.last_deploy?.at ?? null,
          expired: !!instance?.expired_at,
        };
      }),
    [projects, instances, workspaces],
  );
}

/** {project id: customer} of the projects the store made for a customer's Workspace (its orders come from the
 *  store's API); empty for those who may not see the orders. */
function useWorkspaces(): Map<string, string> {
  const can = useCan();
  const { data: sales } = useSales();
  const sees = !!sales && (can("orders.manage") || sales.me.layers.length > 0);
  const { data } = useOrders(sees);
  return useMemo(() => {
    const found = new Map<string, string>();
    for (const order of data?.orders ?? [])
      if (order.project && order.created_by.startsWith("api:store") && order.status !== "cancelled")
        found.set(order.project, order.customer_name);
    return found;
  }, [data]);
}

/** What a search looks through: the name, repository, branches, addresses, company and Odoo version. */
export const searchFields = (row: ProjectRow): string[] => [
  row.project.name,
  row.project.repository.full_name,
  ...row.branches,
  ...row.addresses.map((a) => a.replace(/^https?:\/\//, "")),
  row.workspace ?? "",
  row.project.odoo.version,
];

export const searchRows = (rows: ProjectRow[], query: string) =>
  rows.filter((row) => matches(query, searchFields(row)));

/** Failed first, then a production stopped at the end of its lifetime, paused, off, updating, live, none. */
const ATTENTION: Record<ProductionState, number> = { failed: 0, paused: 2, off: 3, updating: 4, live: 5, none: 6 };
const attentionOf = (row: ProjectRow) =>
  row.expired ? 1 : ATTENTION[row.state] - (row.project.attention.length ? 0.5 : 0);

export function sortRows(rows: ProjectRow[], sort: ProjectSort): ProjectRow[] {
  const byName = (a: ProjectRow, b: ProjectRow) => a.project.name.localeCompare(b.project.name);
  const recent = (a: ProjectRow, b: ProjectRow) => (b.deployedAt ?? "").localeCompare(a.deployedAt ?? "");
  return [...rows].sort((a, b) =>
    sort === "name"
      ? byName(a, b)
      : sort === "attention"
        ? attentionOf(a) - attentionOf(b) || recent(a, b) || byName(a, b)
        : recent(a, b) || byName(a, b),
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

/** A project as a card: the whole card opens the project; the address opens its production Odoo. */
export function ProjectCard({ row, query = "", tour }: { row: ProjectRow; query?: string; tour?: string }) {
  const t = useT(words).browse;
  const { project } = row;
  return (
    <article className="card pl-card" data-state={row.state} data-tour={tour}>
      <div className="pl-head">
        <Link to={`/projects/${project.id}`} viewTransition className="pl-name truncate">
          <bdi>
            <Highlight text={project.name} query={query} />
          </bdi>
        </Link>
        <StateBadge state={row.state} />
      </div>
      <div className="pl-line">
        <Address row={row} query={query} />
      </div>
      <div className="pl-line pl-commit">
        <GitCommitHorizontal aria-hidden className="pl-icon" />
        <Deploy row={row} />
      </div>
      <div className="pl-foot">
        <Source row={row} query={query} />
        <span className="pl-fact">{t.branches(project.branches.total)}</span>
        <Instances row={row} />
        <span className="pl-version" dir="ltr">
          <Highlight text={project.odoo.version} query={query} />
        </span>
      </div>
    </article>
  );
}

export function ProjectCardSkeleton() {
  return (
    <div className="card pl-card" aria-hidden>
      <div className="pl-head">
        <Skeleton height={18} width="55%" />
        <Skeleton height={18} width={56} />
      </div>
      <Skeleton height={14} width="70%" />
      <Skeleton height={14} width="85%" />
      <Skeleton height={14} width="60%" />
    </div>
  );
}

/** The list view: one row per project with the same facts in columns; the headers sort it. */
export function ProjectTable({
  rows,
  query,
  sort,
  onSort,
}: {
  rows: ProjectRow[];
  query: string;
  sort: ProjectSort;
  onSort: (sort: ProjectSort) => void;
}) {
  const t = useT(words).browse;
  const c = t.columns;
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
    <div className="card pl-table" role="table" aria-label={t.searchLabel}>
      <div className="pl-tr pl-thead" role="row">
        {header(c.project, "name")}
        {header(c.status, "attention")}
        {header(c.address)}
        {header(c.deploy, "recent")}
        {header(c.branches)}
        {header(c.instances)}
      </div>
      {rows.map((row) => (
        <div className="pl-tr" role="row" key={row.project.id} data-state={row.state}>
          <div role="cell" className="pl-cell-name">
            <Link to={`/projects/${row.project.id}`} viewTransition className="pl-name truncate">
              <bdi>
                <Highlight text={row.project.name} query={query} />
              </bdi>
            </Link>
            <Source row={row} query={query} />
          </div>
          <div role="cell">
            <StateBadge state={row.state} />
          </div>
          <div role="cell" className="pl-cell-address">
            <Address row={row} query={query} />
          </div>
          <div role="cell" className="pl-cell-deploy">
            <Deploy row={row} compact />
          </div>
          <div role="cell" className="pl-num">
            {row.project.branches.total}
          </div>
          <div role="cell">
            <Instances row={row} />
          </div>
        </div>
      ))}
    </div>
  );
}
