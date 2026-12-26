// The demo's projects (src/sudoo/projects): one per client repository, made from the seeded instances as the real
// panel adopts existing ones, plus one linked repository without instances. Branches come from the demo's
// repositories; their stages from what was recorded, else from their instances.

import { seedOpenOdoo } from "./open-odoo";
import { seedBackupSchedule } from "./backup-schedule";
import { seedDeployWindows } from "./deploy-windows";
import { seedChecks } from "./checks";
import type { Build, Instance, Project, ProjectBranch, ProjectCode, ProjectOptions, Stage } from "@/api/types";
import {
  described,
  describeSwitch,
  levelIn,
  permissionsIn,
  PROJECT_PERMISSIONS,
  seededAccess,
  setLocks,
  type DemoAccess,
} from "./access";
import {
  commitsOf,
  instances,
  ME,
  odooOf,
  OWNER,
  PROJECT_NAMES,
  projectReference,
  REPOS,
  setting,
  users,
  type DemoRepo,
} from "./state";
import { branchBuilds, resetBuilds } from "./builds";
import { projectHealth } from "./health";
import { seedBuildOptions } from "./build-options";
import { iso, OPENED, DAY } from "./util";
import { CAPABILITIES, FRAPPE, SAMPLE_CODE } from "./erpnext";
import { projectSummary } from "./odoo-updates";

/** The sample projects' logos and banners (web/src/demo/art/, drawn for the demo: fictional companies). */
const ART = import.meta.glob<string>("../art/*.svg", { eager: true, query: "?url", import: "default" });
const ART_TEXT = import.meta.glob<string>("../art/*.svg", { eager: true, query: "?raw", import: "default" });
const art = (id: string, kind: "icon" | "banner") => ART[`../art/${id}-${kind}.svg`] ?? null;
/** As the panel reports a stored picture: an SVG has no pixel size (0), and its size in bytes. */
const artDetails = (id: string, kind: "icon" | "banner") => {
  const text = ART_TEXT[`../art/${id}-${kind}.svg`];
  return text
    ? { width: 0, height: 0, bytes: new TextEncoder().encode(text).length, media_type: "image/svg+xml" }
    : null;
};

export interface DemoProject {
  id: string;
  name: string;
  repository: string; // "owner/name"; "" for a plain project
  /** a plain project: no repository of its own (the upgrade gives each loose instance one) */
  plain?: boolean;
  repo: DemoRepo | null; // null: a repository made from the panel (empty until a branch is pushed)
  version: string;
  edition: "community" | "enterprise";
  origin: Project["origin"];
  created_at: number;
  created_by: string;
  own: Partial<ProjectOptions>;
  stages: Record<string, Stage>;
  autoCreated: Record<string, string>;
  /** branches' own Odoo versions (projects.branch_version): missing, the project's */
  versions?: Record<string, string>;
  access: DemoAccess;
  /** the project's tags, set by administrators (projects/listing.py) */
  tags?: string[];
  /** the servers its instances may go on (sales/placement.py) */
  pinned_servers?: string[];
  /** the projects whose repository its code may use as a submodule (projects/submodule_projects.py) */
  submodule_projects?: string[];
  /** what its instances run, when that is not Odoo (erpnext.ts) */
  framework?: string;
  /** its repository is one app of that framework: the app, and what new instances get beside it (app-branches.ts) */
  code?: ProjectCode;
}

export const projects = new Map<string, DemoProject>();

/** The visitor's own pins (projects/listing.py keeps them on the account): Zahra Clinic is pinned in the demo. */
export const pins = new Set<string>();

const SEEDED_TAGS: Record<string, string[]> = {
  "acme-retail": ["Retail", "POS"],
  "nile-logistics": ["Logistics"],
  "zahra-clinic": ["Clinic", "Gaza"],
  "cedar-hotels": ["Hotels", "Workspace"],
  "orchard-foods": ["Food", "ERPNext"],
};

/** The people with access shown on a card (PROJECT_CARD_PEOPLE): not administrators, not clients. */
function peopleOf(project: DemoProject): Project["people"] {
  const limit = Number(setting("project_card_people") ?? 4);
  if (limit <= 0) return null;
  const granted = new Set(project.access.grants.filter((g) => g.type === "user").map((g) => g.id));
  const found = users
    .filter((u) => !["super_admin", "admin", "client"].includes(u.role))
    .filter((u) => project.access.mode !== "restricted" || granted.has(u.name))
    .map((u) => ({ name: u.name, display_name: u.display_name }))
    .sort((a, b) => a.display_name.localeCompare(b.display_name));
  return { shown: found.slice(0, limit), total: found.length };
}
const RANK: Record<Stage, number> = { development: 0, staging: 1, production: 2 };

