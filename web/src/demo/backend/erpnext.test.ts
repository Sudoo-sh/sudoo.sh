// The demo's ERPNext project through its /api/v1, as the web app reads it: the sample instances, a new one, a safe
// copy, a newer release, backups, logs, the terminal, and what is refused as the panel refuses it. Run with `npm test`.

import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type {
  InstanceResources,
  AppReleases,
  FrameworkInfo,
  Instance,
  Job,
  OfferedApp,
  Project,
  ShellOptions,
} from "@/api/types";
import { runsOdoo } from "@/lib/runs";
import { answer } from "./api";
import { seedTeams } from "./access";
import { otherAnswers } from "./erpnext-shell";
import { projects, seedProjects } from "./projects";
import { audit, backups, instances, jobs, seedAll, session, setting, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

const LIVE = "orchard-foods";
const COPY = "orchard-foods-staging";

async function call(method: string, path: string, body?: unknown, query = "") {
  const found = await answer(method, path, new URLSearchParams(query), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string };
  return { status: found.status, data: json.data, detail: json.detail };
}
const get = async <T>(path: string, query = "") => (await call("GET", path, undefined, query)).data as T;
/** The job a request starts, run to its end. */
async function run(method: string, path: string, body: unknown): Promise<Job> {
  const { status, data, detail } = await call(method, path, body);
  expect(detail ?? "").toBe("");
  expect(status).toBe(202);
  await vi.advanceTimersByTimeAsync(120_000);
  return data as Job;
}

beforeAll(() => {
  session.signedIn = true;
  session.role = "super_admin";
});
beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: false });
  for (const kept of [instances, projects]) kept.clear();
  for (const list of [backups, jobs, audit]) list.length = 0;
  seedAll();
  seedTeams();
  seedProjects();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("the sample project that runs ERPNext", () => {
  test("has an instance of ERPNext 16 on three of its branches, with an app of its own", async () => {
    const list = (await get<Instance[]>("/instances", "limit=500")).filter((i) => !runsOdoo(i));
    expect(list.map((i) => [i.name, i.stage, i.status, i.runtime?.name, i.runtime?.version])).toEqual([
      [LIVE, "production", "online", "ERPNext", "16"],
      [COPY, "staging", "online", "ERPNext", "16"],
      ["orchard-packing-pallet-labels", "development", "online", "ERPNext", "16"],
    ]);
    for (const instance of list) expect(instance.apps?.map((a) => a.name)).toContain("orchard_packing");
    const project = await get<Project>(`/projects/${LIVE}`);
    expect(project).toMatchObject({ kind: "repository", framework: "frappe", framework_name: "ERPNext", odoo: null });
    expect(project.odoo_updates).toBeUndefined();
    expect(project.health?.score).toBeGreaterThan(0);
    expect(project.images?.icon).toBeTruthy();
  });

  test("every instance is one of a branch, and its status watches production", async () => {
    const page = await get<{ plain_instances: string[] }>(`/projects/${LIVE}`);
    expect(page.plain_instances).toEqual([]);
    const status = await get<{ production: boolean; targets: { name: string; state: string }[] }>(
      `/projects/${LIVE}/status`,
    );
    expect(status.production).toBe(true);
    expect(status.targets.filter((t) => t.name === LIVE).map((t) => t.state)).toEqual(["up", "up"]);
  });

  test("leaves the other projects, the first ones and the production limit as they were", async () => {
    const all = await get<Project[]>("/projects");
    expect(all.filter((p) => p.framework !== "frappe").every((p) => p.odoo)).toBe(true);
    expect(all[0]!.id).toBe("acme-retail");
    const plan = await get<{ production: { limit: number; refusal: string | null } }>("/instance-plan", "version=19.0");
    expect(plan.production.refusal).toContain("At most 4 production instances");
  });

  test("shows the instance with its backups, jobs and no Odoo update", async () => {
    const instance = await get<Instance>(`/instances/${LIVE}`);
    expect(instance.odoo_updates).toBeNull();
    expect(instance.newer_odoo_image).toBe(false);
    expect(instance.backups?.map((b) => b.kind)).toEqual(expect.arrayContaining(["daily", "manual", "before-update"]));
    expect(instance.recent_jobs?.map((j) => j.action)).toContain("Change the release");
  });
});

