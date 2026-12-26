// The demo's ERPNext (src/sudoo/frameworks/frappe, web/framework_gate.py): the releases offered for new instances, what
// an instance of it answers to, the steps of its jobs, and the sample project of a client that runs it: a production
// instance and a staging one, with an app of the client's own. The releases' names are real ones; the client and its
// app are made up. Its logs are in erpnext-log.ts, its terminal in erpnext-shell.ts.

import type { AppReleases, BuildFailure, FrameworkInfo, Instance, OfferedApp, Stage } from "@/api/types";
import { runsOdoo, versionOf } from "@/lib/runs";
import {
  addBackup,
  ageText,
  audit,
  commitsOf,
  findRepo,
  instances,
  managedName,
  pastJob,
  PROJECT_NAMES,
  projectReference,
  profiles,
  setting,
  type Profile,
} from "./state";
import { DAY, hash, HOUR, iso, MINUTE, OPENED, Problem, SECOND } from "./util";

export const FRAPPE = "frappe";
/** What stands for the database in the names of its backups. */
export const SITE = "site";
export const VERSIONS = ["16", "15"];
export const CAPABILITIES = [
  "import",
  "mail_catcher",
  "repository_app",
  "seamless_relay",
  "staging_neutralise",
  "tests",
];

export type App = NonNullable<Instance["apps"]>[number];
type Choice = Pick<App, "name" | "url" | "ref">;

// ---------------------------------------------------------------- releases

const OWN_APP = "https://github.com/example-integrator/orchard-packing";
const OFFERED = { frappe: "https://github.com/frappe/frappe", erpnext: "https://github.com/frappe/erpnext" };

/** The newest releases of each app, the newest first (what the panel reads from the apps' repositories). */
const RELEASES: Record<string, string[]> = {
  [OFFERED.frappe]: [
    ...["v16.68.0", "v16.67.1", "v16.67.0", "v16.66.0", "v16.65.0", "v16.64.0", "v16.63.2", "v16.63.1"],
    ...["v15.132.1", "v15.132.0", "v15.131.1", "v15.131.0", "v15.130.1", "v15.130.0", "v15.129.0", "v15.128.0"],
  ],
  [OFFERED.erpnext]: [
    ...["v16.64.0", "v16.63.0", "v16.62.0", "v16.61.0", "v16.60.0", "v16.55.0", "v16.54.0", "v16.53.0"],
    ...["v15.129.4", "v15.129.3", "v15.129.2", "v15.129.1", "v15.129.0", "v15.128.0", "v15.127.0", "v15.126.0"],
  ],
};
const RELEASE = /^v?(\d+)\.(\d+)\.(\d+)$/;
const numbers = (ref: string) => (RELEASE.exec(ref) ?? []).slice(1).map(Number);
const newer = (a: string, b: string) => {
  const [left, right] = [numbers(a), numbers(b)];
  const at = left.findIndex((n, i) => n !== right[i]);
  return at >= 0 && left[at]! > right[at]!;
};
const releasesOf = (url: string, major: number | string) =>
  (RELEASES[url] ?? []).filter((ref) => String(numbers(ref)[0]) === String(major));

/** The commit of an app at a release or on a branch; `sha`: how the one of a branch begins, when it is known. */
export function commitOf(url: string, ref: string, sha?: string): string {
  const repo = findRepo(url);
  const begin = sha ?? (repo?.branches.includes(ref) ? commitsOf(repo, ref)[0]!.sha : "");
  const all = [0, 1, 2, 3, 4].map((i) => hash(`${url}@${ref}#${i}${begin}`).toString(16).padStart(8, "0")).join("");
  return begin + all.slice(begin.length);
}
export const at = (app: Choice): App => ({
  name: app.name,
  url: app.url,
  ref: app.ref,
  commit: commitOf(app.url, app.ref),
});
const sentence = (apps: App[]) => apps.map((app) => `${app.name} ${app.ref} (${app.commit.slice(0, 7)})`).join(", ");

export const offered = () => setting("frappe_enabled") === true;