/** A project without a repository of its own, whose instances run Odoo or, with `framework`, that. */
export const plainProject = (id: string, name: string, framework?: string): DemoProject => ({
  id,
  name,
  repository: "",
  plain: true,
  repo: null,
  version: "",
  edition: "community",
  origin: "created",
  created_at: Date.now(),
  created_by: ME,
  own: {},
  stages: {},
  autoCreated: {},
  access: seededAccess(id),
  ...(framework ? { framework } : {}),
});

export function seedProjects() {
  projects.clear();
  pins.clear();
  pins.add("zahra-clinic");
  for (const id of Object.keys(PROJECT_NAMES)) {
    const repo = REPOS.find((r) => r.name === id);
    if (!repo) continue; // a plain project (made below, and again on every seed)
    const members = [...instances.values()].filter((i) => i.project?.id === id);
    const lead = [...members].sort((a, b) => RANK[b.stage] - RANK[a.stage])[0];
    const stages: Record<string, Stage> = {};
    for (const instance of members) {
      const branch = instance.git.branch ?? "";
      if (!stages[branch] || RANK[instance.stage] > RANK[stages[branch]!]) stages[branch] = instance.stage;
    }
    projects.set(id, {
      id,
      name: PROJECT_NAMES[id]!,
      repository: `${OWNER}/${id}`,
      repo,
      version: lead?.odoo?.version ?? "19.0",
      edition: lead?.odoo?.edition ?? "community",
      origin: members.length ? "adopted" : "linked",
      created_at: OPENED - (members.length ? 74 : 4) * DAY,
      created_by: members.length ? "system" : "omar",
      own:
        id === "nile-logistics"
          ? { max_auto_development: 5, branch_deleted: "keep" }
          : id === "acme-retail"
            ? { test_suite: "selection", staging_tests: true, pr_previews: true }
            : {},
      stages,
      autoCreated: id === "acme-retail" ? { "pos-refunds": "acme-retail-pos-refunds" } : {},
      access: seededAccess(id),
      tags: [...(SEEDED_TAGS[id] ?? [])],
    });
    projects.get(id)!.access.stages = stages;
    setLocks(id, projects.get(id)!.access, () => undefined);
  }
  // the client that runs ERPNext: its repository is the client's own app, the other apps are at releases (erpnext.ts)
  const orchard = "orchard-foods";
  const stagesThere: DemoProject["stages"] = { main: "production", staging: "staging" };
  projects.set(orchard, {
    ...plainProject(orchard, PROJECT_NAMES[orchard]!, FRAPPE),
    plain: false,
    repository: `${OWNER}/orchard-packing`,
    repo: REPOS.find((r) => r.name === "orchard-packing")!,
    code: structuredClone(SAMPLE_CODE),
    origin: "linked",
    stages: stagesThere,
    access: { ...seededAccess(orchard), stages: stagesThere },
    created_at: OPENED - 46 * DAY,
    created_by: "omar",
    tags: [...SEEDED_TAGS[orchard]!],
  });
  // no instance is outside a project: the upgrade gave each loose instance a plain project of its own
  for (const instance of [...instances.values()].filter((i) => !i.project)) {
    const id = instance.name;
    PROJECT_NAMES[id] = instance.name;
    projects.set(id, {
      ...plainProject(id, instance.name),
      version: odooOf(instance).version,
      edition: odooOf(instance).edition,
      origin: "adopted",
      created_at: OPENED - 74 * DAY,
      created_by: "system",
    });
    instance.project = projectReference(id);
  }
  seedBuildOptions();
  seedOpenOdoo();
  seedBackupSchedule();
  seedDeployWindows();
  seedChecks();
  resetBuilds();
}

const OPTION_SETTINGS: Record<keyof ProjectOptions, string> = {
  auto_development: "project_auto_development",
  max_auto_development: "project_max_auto_development",
  new_branch_version: "project_new_branch_version",
  development_demo_data: "project_development_demo_data",
  staging_on_push: "project_staging_on_push",
  branch_deleted: "project_branch_deleted",
  upgrade_test_on_push: "project_upgrade_test_on_push",
  mask_personal_data: "staging_mask_personal_data",
  development_lifetime_days: "delete_after_days",
  staging_lifetime_days: "staging_delete_after_days",
  development_on_new_commit: "project_development_on_new_commit",
  module_install: "project_module_install",
  modules: "project_modules",
  test_suite: "project_test_suite",
  test_tags: "project_test_tags",
  submodule_modules: "project_submodule_modules",
  submodule_paths: "project_submodule_paths",
  python_requirements: "install_python_requirements",
  update_mode: "project_update_mode",
  upgrade_mode: "project_upgrade_mode",
  long_upgrade_action: "project_long_upgrade_action",
  when_full: "project_when_full",
  staging_tests: "project_staging_tests",
  commit_statuses: "project_commit_statuses",
  email_pusher: "project_email_pusher",
  pr_previews: "project_pr_previews",
  pr_preview_limit: "project_pr_preview_limit",
  pr_previews_forks: "project_pr_previews_forks",
  odoo_auto_update: "project_odoo_auto_update",
  branch_create_start_instance: "branch_create_start_instance",
  restore_test_every_days: "restore_test_every_days",
};

