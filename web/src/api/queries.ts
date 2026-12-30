// Every read of the API as a TanStack Query hook. The live event stream (live.ts) keeps these caches current, so
// most of them never need to ask again.

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { pathPart, pathParts } from "@/lib/path-part";
import type { WorkItem } from "@/lib/plugin-work";
import { api, ApiError } from "./client";
import type {
  PushRepository,
  BranchCreateAccess,
  PanelHealth,
  WaitingRequest,
  QueuedDeploy,
  DeletedInstance,
  AuditFacets,
  ProfileDetail,
  ProfilerState,
  LicenceStatus,
  LicenceText,
  ShellOptions,
  ShellSession,
  AccountRequest,
  AccountRequestPolicy,
  Invitation,
  InvitationPolicy,
  Alert,
  Billing,
  Receipt,
  Account,
  CatalogPlugin,
  MailTemplate,
  CatalogPluginDetail,
  InstalledPlugin,
  MarketplaceStatus,
  PluginNotice,
  CheckoutSession,
  Recommendation,
  AuditEntry,
  Backup,
  BranchBuildOptions,
  BuildOptionsChange,
  BranchBuilds,
  HistoryEntry,
  Credentials,
  DeployKey,
  Domains,
  DocPage,
  DocsContents,
  GitHubAppState,
  Instance,
  Job,
  Metrics,
  MetricsHistory,
  MetricRange,
  Permission,
  RangeCode,
  RangeHistory,
  KeepDataOffer,
  Plan,
  PlanStatus,
  Project,
  ProjectAccess,
  ProjectDetail,
  ProjectMeta,
  RepositoryAppInfo,
  RepositoryOwner,
  Quota,
  RoleInfo,
  Server,
  Session,
  InstanceResources,
  Setting,
  Team,
  Token,
  Upgrade,
  CaughtMail,
  CaughtMailDetail,
  CaughtMailMeta,
  HelpInfo,
  User,
  Version,
  VisualEffectItem,
  ColoursItem,
  FrameworkInfo,
  OfferedApp,
} from "./types";

export const keys = {
  session: ["session"] as const,
  alerts: ["alerts"] as const,
  instances: ["instances"] as const,
  projects: ["projects"] as const,
  project: (id: string) => ["project", id] as const,
  projectAccess: (id: string) => ["project", id, "access"] as const,
  builds: (id: string, perBranch?: number) => ["project", id, "builds", perBranch ?? null] as const,
  build: (id: string, buildId: string) => ["project", id, "build", buildId] as const,
  branchOptions: (id: string, branch: string) => ["project", id, "branch-options", branch] as const,
  branchHistory: (id: string, branch: string, limit?: number, offset?: number) =>
    ["project", id, "history", branch, limit ?? null, offset ?? null] as const,
  teams: ["teams"] as const,
  plan: ["plan"] as const,
  instance: (name: string) => ["instance", name] as const,
  domains: (name: string) => ["domains", name] as const,
  mail: (name: string) => ["caught-mail", name] as const,
  resources: (name: string) => ["resources", name] as const,
  jobs: (instance?: string) => ["jobs", instance ?? null] as const,
  job: (id: string) => ["job", id] as const,
  metrics: ["metrics"] as const,
  history: ["metrics-history"] as const,
  settings: ["settings"] as const,
  account: ["account"] as const,
  mailTemplates: ["mail-templates"] as const,
  plugins: ["plugins"] as const,
  pluginNotices: ["plugins", "notices"] as const,
  health: ["health"] as const,
  marketplace: ["marketplace"] as const,
  catalog: (query: string) => ["marketplace", "catalog", query] as const,
  purchases: ["marketplace", "checkout-sessions"] as const,
  licence: ["licence"] as const,
  licenceText: ["licence", "text"] as const,
};

/** The licence agreement this release bundles; the same for the whole visit. */
export const useLicenceText = () =>
  useQuery({
    queryKey: keys.licenceText,
    queryFn: () => api.get<LicenceText>("/licence/text"),
    staleTime: Infinity,
    retry: false,
  });