/** GET /frameworks: Odoo, and ERPNext while new instances can be made with it or one exists. */
export function frameworks(odooVersions: string[]): FrameworkInfo[] {
  const odoo: FrameworkInfo = {
    id: "odoo",
    name: "Odoo",
    runs_on: null,
    offered: setting("odoo_enabled") !== false,
    problem: null,
    versions: odooVersions,
    editions: ["community", "enterprise"],
    capabilities: [],
  };
  const other: FrameworkInfo = {
    id: FRAPPE,
    name: "ERPNext",
    runs_on: "Frappe",
    offered: offered(),
    problem: null,
    versions: VERSIONS,
    editions: [],
    capabilities: CAPABILITIES,
  };
  return offered() || [...instances.values()].some((i) => !runsOdoo(i)) ? [odoo, other] : [odoo];
}

/** GET /frameworks/<id>/apps */
export function offeredApps(id: string, version: string): OfferedApp[] {
  if (id !== FRAPPE || !offered())
    throw new Problem(404, "This panel does not offer that framework for new instances.");
  if (!VERSIONS.includes(version)) throw new Problem(400, "Choose a version of ERPNext from the list.");
  return Object.entries(OFFERED).map(([name, url]) => ({
    name,
    url,
    required: name === "frappe",
    releases: releasesOf(url, version),
    problem: null,
  }));
}

/** GET /instances/<name>/releases: its apps at a release, with the newer ones of the same major version. */
export const newerReleases = (instance: Instance): AppReleases[] =>
  (instance.apps ?? [])
    .filter((app) => RELEASE.test(app.ref))
    .map((app) => ({
      name: app.name,
      ref: app.ref,
      releases: releasesOf(app.url, numbers(app.ref)[0]!).filter((ref) => newer(ref, app.ref)),
      problem: null,
    }));

/** The apps of the instance with those in `wanted` at another release, as change-release checks them. */
export function moved(instance: Instance, wanted: unknown): App[] {
  const given = wanted && typeof wanted === "object" && !Array.isArray(wanted) ? Object.entries(wanted) : [];
  if (!given.length) throw new Problem(400, 'Send the releases, by app: {"releases": {"erpnext": "v16.64.0"}}.');
  const apps = instance.apps ?? [];
  for (const [name, ref] of given as [string, string][]) {
    const app = apps.find((one) => one.name === name);
    if (!app) throw new Problem(409, `This instance has no app ${name}.`);
    if (!RELEASE.test(app.ref))
      throw new Problem(409, `${name} follows the branch ${app.ref}, not a release. Get its newest code instead.`);
    if (!RELEASE.test(ref))
      throw new Problem(409, `${name} has no release called ${ref}. Choose one such as v16.68.0.`);
    if (ref === app.ref) throw new Problem(409, `${name} is at ${ref} already.`);
    if (!newer(ref, app.ref))
      throw new Problem(
        409,
        `${name} cannot go back from ${app.ref} to ${ref}. Its data was changed for the newer release. Restore a backup to have the data from before.`,
      );
    if (numbers(ref)[0] !== numbers(app.ref)[0])
      throw new Problem(
        409,
        `${name} cannot go from ${app.ref} to ${ref}: that is another major version. Choose a release of version ${numbers(app.ref)[0]}.`,
      );
  }
  const refs = Object.fromEntries(given) as Record<string, string>;
  return apps.map((app) => (refs[app.name] ? at({ ...app, ref: refs[app.name]! }) : app));
}

/** The note of a job that brought other code: "New code: erpnext v16.63.0 to v16.64.0." */
export const changedNote = (before: App[], after: App[]) =>
  `New code: ${after
    .flatMap((app) => {
      const old = before.find((one) => one.name === app.name);
      return !old || old.commit === app.commit ? [] : [`${app.name} ${old.ref} to ${app.ref}`];
    })
    .join(", ")}.`;
export const codeNote = (apps: App[]) => `Code: ${sentence(apps)}.`;

