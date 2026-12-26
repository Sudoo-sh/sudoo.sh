// The demo's projects whose repository is one app (src/sudoo/projects/repository_app.py, app_instances.py): what a
// repository holds, the version and the other apps new instances get, the apps of a branch's instance, and what a
// change to the app needs. The repositories are made up (REPOS in state.ts, those with `app`).

import type { AppChange, AppChoice, CheckItem, Instance, ProjectCode, RepositoryAppInfo } from "@/api/types";
import { versionOf } from "@/lib/runs";
import { at, commitOf, offeredApps, VERSIONS, type App } from "./erpnext";
import { membersOf, productionInstance, type DemoProject } from "./projects";
import { findRepo, OWNER, repoUrl, REPOS, type DemoRepo } from "./state";
import { Problem } from "./util";

type AppRepo = DemoRepo & { app: NonNullable<DemoRepo["app"]> };

/** Refused with a code: the web app says it in the reader's language (i18n/app-projects.ts). */
export class RefusedApp extends Problem {
  readonly extra: Record<string, unknown>;
  constructor(detail: string, code: string, values: Record<string, string> = {}) {
    super(409, detail);
    this.extra = { code, values };
  }
}

/** Whether instances of the project run branches of its app. */
export const isAppProject = (project: DemoProject | undefined): project is DemoProject & { code: ProjectCode } =>
  !!project?.code && !project.plain;

