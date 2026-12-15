// The Overview page, the first page after signing in: the panel in four figures, the projects (each
// with its production, its branches and its last deploy), what needs attention (failed updates, instances reaching
// the end of their lifetime, the queue for a place to run, orders and demos waiting), then the server's figures and,
// on request, its charts. Instances are reached inside their project and branch; standalone ones are on Projects.

import {
  ChevronDown,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  ClipboardCheck,
  CalendarClock,
  FolderGit2,
  FolderPlus,
  Plus,
  Search,
  TriangleAlert,
  Unplug,
} from "lucide-react";
import { useDeferredValue, useMemo, useState, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { useFigures, useHistory, useLiveInstances, useMetrics, useProjects, useSettings } from "@/api/queries";
import { useDemoRequests, useOrders, useSales } from "@/api/sales";
import type { Columns, Instance, InstanceStatus, Project } from "@/api/types";
import { Bars } from "@/components/charts/Bars";
import { LiveChart } from "@/components/charts/LiveChart";
import { Ring } from "@/components/charts/Ring";
import { CapacityQueue } from "@/components/CapacityQueue";
import { ExpiringSoon } from "@/components/ExpiringSoon";
import { RecentActivity } from "@/components/RecentActivity";
import { Page, PageHead, useCan } from "@/components/Shell";
import { Parts } from "@/components/Customise";
import { AREAS } from "@/lib/ui-layout-registry";
import { StatCard } from "@/components/StatCard";
import { LearnMore, PlusMenu, RollingNumber, SkeletonReveal } from "@/components/app/effects";
import { useEffectsOn } from "@/lib/effects";
import { Button, Callout, Empty, LoadFailed, Segmented, Skeleton } from "@/components/app/basics";
import { useT } from "@/i18n";
import dashboard from "@/i18n/dashboard";
import { expiringSoon } from "@/lib/expiry";
import { bytes, duration, ms, number, percent } from "@/lib/format";
import { readRemembered } from "@/lib/remembered";
import { oneOf, usePreference } from "@/lib/preferences";
import { OVERVIEW_TOUR } from "@/lib/tour";
import { ProjectCard, ProjectCardSkeleton, sortRows, useListSettings, useProjectRows } from "@/components/ProjectList";
import { Input } from "@/components/ui/input";
import projectWords from "@/i18n/projects";

/** One series over every instance, sample by sample (the samples of all instances share their times). */
function combine(instances: Record<string, Columns> | undefined, key: string, how: "sum" | "max" | "average") {
  const byTime = new Map<number, number[]>();
  for (const columns of Object.values(instances ?? {})) {
    columns.t.forEach((t, i) => {
      const value = columns[key]?.[i];
      if (value == null) return;
      const list = byTime.get(t) ?? [];
      list.push(value);
      byTime.set(t, list);
    });
  }
  const t = [...byTime.keys()].sort((a, b) => a - b);
  const values = t.map((x) => {
    const list = byTime.get(x)!;
    if (how === "max") return Math.max(...list);
    const sum = list.reduce((a, b) => a + b, 0);
    return how === "sum" ? sum : sum / list.length;
  });
  return { t, values };
}

type Measure = "cpu" | "memory" | "disk";
const MEASURES: Record<Measure, { value: (i: Instance) => number | null | undefined; format: (v: number) => string }> =
  {
    cpu: { value: (i) => i.usage?.cpu_percent, format: (v) => percent(v, 1) },
    memory: { value: (i) => i.usage?.memory_bytes, format: (v) => bytes(v) },
    disk: { value: (i) => i.usage?.disk_bytes, format: (v) => bytes(v) },
  };

function Charts({ instances }: { instances: Instance[] | undefined }) {
  const navigate = useNavigate();
  const history = useDeferredValue(useHistory().data); // drawn at low priority, as on the page (below)
  const [measure, setMeasure] = useState<Measure>("cpu");
  const words = useT(dashboard);
  const t = words.charts;
  const s = words.states;
  const traffic = useMemo(() => {
    const requests = combine(history?.instances, "requests_per_minute", "sum");
    const errors = combine(
      Object.fromEntries(
        Object.entries(history?.instances ?? {}).map(([name, c]) => [
          name,
          {
            ...c,
            errors: c.t.map((_, i) => ((c.requests_per_minute?.[i] ?? 0) * (c.error_rate_percent?.[i] ?? 0)) / 100),
          },
        ]),
      ),
      "errors",
      "sum",
    );
    return { t: requests.t, requests: requests.values, errors: errors.values };
  }, [history]);
  const response = useMemo(() => {
    const slowest = combine(history?.instances, "response_ms_p95", "max");
    const usual = combine(history?.instances, "response_ms_avg", "average");
    const at = new Map(usual.t.map((t, i) => [t, usual.values[i]!]));
    return { t: slowest.t, slowest: slowest.values, usual: slowest.t.map((t) => at.get(t) ?? null) };
  }, [history]);
  const states = useMemo(() => {
    const count = (statuses: InstanceStatus[]) => instances?.filter((i) => statuses.includes(i.status)).length ?? 0;
    return [
      { label: s.online, value: count(["online", "starting"]), color: "--positive" },
      { label: s.working, value: count(["busy", "creating"]), color: "--working" },
      { label: s.paused, value: count(["paused"]), color: "--idle" },
      { label: s.off, value: count(["switched_off", "stopped", "unknown"]), color: "--text-3" },
    ];
  }, [instances, s]);
  const chosen = MEASURES[measure];
  const bars = useMemo(
    () =>
      (instances ?? [])
        .map((i) => ({ label: i.name, value: chosen.value(i) ?? 0 }))
        .filter((b) => b.value > 0)
        .sort((a, b) => b.value - a.value)
        .slice(0, 8),
    [instances, chosen],
  );
  const totalRequests = traffic.requests.at(-1);

  return (
    <div className="dash-grid rise">
      <section className="card chart-card span-2">
        <div className="chart-head">
          <div>
            <h2>{t.requests}</h2>
            <p className="sub">
              {t.requestsText}
              {totalRequests != null ? t.now(number(totalRequests)) : ""}
            </p>
          </div>
          <span className="spacer" />
          <div className="legend">
            <span>
              <i style={{ background: "var(--brand)" }} /> {t.requests}
            </span>
            <span>
              <i style={{ background: "var(--negative)" }} /> {t.errors}
            </span>
          </div>
        </div>
        <div className="chart-body">
          <LiveChart
            t={traffic.t}
            height={220}
            format={(v) => number(v, v >= 10 ? 0 : 1)}
            series={[
              { label: t.requests, values: traffic.requests, color: "--brand", fill: true },
              { label: t.errors, values: traffic.errors, color: "--negative" },
            ]}
          />
        </div>
      </section>
      <section className="card chart-card">
        <div className="chart-head">
          <div>
            <h2>{t.instances}</h2>
            <p className="sub">{t.byState}</p>
          </div>
        </div>
        <div className="chart-body">
          {instances ? (
            <Ring
              parts={states}
              total={instances.length}
              caption={instances.length === 1 ? t.instanceWord : t.instancesWord}
            />
          ) : (
            <Skeleton height={160} width={160} />
          )}
        </div>
      </section>
      <section className="card chart-card span-2">
        <div className="chart-head">
          <div>
            <h2>{t.response}</h2>
            <p className="sub">{t.responseText}</p>
          </div>
          <span className="spacer" />
          <div className="legend">
            <span>
              <i style={{ background: "var(--brand)" }} /> {t.slowest}
            </span>
            <span>
              <i style={{ background: "var(--series-2)" }} /> {t.average}
            </span>
          </div>
        </div>
        <div className="chart-body">
          <LiveChart
            t={response.t}
            height={220}
            format={(v) => ms(v)}
            series={[
              { label: t.percentile, values: response.slowest, color: "--brand", fill: true },
              { label: t.average, values: response.usual, color: "--series-2" },
            ]}
          />
        </div>
      </section>
      <section className="card chart-card">
        <div className="chart-head">
          <div>
            <h2>{t.byInstance}</h2>
            <p className="sub">{t.measureNow(words.measures[measure])}</p>
          </div>
          <span className="spacer" />
          <Segmented<Measure>
            value={measure}
            onChange={setMeasure}
            options={[
              { value: "cpu", label: t.cpu },
              { value: "memory", label: words.measures.memory },
              { value: "disk", label: words.measures.disk },
            ]}
          />
        </div>
        <div className="chart-body">
          {bars.length ? (
            <Bars
              bars={bars}
              format={chosen.format}
              onPick={(name) => navigate(`/i/${name}`, { viewTransition: true })}
            />
          ) : (
            <p className="faint small" style={{ padding: "24px 4px" }}>
              {instances?.length ? t.nothingMeasured : t.noInstances}
            </p>
          )}
        </div>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- the overview

/** The address's filters of the former instance list (/?filter=expiring, ?view=, ?stage=): old links and bookmarks
 *  go to Projects, where instances are now, inside their project and branch. */
const LIST_PARAMS = ["filter", "view", "stage", "q"];
const FAILED: InstanceStatus[] = ["unreachable"];
const ASLEEP: InstanceStatus[] = ["paused", "switched_off", "stopped"];
const RUNNING: InstanceStatus[] = ["online", "starting"];
const SHOWN_PROJECTS = 6;

const isFailed = (i: Instance) => !!i.update_failure || FAILED.includes(i.status);

export function DashboardPage() {
  const [params] = useSearchParams();
  if (LIST_PARAMS.some((key) => params.has(key))) {
    const q = params.get("q");
    return <Navigate to={q ? `/projects?q=${encodeURIComponent(q)}` : "/projects"} replace />;
  }
  return <Overview />;
}

function Overview() {
  const can = useCan();
  const effects = useEffectsOn();
  const { overview: t, howMany } = useT(dashboard);
  const searchWords = useT(projectWords).browse;
  // the figures arrive several times a minute: drawn at low priority, so a click never waits for them
  const projectsQuery = useProjects();
  const { data: liveInstances } = useLiveInstances();
  const instances = useDeferredValue(liveInstances);
  const metrics = useDeferredValue(useMetrics().data);
  const figures = useFigures();
  const capacity = metrics?.capacity ?? null;
  const { data: settingList } = useSettings();
  const cardDays = Number(settingList?.find((s) => s.key === "expiry_card_days")?.value ?? 7);
  const expiring = expiringSoon(instances, cardDays, 1).total;
  const items = useAttention(instances, projectsQuery.data?.projects);
  const byName = useMemo(() => new Map((instances ?? []).map((i) => [i.name, i])), [instances]);
  const projects = projectsQuery.data?.projects;
  const rows = useProjectRows(projects, byName);
  const listSettings = useListSettings();
  const navigate = useNavigate();
  const counts = useMemo(() => {
    const count = (statuses: InstanceStatus[]) => instances?.filter((i) => statuses.includes(i.status)).length ?? 0;
    return { running: count(RUNNING), paused: count(ASLEEP) };
  }, [instances]);
  const attention = items.length + expiring;

  return (
    <Page>
      <PageHead
        title={t.title}
        tour={OVERVIEW_TOUR}
        actions={
          effects && can("instances.create") && can("projects.manage") ? (
            // both ways to start something new, from one "+" that opens into them
            <PlusMenu
              label={t.create}
              tour="overview-new"
              items={[
                { key: "project", label: t.newProject, to: "/projects/new", icon: <FolderPlus /> },
                { key: "instance", label: t.newInstance, to: "/new", icon: <Plus /> },
              ]}
            />
          ) : (
            <>
              {can("instances.create") && (
                <Button asChild variant="ghost">
                  <Link to="/new" viewTransition>
                    <Plus /> {t.newInstance}
                  </Link>
                </Button>
              )}
              {can("projects.manage") && (
                <Button asChild variant="primary" data-tour="overview-new">
                  <Link to="/projects/new" viewTransition>
                    <FolderPlus /> {t.newProject}
                  </Link>
                </Button>
              )}
            </>
          )
        }
      >
        {t.text}
      </PageHead>

      {capacity?.overloaded && capacity.alert && (
        <Callout tone="warning">
          {capacity.alert}{" "}
          <LearnMore to="/help/docs/ADMIN_GUIDE.md#how-many-instances-can-my-server-run">{howMany}</LearnMore>
        </Callout>
      )}

      <Parts
        area={AREAS.overview}
        parts={{
          "overview:summary": (
            <section className="card ov-summary stagger" data-tour="overview-summary" aria-label={t.title}>
              <SummaryTile
                to="/projects"
                label={t.tiles.projects}
                value={projects?.length}
                detail={t.tiles.projectsDetail(number(projects?.reduce((n, p) => n + p.branches.total, 0) ?? 0))}
              />
              <SummaryTile
                label={t.tiles.running}
                value={instances ? counts.running : undefined}
                detail={instances ? t.tiles.runningDetail(number(instances.length)) : "…"}
                tone="positive"
              />
              <SummaryTile
                label={t.tiles.paused}
                value={instances ? counts.paused : undefined}
                detail={t.tiles.pausedDetail}
                tone="idle"
              />
              <SummaryTile
                to="#attention"
                label={t.tiles.attention}
                value={instances && projects ? attention : undefined}
                detail={attention ? t.tiles.attentionSome : t.tiles.attentionNone}
                tone={attention ? "caution" : "positive"}
              />
            </section>
          ),
          "overview:projects": (
            <section className="stack" data-tour="overview-projects" aria-labelledby="ov-projects">
              <div className="ov-section-head">
                <h2 id="ov-projects" className="section-title">
                  {t.projects}
                </h2>
                <span className="spacer" />
                {(projects?.length ?? 0) > 0 && (
                  // the projects' search, from here: Enter opens Projects with the query (?q=)
                  <form
                    role="search"
                    className="input-group ov-search"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const q = String(new FormData(e.currentTarget).get("q") ?? "").trim();
                      navigate(q ? `/projects?q=${encodeURIComponent(q)}` : "/projects", { viewTransition: true });
                    }}
                  >
                    <Search />
                    <Input
                      name="q"
                      type="search"
                      placeholder={searchWords.search}
                      aria-label={searchWords.searchLabel}
                    />
                  </form>
                )}
                {(projects?.length ?? 0) > 0 && (
                  <Link to="/projects" viewTransition className="ov-more small">
                    {t.allProjects(number(projects!.length))} <ChevronRight className="flip-rtl" aria-hidden />
                  </Link>
                )}
              </div>
              {projectsQuery.isError && !projects ? (
                <div className="card">
                  <LoadFailed error={projectsQuery.error} onRetry={projectsQuery.refetch} />
                </div>
              ) : !projects ? (
                <div className="pl-grid">
                  {[0, 1, 2].map((i) => (
                    <ProjectCardSkeleton key={i} />
                  ))}
                </div>
              ) : projects.length ? (
                <div className="pl-grid stagger">
                  {sortRows(rows, "recent", listSettings.pins)
                    .slice(0, SHOWN_PROJECTS)
                    .map((row) => (
                      <ProjectCard key={row.project.id} row={row} />
                    ))}
                </div>
              ) : (
                <div className="card">
                  <Empty
                    icon={<FolderGit2 />}
                    title={t.noProjectsTitle}
                    action={
                      can("projects.manage") ? (
                        <Button asChild variant="primary">
                          <Link to="/projects/new" viewTransition>
                            <FolderPlus /> {t.newProject}
                          </Link>
                        </Button>
                      ) : undefined
                    }
                  >
                    {t.noProjectsText}
                  </Empty>
                </div>
              )}
            </section>
          ),
          "overview:attention": (
            <section className="stack" id="attention" data-tour="overview-attention" aria-labelledby="ov-attention">
              <div className="ov-section-head">
                <h2 id="ov-attention" className="section-title">
                  {t.attention.title}
                </h2>
                <span className="small muted">{t.attention.text}</span>
              </div>
              <Attention items={items} quiet={expiring > 0} />
              <CapacityQueue />
              <ExpiringSoon instances={instances} />
            </section>
          ),
          "overview:server": figures && (
            <section className="stack" aria-labelledby="ov-server">
              <div className="ov-section-head">
                <h2 id="ov-server" className="section-title">
                  {t.server}
                </h2>
                <span className="small muted">{t.serverText}</span>
              </div>
              <ServerFigures instances={instances} />
              <MoreCharts instances={instances} />
            </section>
          ),
          "overview:activity": <RecentActivity />,
        }}
      />
    </Page>
  );
}

function SummaryTile({
  label,
  value,
  detail,
  tone,
  to,
}: {
  label: string;
  value: number | undefined;
  detail: string;
  tone?: "positive" | "idle" | "caution";
  to?: string;
}) {
  const inside = (
    <>
      <span className="label">
        {tone && <span className={`ov-dot ${tone}`} aria-hidden />}
        {label}
      </span>
      <span className="figure">
        <SkeletonReveal loading={value === undefined} skeleton={<Skeleton height={30} width={48} />}>
          {value !== undefined && <RollingNumber value={value} from={0} />}
        </SkeletonReveal>
      </span>
      <span className="detail">{detail}</span>
    </>
  );
  if (!to) return <div className="ov-tile">{inside}</div>;
  if (to.startsWith("#"))
    return (
      <a className="ov-tile link" href={to}>
        {inside}
      </a>
    );
  return (
    <Link className="ov-tile link" to={to} viewTransition>
      {inside}
    </Link>
  );
}

export { productionOf } from "@/components/ProjectList";

// ---------------------------------------------------------------- needs attention

interface Item {
  key: string;
  tone: "negative" | "caution" | "info";
  icon: ReactNode;
  title: ReactNode;
  detail: ReactNode;
  to: string;
}

/** What needs someone, the most urgent first: failed updates and unreachable instances, changes made outside the
 *  panel and branches deleted on GitHub, then the orders and demo requests waiting (when Selling is on and the person
 *  may see them). Expiring instances and the queue have their own cards. */
export function useAttention(instances: Instance[] | undefined, projects: Project[] | undefined): Item[] {
  const t = useT(dashboard).overview.attention;
  const can = useCan();
  const { data: sales } = useSales();
  const seesOrders = !!sales && (can("orders.manage") || sales.me.layers.length > 0);
  const seesDemos = !!sales && (can("demos.manage") || sales.me.specialist);
  const { data: orders } = useOrders(seesOrders);
  const { data: demos } = useDemoRequests(seesDemos);
  return useMemo(() => {
    const names = new Map((projects ?? []).map((p) => [p.id, p.name]));
    const where = (i: Instance) =>
      [i.project ? (names.get(i.project.id) ?? i.project.name) : t.noProject, i.git.branch].filter(Boolean).join(" · ");
    const list: Item[] = [];
    for (const i of instances ?? []) {
      if (i.expired_at) continue; // on the Expiring soon card
      const reason = i.update_failure
        ? i.update_failure.rolled_back
          ? t.rolledBack
          : t.failed
        : i.status === "unreachable"
          ? t.unreachable
          : i.drift
            ? t.drift
            : i.git.branch_deleted_on_github
              ? t.branchDeleted
              : null;
      if (!reason) continue;
      const failed = isFailed(i);
      list.push({
        key: i.name,
        tone: failed ? "negative" : "caution",
        icon: failed ? i.status === "unreachable" ? <Unplug /> : <CircleAlert /> : <TriangleAlert />,
        title: <bdi>{i.name}</bdi>,
        detail: (
          <>
            {reason} · <bdi>{where(i)}</bdi>
          </>
        ),
        to: `/i/${encodeURIComponent(i.name)}`,
      });
    }
    list.sort((a, b) => (a.tone === b.tone ? 0 : a.tone === "negative" ? -1 : 1));
    const waiting = orders?.orders.filter((o) => o.status === "pending" || o.status === "install_failed").length ?? 0;
    if (waiting)
      list.push({
        key: "orders",
        tone: "info",
        icon: <ClipboardCheck />,
        title: t.orders(waiting),
        detail: t.ordersText,
        to: "/orders",
      });
    const toSchedule = demos?.requests.filter((d) => d.status === "new").length ?? 0;
    if (toSchedule)
      list.push({
        key: "demos",
        tone: "info",
        icon: <CalendarClock />,
        title: t.demos(toSchedule),
        detail: t.demosText,
        to: "/demos",
      });
    return list;
  }, [instances, projects, orders, demos, t]);
}

function Attention({ items, quiet }: { items: Item[]; quiet: boolean }) {
  const t = useT(dashboard).overview.attention;
  if (!items.length)
    return quiet ? null : (
      <div className="card ov-clear" role="status">
        <CircleCheck aria-hidden /> {t.clear}
      </div>
    );
  return (
    <ul className="card ov-attention" aria-label={t.title}>
      {items.map((item) => (
        <li key={item.key} data-tone={item.tone}>
          <Link to={item.to} viewTransition className="ov-item">
            <span className="ov-item-icon" aria-hidden>
              {item.icon}
            </span>
            <span className="ov-item-text">
              <span className="ov-item-title truncate">{item.title}</span>
              <span className="ov-item-detail truncate">{item.detail}</span>
            </span>
            <span className="ov-item-open small">
              <span className="text">{t.open}</span> <ChevronRight className="flip-rtl" aria-hidden />
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- the server

const average = (values: (number | null)[] | undefined) => {
  const numbers = (values ?? []).filter((v): v is number => v != null);
  return numbers.length ? numbers.reduce((a, b) => a + b, 0) / numbers.length : null;
};

function ServerFigures({ instances }: { instances: Instance[] | undefined }) {
  const metrics = useDeferredValue(useMetrics().data);
  const history = useDeferredValue(useHistory().data);
  const st = useT(dashboard).stats;
  const server = metrics?.server;
  const capacity = metrics?.capacity ?? null;
  const online = instances?.filter((i) => RUNNING.includes(i.status)).length ?? 0;
  const cpuAverage = average(history?.server.cpu_percent);
  const serverT = history?.server.t ?? [];
  const panelMemory = server?.panel_memory_bytes;
  const panelGb = panelMemory != null && panelMemory >= 1024 ** 3;
  // only once both figures are measured: a server just started reports none yet ("Measuring", never "NaN B free")
  const freeDisk =
    server?.disk_total_bytes != null && server.disk_used_bytes != null
      ? bytes(server.disk_total_bytes - server.disk_used_bytes)
      : null;
  return (
    <div className="grid-5 stagger ov-server">
      <StatCard
        label={st.processor}
        value={server?.cpu_percent}
        unit="%"
        trend={{ t: serverT, values: history?.server.cpu_percent ?? [], max: 100 }}
        detail={
          cpuAverage != null
            ? st.cpuDetail(percent(cpuAverage), server?.cores != null ? number(server.cores) : "…")
            : st.cores(server?.cores != null ? number(server.cores) : "…")
        }
      />
      <StatCard
        label={st.memory}
        value={server?.memory_percent}
        unit="%"
        trend={{ t: serverT, values: history?.server.memory_percent ?? [], max: 100 }}
        detail={
          server?.memory_total_bytes != null
            ? st.of(bytes(server.memory_used_bytes), bytes(server.memory_total_bytes))
            : st.measuring
        }
      />
      <StatCard
        label={st.disk}
        value={server?.disk_percent}
        unit="%"
        trend={{ t: serverT, values: history?.server.disk_percent ?? [], max: 100 }}
        detail={
          freeDisk
            ? capacity?.disk.more_instances != null
              ? st.freeRoom(freeDisk, number(capacity.disk.more_instances))
              : st.free(freeDisk)
            : st.measuring
        }
      />
      <StatCard
        label={st.panel}
        value={
          panelMemory == null ? undefined : panelGb ? panelMemory / 1024 ** 3 : Math.round(panelMemory / 1024 ** 2)
        }
        decimals={panelGb ? 1 : 0}
        unit={panelGb ? " GB" : " MB"}
        trend={{ t: serverT, values: history?.server.panel_memory_bytes ?? [] }}
        detail={
          server?.panel_memory_peak_bytes != null
            ? st.panelDetail(bytes(server.panel_memory_peak_bytes), percent(server.panel_cpu_percent ?? 0, 1))
            : st.measuring
        }
      />
      <StatCard
        label={st.running}
        value={capacity?.running ?? server?.instances_running ?? (instances ? online : undefined)}
        unit={
          capacity?.hard_limit
            ? st.ofLimit(number(capacity.hard_limit))
            : capacity
              ? st.ofAbout(number(capacity.comfortable))
              : instances
                ? st.ofAll(number(instances.length))
                : undefined
        }
        trend={{
          t: serverT,
          values: history?.server.instances_running ?? [],
          max: Math.max(1, capacity?.hard_limit ?? capacity?.comfortable ?? 0, instances?.length ?? 1),
          color: capacity && capacity.headroom < 0 ? "--caution" : undefined,
        }}
        detail={
          capacity?.hard_limit
            ? [
                st.limitDetail(number(Math.max(0, capacity.hard_limit - capacity.running))),
                capacity.running_production ? st.includingProduction(number(capacity.running_production)) : "",
              ]
                .filter(Boolean)
                .join(" · ")
            : capacity
              ? capacity.headroom > 0
                ? st.room(number(capacity.headroom), number(instances?.length ?? 0))
                : capacity.headroom === 0
                  ? st.asMany(number(instances?.length ?? 0))
                  : st.more(number(instances?.length ?? 0))
              : server?.uptime_seconds
                ? st.serverUp(duration(server.uptime_seconds))
                : st.online
        }
      />
    </div>
  );
}

/** The four charts of the last hour, opened on request (remembered in this browser). */
function MoreCharts({ instances }: { instances: Instance[] | undefined }) {
  const t = useT(dashboard).overview;
  const [open, setOpen] = usePreference<"open" | "closed">(
    "overview.charts",
    readRemembered("overview.charts", ["open", "closed"], "closed"),
    oneOf(["open", "closed"] as const),
  );
  return (
    <div className="ov-charts">
      <button
        type="button"
        className="ov-disclosure"
        aria-expanded={open === "open"}
        aria-controls="ov-charts-body"
        onClick={() => setOpen(open === "open" ? "closed" : "open")}
      >
        <ChevronDown className="ov-disclosure-icon" aria-hidden />
        <span>
          <span className="ov-disclosure-title">{t.charts}</span>
          <span className="small muted">{t.chartsText}</span>
        </span>
      </button>
      {open === "open" && (
        <div id="ov-charts-body">
          <Charts instances={instances} />
        </div>
      )}
    </div>
  );
}