/** The apps of a request for a new instance (POST /instances "apps"). */
export function chosenApps(given: unknown, version: string): App[] {
  const list = Array.isArray(given) ? (given as Partial<Choice>[]) : [];
  if (!list.length || list.some((one) => !one || !one.name || !one.url || !one.ref))
    throw new Problem(400, "Send the apps as a list, each with its name, url and ref (a release or a branch).");
  const apps = (list as Choice[]).map(at);
  const frappe = apps.find((app) => app.name === "frappe");
  if (!frappe) throw new Problem(400, "The list of apps cannot be used. The app frappe is missing.");
  if (RELEASE.test(frappe.ref) && String(numbers(frappe.ref)[0]) !== version)
    throw new Problem(400, `Frappe ${frappe.ref} is not version ${version}. Choose a release of the same version.`);
  return [frappe, ...apps.filter((app) => app !== frappe)];
}

// ---------------------------------------------------------------- what an instance of it answers to

/** The endpoints under /instances/<name> that work for it (framework_gate.ALLOWED), and its actions. */
const ALLOWED = [
  /^(GET|PATCH|DELETE) $/,
  /^GET \/metrics(\/history)?$/,
  /^(GET|POST) \/domains$/,
  /^(PATCH|DELETE) \/domains\/[^/]+$/,
  /^POST \/domains\/[^/]+\/check$/,
  /^GET \/(ownership|responsibility)$/,
  /^PUT \/owner$/,
  /^GET \/logs(\/files|\/entries|\/download)?$/,
  /^GET \/shell$/,
  /^POST \/shell\/tickets$/,
  /^GET \/(releases|credentials|resources)$/,
  /^POST \/admin-password\/(reveal|rotate)$/,
  /^(POST \/imports|(GET|PUT|DELETE) \/imports\/[^/]+|POST \/imports\/[^/]+\/restore)$/,
  /^POST \/actions\/(start|restart|pause|switch-off|update|change-release|backup|restore|refresh-copy|rollback|repair|delete)$/,
];

/** The name of the instance whose endpoint `path` is refused for what the instance runs, else null. */
export function notFor(method: string, path: string): Instance | null {
  const found = /^\/instances\/([^/]+)(\/.*)?$/.exec(path);
  const instance = found && instances.get(decodeURIComponent(found[1]!));
  if (!instance || runsOdoo(instance)) return null;
  return ALLOWED.some((one) => one.test(`${method} ${found[2] ?? ""}`)) ? null : instance;
}

// ---------------------------------------------------------------- jobs

const START = ["Starting ERPNext", "Waiting for ERPNext to be ready"];
export const STEPS = {
  create: [
    "Building the code",
    "Preparing the instance",
    "Starting the database",
    "Installing ERPNext",
    "Creating the public link",
    ...START,
  ],
  copy: (source: string, branch = false) => [
    ...(branch ? ["Building the code"] : []),
    `Copying the data of ${source} (production)`,
    "Preparing the instance",
    "Starting the database",
    "Preparing the copy",
    "Restoring the data",
    "Switching off what reaches out",
    ...(branch ? ["Taking the copy to the code of its branch", "Migrating the data to the new code"] : []),
    "Creating the public link",
    ...START,
  ],
  refresh: (source: string, keeps: boolean, branch = false) => [
    ...(branch ? ["Building the code"] : []),
    `Copying the data of ${source} (production)`,
    ...(keeps ? ["Saving the current state first"] : []),
    "Preparing the instance",
    "Starting the database",
    "Preparing the copy",
    "Restoring the data",
    "Switching off what reaches out",
    ...(branch ? ["Taking the copy to the code of its branch", "Migrating the data to the new code"] : []),
    "Creating the public link",
    ...START,
  ],
  latest: [
    "Building the newest code",
    "Backing up the data before the update",
    "Migrating the data to the new code",
    ...START,
  ],
  switched: [
    "Building the code of the branch",
    "Backing up the data before the update",
    "Migrating the data to the new code",
    ...START,
  ],
  release: [
    "Building the code",
    "Backing up the data before the update",
    "Migrating the data to the new code",
    ...START,
  ],
  restore: (file: string) => [
    "Saving the current state first",
    `Restoring ${file}`,
    "Migrating the data to the instance's code",
    ...START,
  ],
  importing: (production: boolean) => [
    "Checking the files",
    "Saving the current state first",
    "Preparing the instance",
    "Restoring the data",
    ...(production ? [] : ["Switching off what reaches out"]),
    "Migrating the data to the instance's code",
    ...(production ? [] : ["Checking that everything is off"]),
    ...START,
  ],
  restart: ["Restarting ERPNext", "Waiting for ERPNext to be ready"],
  start: START,
};
/** The production instance each safe copy was made from; the copy itself does not say it to everybody. */
export const copyOf = new Map<string, string>();
export const keepsState = () => setting("copy_refresh_backup") !== false;
/** Mark an instance as a safe copy whose data was taken at `at`. */
export function markCopy(instance: Instance, source: string, at: number) {
  copyOf.set(instance.name, source);
  instance.safe_copy = { refreshed_at: iso(at), unfinished: false, keeps_state: keepsState() };
}
export const copyNote = (source: string) =>
  `This is a copy of ${source}. What reaches out was switched off before it started.`;