export const useLicence = () => useQuery({ queryKey: keys.licence, queryFn: () => api.get<LicenceStatus>("/licence") });

export const useSession = () =>
  useQuery({
    queryKey: keys.session,
    queryFn: async () => {
      try {
        return await api.get<Session>("/session");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: Infinity,
    retry: false,
  });

/** The API answers at most this many instances per call (GET /instances, limit 1 to 500). */
export const INSTANCES_PER_PAGE = 500;

/** Every instance the caller may see. One call while there are at most 500; past that the first answer says how
 *  many there are (meta.total) and the other pages are asked for together, so a server with 1,000 instances shows
 *  all of them, not only the first 500. An instance that moved from one page to the next between two calls is
 *  kept once. */
export async function allInstances(): Promise<Instance[]> {
  const first = await api.page<Instance[]>(`/instances?limit=${INSTANCES_PER_PAGE}`);
  const total = Number(first.meta?.total ?? first.data.length);
  if (!(total > first.data.length) || first.data.length === 0) return first.data;
  const offsets: number[] = [];
  for (let offset = first.data.length; offset < total; offset += INSTANCES_PER_PAGE) offsets.push(offset);
  const rest = await Promise.all(
    offsets.map((offset) => api.get<Instance[]>(`/instances?limit=${INSTANCES_PER_PAGE}&offset=${offset}`)),
  );
  const seen = new Set<string>();
  return [first.data, ...rest].flat().filter((instance) => !seen.has(instance.name) && seen.add(instance.name));
}

export const useInstances = () => useQuery({ queryKey: keys.instances, queryFn: allInstances });

/** Whether an instance is in the trash: stopped at the end of its lifetime and waiting for deletion (it comes back by
 *  extending it). The main pages leave these out; the Recently deleted page lists them. */
export const isTrashed = (instance: Pick<Instance, "expired_at">) => !!instance.expired_at;

const withoutTrash = (list: Instance[]) => list.filter((instance) => !isTrashed(instance));

/** The instances the main pages show (Overview, Projects, a project's branches): every one not in the trash. */
export const useLiveInstances = () =>
  useQuery({ queryKey: keys.instances, queryFn: allInstances, select: withoutTrash });

/** The instances deleted lately (kept for the DELETED_HISTORY_DAYS setting) */
export const useDeletedInstances = (enabled = true) =>
  useQuery({
    queryKey: ["deleted-instances"] as const,
    queryFn: () => api.get<DeletedInstance[]>("/deleted-instances"),
    enabled,
  });

/** Every project, and the instances outside every project (plain Odoo). */
export const useProjects = () =>
  useQuery({
    queryKey: keys.projects,
    queryFn: async () => {
      const answer = await api.page<Project[]>("/projects");
      return {
        projects: answer.data,
        standalone: (answer.meta?.standalone as string[] | undefined) ?? [],
        /** the loose instances the one-time Sandbox choice would gather (only for those who may decide) */
        sandboxOffer: (answer.meta?.sandbox_offer as string[] | undefined) ?? [],
      };
    },
  });

/** A project with its branches (read from GitHub at most every 30 seconds by the server). */
export const useProject = (id: string) =>
  useQuery({
    queryKey: keys.project(id),
    queryFn: async () => {
      const answer = await api.page<ProjectDetail>(`/projects/${encodeURIComponent(id)}`);
      return { project: answer.data, meta: answer.meta as unknown as ProjectMeta };
    },
  });

/** The last builds of each branch of a project (newest first; per_branch 10 by default, at most 200). */
export const useBuilds = (id: string, perBranch?: number, enabled = true) =>
  useQuery({
    queryKey: keys.builds(id, perBranch),
    queryFn: async () => {
      const answer = await api.page<BranchBuilds[]>(
        `/projects/${encodeURIComponent(id)}/builds${perBranch ? `?per_branch=${perBranch}` : ""}`,
      );
      return { branches: answer.data, keptPerBranch: Number(answer.meta?.kept_per_branch ?? 0) || null };
    },
    enabled: enabled && Boolean(id),
  });

/** One entry of a branch's history (a build, a stage change, a restore). */
export const useBuild = (id: string, buildId: string | null) =>
  useQuery({
    queryKey: keys.build(id, buildId ?? ""),
    queryFn: () =>
      api.get<HistoryEntry>(`/projects/${encodeURIComponent(id)}/builds/${encodeURIComponent(buildId ?? "")}`),
    enabled: Boolean(id && buildId),
  });

/** A page of a branch's timeline, newest first (limit 1 to 200 entries from offset): for useQuery and useQueries. */
export const branchHistoryQuery = (id: string, branch: string, limit = 50, offset = 0) => ({
  queryKey: keys.branchHistory(id, branch, limit, offset),
  queryFn: async () => {
    // a branch name may contain "/": each part is encoded on its own
    const answer = await api.page<HistoryEntry[]>(
      `/projects/${encodeURIComponent(id)}/branches/${pathParts(branch)}/history?limit=${limit}&offset=${offset}&commits=1`,
    );
    return { entries: answer.data, total: Number(answer.meta?.total ?? answer.data.length) };
  },
});

/** A branch's timeline, newest first, a page at a time (limit 50 by default, at most 200). */
export const useBranchHistory = (id: string, branch: string, limit = 50, offset = 0, enabled = true) =>
  useQuery({
    ...branchHistoryQuery(id, branch, limit, offset),
    placeholderData: keepPreviousData,
    enabled: enabled && Boolean(id && branch),
  });

/** A branch's path in the API: a branch name may contain "/", each part is encoded on its own. */

/** A branch's build options: what applies, where each comes from, what the branch sets itself. */
export const useBranchOptions = (id: string, branch: string, enabled = true) =>
  useQuery({
    queryKey: keys.branchOptions(id, branch),
    queryFn: () =>
      api.get<BranchBuildOptions>(`/projects/${encodeURIComponent(id)}/branches/${pathParts(branch)}/options`),
    enabled: enabled && Boolean(id && branch),
  });

/** Change a branch's own build options (null: follow the project again); the project and the options are read again. */
export const useChangeBranchOptions = (id: string, branch: string) =>
  useCall(
    (change: BuildOptionsChange) =>
      api.put<BranchBuildOptions>(`/projects/${encodeURIComponent(id)}/branches/${pathParts(branch)}/options`, change),
    [keys.branchOptions(id, branch), keys.project(id)],
  );

export const useRepositoryOwners = (enabled: boolean) =>
  useQuery({
    queryKey: ["repository-owners"],
    queryFn: async () => {
      const answer = await api.page<RepositoryOwner[]>("/projects/repository-owners");
      return { owners: answer.data, connected: Boolean(answer.meta?.connected) };
    },
    enabled,
    retry: false,
  });

export const useInstance = (name: string, enabled = true) =>
  useQuery({
    queryKey: keys.instance(name),
    queryFn: () => api.get<Instance>(`/instances/${pathPart(name)}`),
    enabled: enabled && Boolean(name),
  });

/** What the caller may do in an instance (its project's access and its branch's lock): GET /instances/<name>'s
 *  meta.permissions, read again when the lock changes. */
export const useInstancePermissions = (name: string, lock: string) =>
  useQuery({
    queryKey: [...keys.instance(name), "permissions", lock] as const,
    queryFn: async () =>
      ((await api.page<Instance>(`/instances/${pathPart(name)}`)).meta?.permissions ?? null) as Permission[] | null,
    enabled: !!name,
    staleTime: 30_000,
  });

export const useUpgrade = (name: string) =>
  useQuery({
    queryKey: [...keys.instance(name), "upgrade"] as const,
    queryFn: () => api.get<Upgrade>(`/instances/${pathPart(name)}/upgrade`),
    refetchInterval: (query) =>
      ["testing", "promoting"].includes(query.state.data?.state ?? "") || query.state.data?.rollback_open
        ? 5_000
        : 30_000,
  });

export const useInstanceResources = (name: string) =>
  useQuery({
    queryKey: keys.resources(name),
    queryFn: () => api.get<InstanceResources>(`/instances/${pathPart(name)}/resources`),
  });

export const useJobs = (instance?: string, enabled = true) =>
  useQuery({
    queryKey: keys.jobs(instance),
    queryFn: () => api.get<Job[]>(`/jobs?limit=40${instance ? `&instance=${encodeURIComponent(instance)}` : ""}`),
    enabled,
  });

export const useJob = (id: string | null) =>
  useQuery({ queryKey: keys.job(id ?? ""), queryFn: () => api.get<Job>(`/jobs/${pathPart(id ?? "")}`), enabled: !!id });

export const useMetrics = () => useQuery({ queryKey: keys.metrics, queryFn: () => api.get<Metrics>("/metrics") });
/** How many instances the server runs comfortably (kept current by the "metrics" live event); null until measured. */
export const useCapacity = () => useMetrics().data?.capacity ?? null;
/** Whether this person sees resource figures (administrators, while SHOW_RESOURCE_FIGURES is on). */
export const useFigures = () => useMetrics().data?.figures === true;
export const useHistory = () => {
  const figures = useFigures();
  return useQuery({
    queryKey: keys.history,
    queryFn: () => api.get<MetricsHistory>("/metrics/history?minutes=60"),
    staleTime: Infinity,
    enabled: figures,
  });
};

/** The instance chart's longer ranges, and whether the figures kept on disk cover each. */
export const useMetricRanges = () => {
  const figures = useFigures();
  return useQuery({
    queryKey: ["metrics-ranges"],
    queryFn: () => api.get<MetricRange[]>("/metrics/ranges"),
    enabled: figures,
  });
};
/** One instance's figures over a longer range, read again once a newer point can exist (every point's step). */
export const useRangeHistory = (name: string, range: RangeCode | null) => {
  const figures = useFigures();
  return useQuery({
    queryKey: ["metrics-range", name, range],
    queryFn: () => api.get<RangeHistory>(`/instances/${encodeURIComponent(name)}/metrics/history?range=${range}`),
    enabled: figures && range !== null,
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.step_seconds ?? 300) * 1000,
  });
};

export const useServer = () => useQuery({ queryKey: ["server"], queryFn: () => api.get<Server>("/server") });
export const useSettings = () => useQuery({ queryKey: keys.settings, queryFn: () => api.get<Setting[]>("/settings") });
export const useVersions = () =>
  useQuery({ queryKey: ["versions"], queryFn: () => api.get<Version[]>("/versions"), staleTime: 600_000 });
/** What instances can run on this panel; with only Odoo offered, no page shows a choice. */
export const useFrameworks = (enabled = true) =>
  useQuery({
    queryKey: ["frameworks"],
    queryFn: () => api.get<FrameworkInfo[]>("/frameworks"),
    enabled,
    staleTime: 30_000, // it says whether the server has the memory and disk for one now
    retry: false,
  });
/** The apps a new instance of another framework can be made of, with their newest releases. */
export const useOfferedApps = (framework: string, version: string) =>
  useQuery({
    queryKey: ["framework-apps", framework, version],
    queryFn: () =>
      api.get<OfferedApp[]>(`/frameworks/${encodeURIComponent(framework)}/apps?version=${encodeURIComponent(version)}`),
    enabled: !!version,
    staleTime: 600_000,
  });
/** The app a repository holds, for a new project of `framework` or for `project`; null: nothing to ask yet. */
export const useRepositoryApp = (asked: { repository: string; framework?: string; project?: string } | null) =>
  useQuery({
    queryKey: ["repository-app", asked],
    queryFn: () =>
      api.get<RepositoryAppInfo>(`/projects/repository-app?${new URLSearchParams(asked as Record<string, string>)}`),
    enabled: !!asked,
    retry: false,
    staleTime: 30_000,
  });
export const useCapacityQueue = () =>
  useQuery({
    queryKey: ["capacity-queue"],
    queryFn: () => api.get<WaitingRequest[]>("/capacity-queue"),
    refetchInterval: 5000,
  });
/** The updates waiting for room on the server (GET /deploy-queue), for the Maintenance page. */
export const useDeployQueue = (enabled = true) =>
  useQuery({
    queryKey: ["deploy-queue"],
    queryFn: () => api.get<QueuedDeploy[]>("/deploy-queue"),
    refetchInterval: 5000,
    enabled,
  });
export const useQuota = () => useQuery({ queryKey: ["quota"], queryFn: () => api.get<Quota>("/instance-quota") });
export const useAccount = () => useQuery({ queryKey: keys.account, queryFn: () => api.get<Account>("/account") });
export const useRoles = () =>
  useQuery({ queryKey: ["roles"], queryFn: () => api.get<{ roles: RoleInfo[] }>("/roles"), staleTime: Infinity });
export const useSetup = () =>
  useQuery({
    queryKey: ["setup"],
    queryFn: () => api.get<{ needed: boolean; contact: string; default_language?: string }>("/setup"),
    retry: false,
  });
/** Who to ask when a password is forgotten (public): asked for only when the sign-in page's contact card opens. */
export const useAdminContact = () =>
  useQuery({
    queryKey: ["contact"],
    queryFn: () => api.get<{ name: string; email: string; phone: string; default_language?: string }>("/contact"),
    retry: false,
  });
export const useDocs = () =>
  useQuery({ queryKey: ["docs"], queryFn: () => api.get<DocsContents>("/docs"), staleTime: Infinity });
export const useDocPage = (path: string) =>
  useQuery({
    queryKey: ["docs", path],
    queryFn: () => api.get<DocPage>(`/docs/${pathParts(path)}`),
    staleTime: Infinity,
    enabled: !!path,
  });
export const useMailTemplates = () =>
  useQuery({
    queryKey: keys.mailTemplates,
    queryFn: async () => {
      const answer = await api.page<MailTemplate[]>("/mail-templates");
      return { templates: answer.data, mailReady: Boolean(answer.meta?.mail_ready) };
    },
  });
/** The panel's Sudoo.sh plan (GET /plan); the live event "marketplace" (a heartbeat) refreshes it. */
export const useSudooPlan = () =>
  useQuery({ queryKey: keys.plan, queryFn: () => api.get<PlanStatus>("/plan"), staleTime: 60_000 });
export const useTeams = (enabled = true) =>
  useQuery({ queryKey: keys.teams, queryFn: () => api.get<Team[]>("/teams"), enabled });
export const useProjectAccess = (id: string, enabled = true) =>
  useQuery({
    queryKey: keys.projectAccess(id),
    queryFn: () => api.get<ProjectAccess>(`/projects/${encodeURIComponent(id)}/access`),
    enabled,
  });
export const useUsers = () => useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/users") });
export const useTokens = () => useQuery({ queryKey: ["tokens"], queryFn: () => api.get<Token[]>("/tokens") });
export const useBackups = () => useQuery({ queryKey: ["backups"], queryFn: () => api.get<Backup[]>("/backups") });
export const useDeployKeys = () =>
  useQuery({ queryKey: ["deploy-keys"], queryFn: () => api.get<DeployKey[]>("/deploy-keys") });
/** Read again now and then: the page shows the first message and each push as they arrive. */
export const usePushMessages = () =>
  useQuery({
    queryKey: ["push-messages"],
    queryFn: async () => {
      const answer = await api.page<PushRepository[]>("/push-messages");
      return { repositories: answer.data, addressMayChange: !!answer.meta?.address_may_change };
    },
    refetchInterval: 10_000,
  });
export const useGitHubApp = () =>
  useQuery({
    queryKey: ["github-app"],
    queryFn: async () => {
      const answer = await api.page<GitHubAppState>("/github/app");
      return { ...answer.data, can_manage: Boolean(answer.meta?.can_manage) };
    },
  });
/** One page of the audit log for the filters, sorting and paging in `params` (GET /audit), with meta.total. */
export const useAudit = (params: string) =>
  useQuery({
    queryKey: ["audit", params],
    queryFn: async () => {
      const answer = await api.page<AuditEntry[]>(`/audit?${params}`);
      return { entries: answer.data, total: Number(answer.meta?.total ?? answer.data.length) };
    },
    placeholderData: keepPreviousData,
  });
/** The Overview's last audit events (GET /overview/activity): none while OVERVIEW_RECENT_ACTIVITY is off. */
export const useOverviewActivity = (allowed: boolean) =>
  useQuery({
    queryKey: ["overview-activity"],
    queryFn: () => api.get<{ enabled: boolean; entries: AuditEntry[] }>("/overview/activity"),
    enabled: allowed,
  });
export const useAuditFacets = () =>
  useQuery({ queryKey: ["audit-facets"], queryFn: () => api.get<AuditFacets>("/audit/facets"), staleTime: 60_000 });
/** The Tools tab: the profiler's state, refreshed every second while a recording is made. */
export const useProfiler = (name: string) =>
  useQuery({
    queryKey: ["profiler", name],
    queryFn: () => api.get<ProfilerState>(`/instances/${pathPart(name)}/profiler`),
    refetchInterval: (query) => (query.state.data?.current ? 1000 : false),
  });
export const useProfile = (name: string, id: string | null) =>
  useQuery({
    queryKey: ["profile", name, id],
    queryFn: () => api.get<ProfileDetail>(`/instances/${pathPart(name)}/profiles/${pathPart(id ?? "")}`),
    enabled: !!id,
    staleTime: Infinity,
  });
export const useDomains = (name: string) =>
  useQuery({ queryKey: keys.domains(name), queryFn: () => api.get<Domains>(`/instances/${pathPart(name)}/domains`) });

export const useCredentials = (name: string, enabled: boolean) =>
  useQuery({
    queryKey: ["credentials", name],
    // a legacy answer may still carry the passwords (flag off): they are dropped here, so they never sit in the cache
    queryFn: () =>
      api
        .get<Credentials>(`/instances/${pathPart(name)}/credentials`)
        .then(({ login, ports, admin_password_state }) => ({
          login,
          ports,
          admin_password_state,
        })),
    enabled,
    staleTime: 60_000,
    gcTime: 0,
  });
/** Pending and expired invitations, and what the Invite form may offer (e-mail ready, password allowed). */
export const useInvitations = () =>
  useQuery({
    queryKey: ["invitations"],
    queryFn: async () => {
      const page = await api.page<Invitation[]>("/invitations");
      return { invitations: page.data, policy: page.meta as unknown as InvitationPolicy };
    },
  });
/** Access requests (confirmed by e-mail, waiting for or past a decision) and whether the feature is on. */
export const useAccessRequests = () =>
  useQuery({
    queryKey: ["access-requests"],
    queryFn: async () => {
      const page = await api.page<AccountRequest[]>("/access-requests");
      return { requests: page.data, policy: page.meta as unknown as AccountRequestPolicy };
    },
  });
/** What the caller may open in the instance's Shell tab, and why not (web shell). */
export const useShellOptions = (name: string) =>
  useQuery({
    queryKey: ["shell", name],
    queryFn: () => api.get<ShellOptions>(`/instances/${pathPart(name)}/shell`),
  });
/** Open and past shells of an instance (super admins). */
export const useShells = (instance: string, enabled: boolean) =>
  useQuery({
    queryKey: ["shells", instance],
    queryFn: () => api.get<ShellSession[]>(`/shells?instance=${encodeURIComponent(instance)}`),
    enabled,
    refetchInterval: 15_000,
  });
export const useOdooLog = (name: string, lines: number) =>
  useQuery({
    queryKey: ["odoo-log", name, lines],
    queryFn: () => api.get<{ text: string }>(`/instances/${pathPart(name)}/logs?lines=${lines}`),
  });
export const usePlan = (
  repo: string,
  branch: string,
  name: string,
  version = "",
  edition = "",
  framework = "",
  apps = "",
) =>
  useQuery({
    queryKey: ["plan", repo, branch, name, version, edition, framework, apps],
    queryFn: () =>
      api.get<Plan>(
        `/instance-plan?repo=${encodeURIComponent(repo)}&branch=${encodeURIComponent(branch)}&name=${encodeURIComponent(name)}` +
          `&version=${encodeURIComponent(version)}&edition=${encodeURIComponent(edition)}` +
          (framework ? `&framework=${encodeURIComponent(framework)}` : "") +
          (apps ? `&apps=${encodeURIComponent(apps)}` : ""),
      ),
    staleTime: Infinity, // a plain instance's suggested name has a random part: keep the one shown
    placeholderData: keepPreviousData,
  });

/** Whether a new instance from backup `file` may keep its data as it is; `request`: what it would be created with. */
export const useKeepDataOffer = (file: string | null, request: Record<string, string>) =>
  useQuery({
    queryKey: ["keep-data", file, request],
    queryFn: () =>
      api.get<KeepDataOffer>(`/instance-plan/keep-data?${new URLSearchParams({ file: file ?? "", ...request })}`),
    enabled: !!file,
    retry: false,
  });

/** What the GitHub App may do on the project's repository, read each time the New branch dialog opens (the server
 *  keeps the answer for a few minutes at most): never kept here. */
export const useBranchCreateAccess = (projectId: string) =>
  useQuery({
    queryKey: ["branch-create-access", projectId],
    queryFn: () => api.get<BranchCreateAccess>(`/projects/${pathPart(projectId)}/branches/create-access`),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });

export const usePlugins = () =>
  useQuery({
    queryKey: keys.plugins,
    queryFn: () => api.get<InstalledPlugin[]>("/plugins"),
    // the panel is about to restart for a plugin: ask until it is back and has loaded it
    refetchInterval: (query) => (query.state.data?.some((plugin) => plugin.restart_pending) ? 3_000 : false),
  });
/** The plugin jobs under way, whoever started them (missing from older panels: none). */
export const usePluginWorkList = () =>
  useQuery({
    queryKey: [...keys.plugins, "work"],
    queryFn: () => api.get<WorkItem[]>("/plugins/work"),
    retry: false,
  });
/** The visual effects, installed and offered, and whether the panel allows them and reached the marketplace. */
export const useVisualEffects = (enabled = true) =>
  useQuery({
    enabled,
    queryKey: ["visual-effects", "list"],
    queryFn: async () => {
      const answer = await api.page<VisualEffectItem[]>("/visual-effects");
      return {
        items: answer.data,
        meta: { allowed: answer.meta?.allowed !== false, marketplace: answer.meta?.marketplace !== false },
      };
    },
  });
/** The colour plugins, installed and offered, and whether the panel allows them and reached the marketplace. */
export const useColourPlugins = () =>
  useQuery({
    queryKey: ["colours", "list"],
    queryFn: async () => {
      const answer = await api.page<ColoursItem[]>("/colours");
      return {
        items: answer.data,
        meta: { allowed: answer.meta?.allowed !== false, marketplace: answer.meta?.marketplace !== false },
      };
    },
  });
/** The latest alerts, newest first (the bell); new ones arrive as the "alert" live event. */
export const useAlerts = (enabled: boolean) =>
  useQuery({
    queryKey: keys.alerts,
    queryFn: () => api.get<Alert[]>("/alerts?limit=30"),
    enabled,
    staleTime: Infinity,
  });
export const usePluginNotices = (enabled: boolean) =>
  useQuery({
    queryKey: keys.pluginNotices,
    queryFn: () => api.get<PluginNotice[]>("/plugins/notices"),
    enabled,
    staleTime: 300_000,
  });
/** What is wrong with the panel right now (GET /health), for the administrators' banner; asked again each minute. */
export const usePanelHealth = (enabled: boolean) =>
  useQuery({
    queryKey: keys.health,
    queryFn: () => api.get<PanelHealth>("/health"),
    enabled,
    staleTime: 60_000,
    refetchInterval: enabled ? 60_000 : false,
  });
export const useMarketplace = () =>
  useQuery({ queryKey: keys.marketplace, queryFn: () => api.get<MarketplaceStatus>("/marketplace") });
export const useCatalog = (query: string, enabled: boolean) =>
  useQuery({
    queryKey: keys.catalog(query),
    queryFn: () => api.get<CatalogPlugin[]>(`/marketplace/catalog?${query}`),
    enabled,
    retry: false,
    placeholderData: keepPreviousData,
  });
export const useCategories = (enabled: boolean) =>
  useQuery({
    queryKey: ["marketplace", "categories"],
    queryFn: () => api.get<{ type: string; count: number }[]>("/marketplace/categories"),
    enabled,
    retry: false,
    staleTime: 600_000,
  });
export const useCatalogPlugin = (id: string | null) =>
  useQuery({
    queryKey: ["marketplace", "plugin", id],
    queryFn: () => api.get<CatalogPluginDetail>(`/marketplace/catalog/${pathPart(id ?? "")}`),
    enabled: !!id,
    retry: false,
  });
export const useBilling = (enabled: boolean) =>
  useQuery({
    queryKey: ["marketplace", "billing"],
    queryFn: () => api.get<Billing>("/marketplace/billing"),
    enabled,
    retry: false,
  });
export const useReceipts = (enabled: boolean) =>
  useQuery({
    queryKey: ["marketplace", "receipts"],
    queryFn: () => api.get<Receipt[]>("/marketplace/receipts"),
    enabled,
    retry: false,
  });
export const usePurchases = (enabled: boolean) =>
  useQuery({
    queryKey: keys.purchases,
    queryFn: () => api.get<CheckoutSession[]>("/marketplace/checkout-sessions"),
    enabled,
    retry: false,
  });
export const useRecommendations = (enabled: boolean) =>
  useQuery({
    queryKey: ["marketplace", "recommendations"],
    queryFn: () => api.get<Recommendation[]>("/marketplace/recommendations?limit=8"),
    enabled,
    retry: false,
    staleTime: 600_000,
  });

export const useHelpInfo = (enabled = true) =>
  useQuery({ queryKey: ["help"], queryFn: () => api.get<HelpInfo>("/help"), enabled, staleTime: 300_000 });

/** An instance's caught e-mails, newest first; asked again every 10 seconds while the tab is open. */
export const useCaughtMail = (name: string, query: string, limit: number) =>
  useQuery({
    queryKey: [...keys.mail(name), query, limit],
    queryFn: async () => {
      const answer = await api.page<CaughtMail[]>(
        `/instances/${pathPart(name)}/mail?limit=${limit}&q=${encodeURIComponent(query)}`,
      );
      return { items: answer.data, meta: answer.meta as unknown as CaughtMailMeta };
    },
    placeholderData: keepPreviousData,
    refetchInterval: 10_000,
  });

export const useCaughtMailDetail = (name: string, id: string | null) =>
  useQuery({
    queryKey: [...keys.mail(name), "detail", id],
    queryFn: () => api.get<CaughtMailDetail>(`/instances/${pathPart(name)}/mail/${pathPart(id ?? "")}`),
    enabled: !!id,
    staleTime: Infinity,
  });

/** A mutation that refreshes the given queries afterwards. */
export function useCall<TArgs, TResult>(
  fn: (args: TArgs) => Promise<TResult>,
  refresh: readonly (readonly unknown[])[] = [],
) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => Promise.all(refresh.map((queryKey) => client.invalidateQueries({ queryKey }))),
  });
}