export function options(project: DemoProject): ProjectOptions {
  return Object.fromEntries(
    (Object.keys(OPTION_SETTINGS) as (keyof ProjectOptions)[]).map((key) => [
      key,
      project.own[key] ?? setting(OPTION_SETTINGS[key]),
    ]),
  ) as unknown as ProjectOptions;
}

export const membersOf = (id: string): Instance[] =>
  [...instances.values()].filter((i) => i.project?.id === id).sort((a, b) => a.name.localeCompare(b.name));

export function branchNames(project: DemoProject): string[] {
  const names = new Set(project.repo?.branches ?? []);
  for (const instance of membersOf(project.id)) if (instance.git.branch) names.add(instance.git.branch);
  for (const branch of Object.keys(project.stages)) names.add(branch);
  return [...names];
}

export function stageOf(project: DemoProject, branch: string): Stage {
  if (project.stages[branch]) return project.stages[branch]!;
  const found = membersOf(project.id)
    .filter((i) => i.git.branch === branch)
    .map((i) => i.stage);
  return found.sort((a, b) => RANK[b] - RANK[a])[0] ?? "development";
}

export function branchList(project: DemoProject, everything = false): ProjectBranch[] {
  const members = membersOf(project.id);
  return branchNames(project)
    .filter(
      (name) =>
        everything ||
        (project.access.model === "project_roles"
          ? permissionsIn(
              { ...project.access, stages: { ...project.access.stages, [name]: stageOf(project, name) } },
              name,
            ).includes("instances.view")
          : levelIn(project.access, name) !== "none"),
    )
    .map((name) => {
      const own = members.filter((i) => i.git.branch === name);
      const head = project.repo ? commitsOf(project.repo, name)[0] : undefined;
      const newest = own[0]?.recent_commits?.[0];
      const behind = project.code && head && newest && head.when > newest.when; // its instance does not have it yet
      const commit = behind ? head : (newest ?? head);
      return {
        name,
        stage: stageOf(project, name),
        default: name === project.repo?.defaultBranch,
        on_github: project.repo ? project.repo.branches.includes(name) : true,
        commit: commit
          ? { sha: commit.sha, full_sha: commit.sha, subject: commit.subject, when: commit.when, author: commit.author }
          : null,
        instances: own.map((i) => i.name),
        auto_created: project.autoCreated[name] ?? null,
        odoo_version: project.versions?.[name] ?? null,
        lock: project.access.locks[name]
          ? { ...project.access.locks[name]!, allow: described(project.access.locks[name]!.allow) }
          : null,
        restricted: Boolean(project.access.branches[name]?.restricted),
        client_access: describeSwitch(project.access, name),
        permissions: permissionsIn(project.access, name).filter((p) => PROJECT_PERMISSIONS.includes(p)),
      };
    })
    .sort(
      (a, b) => RANK[b.stage] - RANK[a.stage] || Number(b.default) - Number(a.default) || a.name.localeCompare(b.name),
    );
}

/** What a project of ERPNext's framework is called: after what its instances run (one without the app is Frappe). */
const frameworkName = (members: Instance[]) =>
  members.length && members.every((i) => i.runtime?.name === "Frappe") ? "Frappe" : "ERPNext";