// ---------------------------------------------------------------- instances

/** An ERPNext instance as GET /instances shows it, still being created: no address, no apps, no figures. */
export function blank(
  name: string,
  version: string,
  stage: Stage,
  project: string,
  by: string,
  created: number,
  settings: Pick<Instance["settings"], "auto_pause" | "delete_after_days">,
): Instance {
  return {
    name,
    status: "creating",
    stage,
    project: projectReference(project),
    url: null,
    odoo: null,
    runtime: { framework: FRAPPE, name: "ERPNext", version, edition: null, database: null },
    apps: [],
    capabilities: CAPABILITIES,
    importable: true,
    import_unfinished: false,
    source: "plain",
    git: { repository: null, branch: null, branch_deleted_on_github: false, commit: null },
    settings: { auto_update: false, auto_upgrade: false, ...settings },
    usage: { cpu_percent: 0, memory_bytes: 0 },
    uptime: null,
    gateway_error: null,
    drift: null,
    update_failure: null,
    created_at: iso(created),
    last_visit_at: null,
    pauses_at: null,
    expires_at: null,
    current_job: null,
    created_by: by,
    disk: { database_bytes: null, files_bytes: null },
    recent_commits: [],
    submodules: [],
    rollback: null,
  };
}

/** It has its code and its address, and answers: the end of its creation. `named`: the branch its address is named
 *  after; an instance that got its branch later keeps the address it had. */
export function ready(instance: Instance, apps: App[], named: string | null = null) {
  instance.status = "online";
  instance.apps = apps;
  if (!apps.some((app) => app.name === "erpnext")) instance.runtime!.name = "Frappe";
  instance.managed_name = managedName(instance.name, named, instance.stage);
  instance.url = instance.managed_name?.url ?? null;
}

// ---------------------------------------------------------------- the sample project

const PROJECT = "orchard-foods";
const PRODUCTION = "orchard-foods";
const STAGING = "orchard-foods-staging";
const TRIAL = "orchard-packing-pallet-labels";
const GIB = 1024 ** 3;
const MIB = 1024 ** 2;

const set = (frappe: string, erpnext: string, own: string) =>
  [
    { name: "frappe", url: OFFERED.frappe, ref: frappe },
    { name: "erpnext", url: OFFERED.erpnext, ref: erpnext },
    { name: "orchard_packing", url: OWN_APP, ref: own },
  ].map(at);
/** What new instances of the sample project get, beside its own app. */
export const SAMPLE_CODE = {
  app: "orchard_packing",
  supports: ["16"],
  version: "16",
  apps: [
    { name: "frappe", url: OFFERED.frappe, ref: "v16.68.0" },
    { name: "erpnext", url: OFFERED.erpnext, ref: "v16.64.0" },
  ],
};

/** The instance runs `branch` of its project's repository, `behind` commits before its newest. */
export function onBranch(instance: Instance, url: string, branch: string, behind = 0) {
  const commits = commitsOf(findRepo(url)!, branch).slice(behind);
  const head = commits[0]!;
  instance.source = "repository";
  instance.git = {
    repository: url,
    branch,
    branch_deleted_on_github: false,
    commit: { sha: head.sha, subject: head.subject, author: head.author, age: ageText(Date.parse(head.when)) },
  };
  instance.recent_commits = commits;
}