describe("what ERPNext does not have is refused as the panel refuses it", () => {
  test("its resources answer only that there is no right-size advice", async () => {
    const found = await get<InstanceResources>(`/instances/${LIVE}/resources`);
    expect(Object.keys(found)).toEqual(["right_size"]);
    expect(found.right_size?.reason).toBe("not_adjustable");
  });

  test.each([
    ["PUT", "/resources"],
    ["GET", "/odoo-users"],
    ["GET", "/restore-preview"],
    ["POST", "/actions/upgrade"],
    ["POST", "/actions/switch-branch"],
    ["POST", "/actions/update-images"],
    ["POST", "/master-password/reveal"],
  ])("%s %s", async (method, suffix) => {
    const found = await call(method, `/instances/${LIVE}${suffix}`, {});
    expect([found.status, found.detail]).toEqual([404, "ERPNext instances do not support this."]);
    expect((await call(method, `/instances/acme-retail-main${suffix}`, {})).detail ?? "").not.toContain("ERPNext");
  });
});

describe("a new ERPNext instance", () => {
  test("is offered with the newest release first, while the setting is on", async () => {
    const [odoo, other] = await get<FrameworkInfo[]>("/frameworks");
    expect([odoo!.id, odoo!.offered, other!.id, other!.name, other!.offered]).toEqual([
      "odoo",
      true,
      "frappe",
      "ERPNext",
      true,
    ]);
    const apps = await get<OfferedApp[]>("/frameworks/frappe/apps", `version=${other!.versions[0]}`);
    expect(apps.map((a) => [a.name, a.required, a.releases[0]])).toEqual([
      ["frappe", true, "v16.68.0"],
      ["erpnext", false, "v16.64.0"],
    ]);
    const row = settings.find((s) => s.key === "frappe_enabled")!;
    row.value = false;
    try {
      expect((await call("GET", "/frameworks/frappe/apps", undefined, "version=16")).status).toBe(404);
      expect((await call("POST", "/instances", { framework: "frappe", version: "16" })).status).toBe(400);
      expect((await get<FrameworkInfo[]>("/frameworks"))[1]!.offered).toBe(false); // there are instances of it
    } finally {
      row.value = true;
    }
  });

  test("runs the chosen apps in a project of its own", async () => {
    const apps = [
      { name: "frappe", url: "https://github.com/frappe/frappe", ref: "v16.67.1" },
      { name: "erpnext", url: "https://github.com/frappe/erpnext", ref: "v16.64.0" },
    ];
    const plan = await get<{ name: string; database: string }>("/instance-plan", "framework=frappe&version=16");
    expect(plan.name).toMatch(/^erpnext-16-/);
    expect(plan.database).toBe("");
    const job = await run("POST", "/instances", {
      framework: "frappe",
      version: "16",
      apps,
      new_project: "Harbour Tools",
      name: "harbour-tools",
      stage: "development",
    });
    expect(job.steps.map((s) => s.title)).toContain("Installing ERPNext");
    const made = await get<Instance>("/instances/harbour-tools");
    expect([made.status, made.odoo, made.source]).toEqual(["online", null, "plain"]);
    expect(made.apps?.map((a) => a.ref)).toEqual(["v16.67.1", "v16.64.0"]);
    expect((await get<Project>("/projects/harbour-tools")).framework).toBe("frappe");
  });

  test("can be a safe copy of production, in its project", async () => {
    const body = { framework: "frappe", copy_of: LIVE, name: "orchard-try", stage: "development" };
    const job = await run("POST", "/instances", body);
    expect(job.steps[0]!.title).toBe(`Copying the data of ${LIVE} (production)`);
    expect(job.notes.map((n) => n.text)[0]).toContain("What reaches out was switched off");
    const made = await get<Instance>("/instances/orchard-try");
    expect(made.apps).toEqual((await get<Instance>(`/instances/${LIVE}`)).apps);
    expect(made.project?.id).toBe(LIVE);
    const refused = await call("POST", "/instances", { framework: "frappe", copy_of: COPY, stage: "development" });
    expect(refused.detail).toContain("only production is copied");
  });

  test("does not go into a project of Odoo, nor an Odoo one into its", async () => {
    const apps = [{ name: "frappe", url: "https://github.com/frappe/frappe", ref: "v16.68.0" }];
    const odoo = [...projects.values()].find((p) => p.plain && !p.framework)!.id;
    const own = { framework: "frappe", version: "16", apps, project: odoo };
    expect((await call("POST", "/instances", own)).status).toBe(404);
    expect((await call("POST", "/instances", { version: "19.0", project: LIVE })).status).toBe(404);
  });
});