export function projectResource(project: DemoProject): Project {
  const listed = branchList(project);
  const shown = new Set(listed.map((b) => b.name));
  const members = membersOf(project.id).filter((i) => !i.git.branch || shown.has(i.git.branch));
  const byStatus: Project["instances"]["by_status"] = {};
  for (const instance of members) byStatus[instance.status] = (byStatus[instance.status] ?? 0) + 1;
  return {
    id: project.id,
    name: project.name,
    kind: project.plain ? "plain" : "repository",
    repository: project.plain
      ? null
      : { full_name: project.repository, url: `https://github.com/${project.repository}` },
    ...(project.framework
      ? {
          framework: project.framework,
          framework_name: frameworkName(members),
          capabilities: CAPABILITIES,
          odoo: null,
          ...(project.code ? { code: project.code } : {}),
        }
      : { framework: "odoo", framework_name: "Odoo", odoo: { version: project.version, edition: project.edition } }),
    origin: project.origin,
    created_at: iso(project.created_at),
    created_by: project.created_by,
    branches: {
      total: listed.length,
      production: listed.filter((b) => b.stage === "production").length,
      staging: listed.filter((b) => b.stage === "staging").length,
      development: listed.filter((b) => b.stage === "development").length,
    },
    instances: { total: members.length, by_status: byStatus, names: members.map((i) => i.name) },
    attention: members.filter((i) => i.update_failure || i.drift || i.git.branch_deleted_on_github).map((i) => i.name),
    // the store's Workspace in the demo: Cedar Hotels runs the Retail & POS Product (src/sudoo/projects create_workspace)
    workspace: project.id === "cedar-hotels" ? { customer: "Cedar Hotels Group", product: "retail-pos" } : null,
    last_deploy: lastDeploy(
      listed.flatMap(
        (b) =>
          branchBuilds(
            project.id,
            b.name,
            members.filter((i) => i.git.branch === b.name).map((i) => i.name),
          )[0] ?? [],
      ),
    ),
    health: healthSummary(members, project.framework),
    production_branches: listed.filter((b) => b.stage === "production").map((b) => b.name),
    options: options(project),
    own_options: { ...project.own },
    submodule_projects: (project.submodule_projects ?? []).flatMap((id) => {
      const other = projects.get(id);
      return other ? [{ id, name: other.name, repository: other.plain ? null : other.repository, hidden: false }] : [];
    }),
    ...(project.framework ? {} : { odoo_updates: projectSummary(project) }),
    access: {
      mode: project.access.mode,
      grants: project.access.grants.length,
      restricted_branches: Object.entries(project.access.branches)
        .filter(([b, v]) => v.restricted && shown.has(b))
        .map(([b]) => b)
        .sort(),
      locked_branches: Object.keys(project.access.locks)
        .filter((b) => shown.has(b))
        .sort(),
    },
    client_access: describeSwitch(project.access, null),
    ...shutCard(project),
    images: { icon: art(project.id, "icon"), banner: art(project.id, "banner") },
    image_details: { icon: artDetails(project.id, "icon"), banner: artDetails(project.id, "banner") },
    pinned: setting("project_pins") !== false && pins.has(project.id),
    tags: Number(setting("project_tags_max") ?? 8) > 0 ? [...(project.tags ?? [])] : [],
    people: peopleOf(project),
    links: { self: `/api/v1/projects/${project.id}` },
  };
}

/** The last recorded health score of the project (projects/health.py summary): null when off or without production. */
function healthSummary(members: Instance[], framework?: string): Project["health"] {
  if (setting("health_score") === false) return null;
  const found = projectHealth(
    members.filter((i) => i.stage === "production"),
    setting,
    framework,
  );
  return found.score == null ? null : { score: found.score, colour: found.colour };
}

/** The newest of the branches' newest builds, as GET /projects shows it (web/v1/projects.py _last_deploy). */
function lastDeploy(newest: Build[]): Project["last_deploy"] {
  const when = (b: Build) => b.finished_at ?? b.started_at ?? b.at ?? "";
  const found = [...newest].sort((a, b) => when(b).localeCompare(when(a)))[0];
  if (!found) return null;
  return {
    branch: found.branch,
    status: found.status,
    at: when(found) || null,
    by: found.by,
    commit: found.commit ? { sha: found.commit.sha, subject: found.commit.subject, author: found.commit.author } : null,
  };
}

/** The production instance staging copies: the first production branch's production instance. */
export function productionInstance(project: DemoProject): Instance | null {
  for (const branch of branchList(project).filter((b) => b.stage === "production"))
    for (const name of branch.instances) {
      const instance = instances.get(name);
      if (instance?.stage === "production" && instance.status !== "creating") return instance;
    }
  return null;
}

/** Whether the project is shut to the demo's person (the panel's access.project_shut: the client closed or locked
 *  it and does not let them through): it is not offered where a demo's source is picked. */
export function shutOut(project: DemoProject): boolean {
  const found = describeSwitch(project.access, null);
  return Boolean(found && found.state === "closed" && found.lets_you_through === false);
}

/** A project the client closed is shut to this person (the panel's CLOSED_PROJECTS_SHUT, on in the demo): the list
 *  shows its ribbon, the client's reason and Ask for access (the real panel also empties the card). */
function shutCard(project: DemoProject): { shut?: NonNullable<Project["shut"]> } {
  const found = describeSwitch(project.access, null);
  if (!found || found.state !== "closed" || found.lets_you_through !== false) return {};
  return {
    shut: {
      state: found.locked ? "locked" : "closed",
      by: found.changed_by ?? null,
      at: null,
      reason: found.locked?.reason ?? "",
      ask_for_access: true,
    },
  };
}