function add(
  instance: Instance,
  apps: App[],
  profile: Omit<Profile, "seed" | "since" | "boostFrom" | "boostUntil">,
  upFor: number,
  visitedAgo: number,
  more: Partial<Instance>,
) {
  ready(instance, apps);
  Object.assign(instance, { last_visit_at: iso(OPENED - visitedAgo), ...more });
  instances.set(instance.name, instance);
  const seed = hash(instance.name);
  profiles.set(instance.name, { ...profile, seed, since: OPENED - upFor, boostFrom: 0, boostUntil: 0 });
}

const info = (text: string) => ({ text, level: "info" as const });

/** Get latest code that failed an hour ago, because the app asks for a package that does not exist: the instance goes on
 *  with the code it had, and the build says why. */
function failedBuild(instance: Instance) {
  const what = "The app orchard_packing needs the package zebra-labels==9.1, and that version does not exist.";
  const kept = "The instance was not changed: it still has the version from before.";
  const build: BuildFailure = {
    kept: "version",
    reasons: [{ code: "package_version", app: "orchard_packing", package: "zebra-labels==9.1" }],
  };
  const job = pastJob(instance, "Get latest code", "update", ["Building the newest code"], HOUR, 34, "karim", {
    status: "failed",
    error: `${what} ${kept}`,
    failure: {
      step: "Building the newest code",
      reason: what,
      kind: "other",
      details: [],
      repository: null,
      build,
    },
  });
  instance.update_failure = {
    message: job.error!,
    failed_at: job.finished_at,
    rolled_back: true,
    job: `/api/v1/jobs/${job.id}`,
    build,
    next_try: null,
  };
}

/** The client that runs ERPNext: production, one release behind, a safe copy of it where the next one is tried, and the
 *  instance of a branch in development, whose newest commit could not be built. */