describe("work on an ERPNext instance", () => {
  const act = (name: string, action: string, body: Record<string, unknown> = {}) =>
    run("POST", `/instances/${name}/actions/${action}`, body);

  test("a newer release: only forward, production confirmed, with a backup first", async () => {
    const found = await get<AppReleases[]>(`/instances/${LIVE}/releases`);
    expect(found.find((a) => a.name === "erpnext")!.releases).toEqual(["v16.64.0"]);
    const path = `/instances/${LIVE}/actions/change-release`;
    const releases = { erpnext: "v16.64.0" };
    expect((await call("POST", path, { releases })).status).toBe(400);
    const back = await call("POST", path, { releases: { erpnext: "v16.62.0" }, confirm_production: true });
    expect([back.status, back.detail]).toEqual([409, expect.stringContaining("cannot go back")]);
    const before = backups.filter((b) => b.kind === "before-update" && b.instance === LIVE).length;
    const job = await act(LIVE, "change-release", { releases, confirm_production: true });
    expect(job.notes.map((n) => n.text)).toEqual(["New code: erpnext v16.63.0 to v16.64.0."]);
    expect(backups.filter((b) => b.kind === "before-update" && b.instance === LIVE)).toHaveLength(before + 1);
    const refs = (await get<Instance>(`/instances/${LIVE}`)).apps!.map((a) => a.ref);
    expect(refs).toEqual(["v16.66.0", "v16.64.0", "main"]);
  });

  test("a backup, a restore of its own only, and the way back", async () => {
    await act(COPY, "backup", { comment: "Before a try" });
    const own = backups.find((b) => b.instance === COPY && b.kind === "manual")!;
    expect(own).toMatchObject({ db: "site", version: "16", edition: null, comment: "Before a try" });
    const other = backups.find((b) => b.instance === LIVE)!.file;
    expect((await call("POST", `/instances/${COPY}/actions/restore`, { file: other })).status).toBe(409);
    await act(COPY, "restore", { file: own.file });
    expect((await get<Instance>(`/instances/${COPY}`)).rollback?.backups).toHaveLength(1);
    const back = await act(COPY, "rollback");
    expect(back.notes.at(-1)!.text).toContain("before-restore");
    expect((await get<Instance>(`/instances/${COPY}`)).rollback).toBeNull();
  });

  test("a safe copy is refreshed from production, with the way back", async () => {
    expect((await get<Instance>(`/instances/${LIVE}`)).safe_copy ?? null).toBeNull();
    const refused = await call("POST", `/instances/${LIVE}/actions/refresh-copy`, { confirm_production: true });
    expect([refused.status, refused.detail]).toEqual([409, expect.stringContaining("is not a safe copy")]);
    const before = (await get<Instance>(`/instances/${COPY}`)).safe_copy!;
    await act(COPY, "refresh-copy");
    const copy = await get<Instance>(`/instances/${COPY}`);
    expect(copy.safe_copy!.refreshed_at! > before.refreshed_at!).toBe(true);
    const others = (instance: Instance) => instance.apps!.filter((a) => a.name !== "orchard_packing");
    expect(others(copy)).toEqual(others(await get<Instance>(`/instances/${LIVE}`)));
    expect(copy.apps!.find((a) => a.name === "orchard_packing")!.ref).toBe("staging"); // the code of its branch
    expect(copy.rollback?.backups).toHaveLength(1);
  });

  test("the project has production's address and says what it can do", async () => {
    expect(await get(`/projects/orchard-foods/address`)).toMatchObject({ instance: LIVE });
    const project = await get<{ capabilities: string[] }>(`/projects/orchard-foods`);
    expect(project.capabilities).toContain("mail_catcher");
  });

  test("pause and start, and no step of any of its jobs names Odoo", async () => {
    await act(COPY, "pause");
    expect((await get<Instance>(`/instances/${COPY}`)).status).toBe("paused");
    await act(COPY, "start");
    await act(COPY, "restart");
    await act(COPY, "update");
    await run("DELETE", `/instances/${COPY}`, { confirm: COPY });
    expect(instances.has(COPY)).toBe(false);
    const said = jobs
      .filter((j) => [LIVE, COPY].includes(j.instance))
      .flatMap((j) => [j.action, ...j.steps.map((s) => s.title)]);
    expect(said.filter((text) => /odoo/i.test(text))).toEqual([]);
  });
});