/** The repository somebody typed, when it holds one app. */
export function appRepository(typed: unknown): AppRepo {
  const wanted = String(typed ?? "")
    .trim()
    .replace(/^https:\/\/github\.com\//, "")
    .replace(/\.git$/, "")
    .replace(/\/$/, "");
  if (!wanted)
    throw new Problem(400, "Give the repository's address, for example https://github.com/company/repository.");
  const repo = findRepo(`https://github.com/${wanted}`);
  if (!repo) {
    const known = REPOS.filter((one) => one.app).map((one) => one.name);
    throw new Problem(400, `The server cannot read ${wanted}. In the demo, pick one of ${known.join(", ")}.`);
  }
  if (!repo.app)
    throw new RefusedApp(
      "This repository is no Frappe app. A project's repository holds one app at its root: a folder with the app's name and hooks.py in it.",
      "app_none",
    );
  return repo as AppRepo;
}

const choice = ({ name, url, ref }: AppChoice): AppChoice => ({ name, url, ref });
const versionsOf = (repo: AppRepo) => VERSIONS.filter((one) => repo.app.supports.includes(one));

/** The version and the apps to begin with: production's, else the newest releases. */
function suggested(repo: AppRepo, project?: DemoProject): RepositoryAppInfo["suggested"] {
  const members = project ? membersOf(project.id) : [];
  const like = members.find((one) => one.stage === "production") ?? members[0];
  if (like?.apps?.length && versionsOf(repo).includes(versionOf(like)))
    return { version: versionOf(like), apps: like.apps.filter((one) => one.name !== repo.app.name).map(choice) };
  const version = versionsOf(repo)[0]!;
  const apps = offeredApps("frappe", version).map((one) => ({ name: one.name, url: one.url, ref: one.releases[0]! }));
  return { version, apps };
}

/** The project's instances that run the app from a branch already: they become that branch's. */
export function adoptable(project: DemoProject, repo: AppRepo): { instance: string; branch: string }[] {
  return membersOf(project.id).flatMap((instance) => {
    const own = instance.apps?.find((one) => one.name === repo.app.name && findRepo(one.url) === repo);
    return own && !instance.git.branch && repo.branches.includes(own.ref)
      ? [{ instance: instance.name, branch: own.ref }]
      : [];
  });
}

/** GET /projects/repository-app */
export function look(typed: unknown, project?: DemoProject): RepositoryAppInfo {
  const repo = appRepository(typed);
  return {
    app: repo.app.name,
    supports: repo.app.supports,
    requires: repo.app.requires,
    versions: versionsOf(repo),
    repository: `${OWNER}/${repo.name}`,
    default_branch: repo.defaultBranch,
    suggested: suggested(repo, project),
    adopts: project ? adoptable(project, repo) : [],
  };
}

/** What the project keeps of a request's version and apps; the suggested ones for what was left out. */
export function chosenCode(repo: AppRepo, body: Record<string, unknown>, project?: DemoProject): ProjectCode {
  const start = project?.code ?? suggested(repo, project);
  const version = String(body.version ?? start.version);
  const apps = Array.isArray(body.apps) ? (body.apps as AppChoice[]).map(choice) : start.apps;
  const { name, supports, requires } = repo.app;
  if (!VERSIONS.includes(version)) throw new Problem(400, "Choose a version of ERPNext from the list.");
  if (!supports.includes(version))
    throw new RefusedApp(`${name} works with version ${supports.join(", ")}, not with ${version}.`, "app_version", {
      app: name,
      supports: supports.join(", "),
      version,
    });
  const missing = requires.filter((one) => !apps.some((app) => app.name === one));
  if (missing.length)
    throw new RefusedApp(
      `${name} needs the app ${missing.join(", ")}, which is not among the project's apps.`,
      "app_needs",
      { app: name, missing: missing.join(", ") },
    );
  return { app: name, supports, version, apps };
}

/** The apps of a new instance of `branch`: those the project chose, or production's for a copy of it. */
export function appsFor(project: DemoProject & { code: ProjectCode }, branch: string, source?: Instance | null): App[] {
  const others = source ? (source.apps ?? []) : project.code.apps;
  const own = { name: project.code.app, url: repoUrl(project.repo!.name), ref: branch };
  return [...others.filter((one) => one.name !== own.name), own].map((one) => at(one));
}

/** The instance runs `branch` now, at its newest commit. */
export function moveTo(instance: Instance, app: string, branch: string, sha?: string) {
  instance.apps = instance.apps?.map((one) => {
    if (one.name !== app) return one;
    return { ...one, ref: branch, commit: commitOf(one.url, branch, sha) };
  });
}

// ---------------------------------------------------------------- what a change to the app needs

/** The files a branch changes that decide whether the data is migrated (frameworks/frappe/update.py). */
export function changeOf(project: DemoProject & { code: ProjectCode }, head: string): AppChange {
  const app = project.code.app;
  const none = { name: app, migration: "no" as const, reasons: [], conflicts: [] };
  if (head === "cold-chain" || head === project.repo?.defaultBranch) return none;
  const file = `${app}/${app}/doctype/pallet_label/pallet_label.json`;
  return { ...none, migration: "yes", reasons: [{ path: file, why: "a standard record" }] };
}

/** The items of the checklist that take the place of those about modules and Odoo (projects/promotion.py). */
export function checkItems(project: DemoProject & { code: ProjectCode }, branch: string): CheckItem[] {
  const app = changeOf(project, branch);
  const production = productionInstance(project);
  const target = production ? versionOf(production) : project.code.version;
  const member = membersOf(project.id).find((one) => one.git.branch === branch);
  const mine = member ? versionOf(member) : project.code.version;
  const paths = app.reasons.map((one) => one.path).join(", ");
  return [
    app.migration === "no"
      ? {
          key: "migrations",
          status: "ok",
          app,
          ahead: 3,
          behind: 0,
          text: "The change does not need production's data to be migrated.",
        }
      : {
          key: "migrations",
          status: "warning",
          app,
          ahead: 3,
          behind: 0,
          text: `Production's data is migrated for this change (${paths}). Production is stopped while that runs. Try it on staging first.`,
        },
    mine === target
      ? {
          key: "version",
          status: "ok",
          branch_series: [mine],
          production_series: [target],
          text: `${branch} and production both run version ${target} of ERPNext.`,
        }
      : {
          key: "version",
          status: "blocked",
          branch_series: [mine],
          production_series: [target],
          text: `${branch} runs version ${mine} of ERPNext, production version ${target}: code for one cannot be used on the other.`,
        },
  ];
}