export function seedErpnext() {
  PROJECT_NAMES[PROJECT] = "Orchard Foods";
  const first = set("v16.64.0", "v16.61.0", "main");
  const live = set("v16.66.0", "v16.63.0", "main");
  const copied = set("v16.66.0", "v16.63.0", "staging");
  const next = set("v16.68.0", "v16.64.0", "staging");
  const made = { production: 46 * DAY, staging: 3 * DAY, development: 2 * DAY };

  const production = blank(PRODUCTION, "16", "production", PROJECT, "omar", OPENED - made.production, {
    auto_pause: false,
    delete_after_days: 0,
  });
  const busy = { cpu: 3.1, memory: 1.62 * GIB, rpm: 46, ms: 74, errors: 0.03 };
  add(production, live, busy, 9 * DAY, 2 * MINUTE, {
    built_seconds: 186,
    disk: { database_bytes: Math.round(1.4 * GIB), files_bytes: 620 * MIB },
  });
  const staging = blank(STAGING, "16", "staging", PROJECT, "lena", OPENED - made.staging, {
    auto_pause: true,
    delete_after_days: 90,
  });
  const quiet = { cpu: 0.8, memory: 0.92 * GIB, rpm: 5, ms: 96, errors: 0 };
  add(staging, next, quiet, 26 * HOUR, 35 * MINUTE, {
    built_seconds: 154,
    pauses_at: iso(OPENED - 35 * MINUTE + Number(setting("idle_hours") ?? 6) * HOUR),
    expires_at: iso(OPENED - made.staging + 90 * DAY),
    disk: { database_bytes: Math.round(1.4 * GIB), files_bytes: 604 * MIB },
  });

  onBranch(production, OWN_APP, "main");
  onBranch(staging, OWN_APP, "staging");
  markCopy(staging, PRODUCTION, OPENED - made.staging);

  const trial = blank(TRIAL, "16", "development", PROJECT, "karim", OPENED - made.development, {
    auto_pause: true,
    delete_after_days: 30,
  });
  const small = { cpu: 0.6, memory: 0.81 * GIB, rpm: 3, ms: 104, errors: 0 };
  add(trial, set("v16.68.0", "v16.64.0", "pallet-labels"), small, 5 * HOUR, 18 * MINUTE, {
    built_seconds: 171,
    pauses_at: iso(OPENED - 18 * MINUTE + Number(setting("idle_hours") ?? 6) * HOUR),
    expires_at: iso(OPENED - made.development + 30 * DAY),
    disk: { database_bytes: 284 * MIB, files_bytes: 9 * MIB },
  });
  onBranch(trial, OWN_APP, "pallet-labels", 1);
  trial.apps = trial.apps?.map((app) =>
    app.url === OWN_APP ? { ...app, commit: commitOf(app.url, app.ref, trial.git.commit!.sha) } : app,
  );

  pastJob(production, "Create instance", "create", STEPS.create, made.production, 186, "omar", {
    notes: [info(codeNote(first))],
  });
  pastJob(production, "Change the release", "update", STEPS.release, 9 * DAY, 78, "omar", {
    notes: [info(changedNote(first, live))],
  });
  pastJob(production, "Back up", "backup", ["Backing up the database and files"], 4 * DAY, 7, "lena");
  pastJob(staging, "Create instance", "create", STEPS.copy(PRODUCTION), made.staging, 154, "lena", {
    notes: [info(copyNote(PRODUCTION)), info(codeNote(copied))],
  });
  pastJob(production, "Get latest code", "update", STEPS.latest, 6 * DAY, 74, "omar", {
    notes: [info("New code: orchard_packing (main).")],
  });
  pastJob(staging, "Get latest code", "update", STEPS.latest, 5 * HOUR, 69, "lena", {
    notes: [info("New code: orchard_packing (staging).")],
  });
  pastJob(trial, "Create instance", "create", STEPS.create, made.development, 171, "karim", {
    notes: [info(codeNote(trial.apps ?? []))],
  });
  pastJob(trial, "Get latest code", "update", STEPS.latest, 5 * HOUR, 71, "karim", {
    notes: [info("New code: orchard_packing (pallet-labels).")],
  });
  failedBuild(trial);
  pastJob(staging, "Change the release", "update", STEPS.release, 26 * HOUR, 81, "lena", {
    notes: [info(changedNote(copied, next))],
  });

  const midnight = new Date(OPENED);
  midnight.setUTCHours(0, 3, 0, 0);
  const lastNight = midnight.getTime() > OPENED ? midnight.getTime() - DAY : midnight.getTime();
  addBackup(production, "daily", lastNight, 214 * MIB);
  addBackup(production, "manual", OPENED - 4 * DAY, 209 * MIB, "Before the yearly stock count");
  addBackup(production, "before-update", OPENED - 9 * DAY + 20 * SECOND, 203 * MIB);
  addBackup(production, "before-update", OPENED - 6 * DAY + 20 * SECOND, 205 * MIB);
  addBackup(staging, "before-update", OPENED - 26 * HOUR + 20 * SECOND, 207 * MIB);
  addBackup(staging, "before-update", OPENED - 5 * HOUR + 20 * SECOND, 207 * MIB);
  addBackup(trial, "before-update", OPENED - 5 * HOUR + 20 * SECOND, 3 * MIB);

  const entry = (ago: number, user: string, event: string, instance: string, detail?: string) =>
    audit.push({ ts: (OPENED - ago) / 1000, user, ip: "198.51.100.24", event, ok: true, instance, detail });
  entry(made.production, "omar", "Create instance", PRODUCTION, `ERPNext 16, production: ${sentence(first)}`);
  entry(9 * DAY, "omar", "instance action: Change the release", PRODUCTION);
  entry(made.staging, "lena", "Create instance", STAGING, `ERPNext 16, staging, a safe copy of ${PRODUCTION}`);
  entry(26 * HOUR, "lena", "instance action: Change the release", STAGING);
  entry(made.development, "karim", "Create instance", TRIAL, `ERPNext 16, development: ${sentence(trial.apps ?? [])}`);
  audit.sort((a, b) => b.ts - a.ts);
}

/** The most memory its services may use together (FRAPPE_MEMORY_*). */
export const memoryOf = (stage: Stage) => ({ production: 4088, staging: 2528, development: 1536 })[stage] * MIB;

/** What it runs, as its terminal says it: "ERPNext 16". */
export const runs = (instance: Instance) => `${instance.runtime?.name ?? "ERPNext"} ${versionOf(instance)}`;