describe("its logs and its terminal", () => {
  test("a log for each program, with the parts of its lines", async () => {
    const names = async (name: string) =>
      (await get<{ name: string }[]>(`/instances/${name}/logs/files`)).map((f) => f.name);
    expect(await names(LIVE)).toEqual(
      expect.arrayContaining(["web.log", "worker-short.log", "scheduler.log", "db.log"]),
    );
    expect(await names(COPY)).not.toContain("scheduler.log");
    for (const log of await names(LIVE)) {
      const found = await get<{ text: string; message?: string; time: string | null }[]>(
        `/instances/${LIVE}/logs/entries`,
        `log=${log}`,
      );
      expect(found.length, log).toBeGreaterThan(0);
      expect(found.every((e) => e.message !== undefined && e.time === null && !/odoo/i.test(e.text))).toBe(true);
    }
    const errors = await get<{ level: string }[]>(`/instances/${LIVE}/logs/entries`, "level=ERROR");
    expect(new Set(errors.map((e) => e.level))).toEqual(new Set(["ERROR"]));
    expect((await call("GET", `/instances/${LIVE}/logs/entries`, undefined, "log=odoo.log")).status).toBe(400);
  });

  test("a shell, its console and its database, none as root", async () => {
    const options = await get<ShellOptions>(`/instances/${COPY}/shell`);
    expect(Object.keys(options.targets)).toEqual(["shell", "console", "database"]);
    expect(options.root).toMatchObject({ allowed: false, code: "root-off" });
    const shell = otherAnswers(instances.get(COPY)!, "shell");
    expect(shell.banner).toContain("running ERPNext 16");
    expect(shell.run("bench --site site.internal list-apps")).toContain("orchard_packing");
    const own = shell.prompt();
    shell.run("bench --site site.internal mariadb");
    expect(shell.prompt()).toContain("MariaDB");
    shell.run("exit");
    expect(shell.prompt()).toBe(own);
    expect(shell.run("exit")).toBeNull();
  });
});

test("its password is the Administrator's, and no port is called Odoo", async () => {
  const found = await get<{ login: string; ports: Record<string, number> }>(`/instances/${LIVE}/credentials`);
  expect([found.login, Object.keys(found.ports)]).toEqual(["Administrator", ["gateway", "frappe"]]);
});

test("the setting is on in the demo", () => {
  expect(setting("frappe_enabled")).toBe(true);
});
