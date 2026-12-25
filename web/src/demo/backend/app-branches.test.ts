// The demo's project whose repository is one app (Orchard Foods) through its /api/v1: its branches and their builds,
// a new instance of a branch, new code by hand, moving a change to production, and connecting a repository.

import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type {
  BranchCompare,
  Build,
  HistoryEntry,
  Instance,
  Job,
  ProductionSwitchOffer,
  ProjectDetail,
  PromotionCheck,
  RepositoryAppInfo,
} from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { projects, seedProjects } from "./projects";
import { audit, backups, instances, jobs, seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

const ORCHARD = "/projects/orchard-foods";
const LIVE = "orchard-foods";
const COPY = "orchard-foods-staging";
const TRIAL = "orchard-packing-pallet-labels";

async function call(method: string, path: string, body?: unknown, query = "") {
  const found = await answer(method, path, new URLSearchParams(query), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string; code?: string };
  return { status: found.status, data: json.data, detail: json.detail, code: json.code };
}
const get = async <T>(path: string, query = "") => (await call("GET", path, undefined, query)).data as T;
async function run(method: string, path: string, body: unknown): Promise<Job> {
  const { status, data, detail } = await call(method, path, body);
  expect(detail ?? "").toBe("");
  expect(status).toBe(202);
  await vi.advanceTimersByTimeAsync(120_000);
  return data as Job;
}
const branch = async (name: string) =>
  (await get<ProjectDetail>(ORCHARD)).branches_list.find((one) => one.name === name)!;
const own = (instance: Instance) => instance.apps!.find((one) => one.name === "orchard_packing")!;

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

describe("the branches of Orchard Foods", () => {
  test("are four, each with its stage, its commit and its instance", async () => {
    const page = await get<ProjectDetail>(ORCHARD);
    expect(page.branches_list.map((b) => [b.name, b.stage, b.instances])).toEqual([
      ["main", "production", [LIVE]],
      ["staging", "staging", [COPY]],
      ["cold-chain", "development", []],
      ["pallet-labels", "development", [TRIAL]],
    ]);
    expect(page.branches_list.every((b) => b.commit?.subject)).toBe(true);
    expect(page.code).toMatchObject({ app: "orchard_packing", version: "16", supports: ["16"] });
    expect(page.capabilities).toContain("repository_app");
  });

  test("have a history of builds: the last one failed and says why", async () => {
    const entries = await get<HistoryEntry[]>(`${ORCHARD}/branches/pallet-labels/history`);
    const builds = entries.filter((e): e is Build => e.type === "build");
    expect(builds.map((b) => [b.status, b.by])).toEqual([
      ["failed", "karim"],
      ["success", "karim"],
      ["dropped", "karim"],
    ]);
    expect(builds[0]!.failure?.build?.reasons[0]!.code).toBe("package_version");
    // it tried the branch's newest commit; the instance goes on with the one before
    expect(builds[0]!.commit!.sha).toBe((await branch("pallet-labels")).commit!.sha);
    const instance = await get<Instance>(`/instances/${TRIAL}`);
    expect(instance.git.commit!.sha).not.toBe(builds[0]!.commit!.sha);
    expect(own(instance).commit.startsWith(instance.git.commit!.sha)).toBe(true);
    expect(builds.every((b) => !b.checks && !b.tests && !b.messages.length)).toBe(true);
  });
});

describe("an instance of a branch", () => {
  const create = (name: string, body: Record<string, unknown> = {}) =>
    run("POST", `${ORCHARD}/branches/${name}/instances`, body);

  test("runs the project's version and apps with the branch's code", async () => {
    const job = await create("cold-chain");
    const made = await get<Instance>(`/instances/${job.instance}`);
    expect(job.instance).toBe("orchard-packing-cold-chain");
    expect(made.apps!.map((a) => [a.name, a.ref])).toEqual([
      ["frappe", "v16.68.0"],
      ["erpnext", "v16.64.0"],
      ["orchard_packing", "cold-chain"],
    ]);
    expect(made.git.branch).toBe("cold-chain");
    expect((await branch("cold-chain")).instances).toEqual([job.instance]);
    expect((await call("POST", `${ORCHARD}/branches/cold-chain/instances`, {})).status).toBe(409);
  });

  test("in staging is a safe copy of production with the branch's code", async () => {
    await call("PUT", `${ORCHARD}/branches/cold-chain/stage`, { stage: "staging" });
    const job = await create("cold-chain");
    const made = await get<Instance>(`/instances/${job.instance}`);
    expect(job.steps.map((s) => s.title)).toContain("Taking the copy to the code of its branch");
    expect(made.safe_copy).toBeTruthy();
    expect(made.apps!.map((a) => a.ref)).toEqual(["v16.66.0", "v16.63.0", "cold-chain"]);
  });

  test("gets the newest code by hand, with a backup first; what is Odoo's is refused", async () => {
    const before = own(await get<Instance>(`/instances/${TRIAL}`)).commit;
    const count = backups.filter((b) => b.instance === TRIAL).length;
    await run("POST", `/instances/${TRIAL}/actions/update`, {});
    const after = await get<Instance>(`/instances/${TRIAL}`);
    expect(own(after).commit).not.toBe(before);
    expect(after.update_failure).toBeNull();
    expect(backups.filter((b) => b.instance === TRIAL)).toHaveLength(count + 1);
    const refused = await call("POST", `${ORCHARD}/branches/pallet-labels/instances`, { another: true, demo: true });
    expect(refused.status).toBe(400);
  });

  test("of staging is rebuilt from production and keeps its branch", async () => {
    await run("POST", `${ORCHARD}/branches/staging/rebuild`, {});
    const copy = await get<Instance>(`/instances/${COPY}`);
    expect(copy.apps!.map((a) => a.ref)).toEqual(["v16.66.0", "v16.63.0", "staging"]);
  });

  test("starts with a new branch made in the panel", async () => {
    const made = await call("POST", `${ORCHARD}/branches`, { name: "returns", base: "main", stage: "development" });
    expect(made.status).toBe(201);
    await vi.advanceTimersByTimeAsync(120_000);
    const name = (made.data as { instance: string }).instance;
    expect(own(await get<Instance>(`/instances/${name}`)).ref).toBe("returns");
  });
});

describe("from development to production", () => {
  test("says what the change needs, and nothing of Odoo", async () => {
    const found = await get<BranchCompare>(`${ORCHARD}/compare`, "base=main&head=staging");
    expect(found.app).toMatchObject({ name: "orchard_packing", migration: "yes" });
    expect((await get<BranchCompare>(`${ORCHARD}/compare`, "base=main&head=cold-chain")).app!.migration).toBe("no");
    const check = await get<PromotionCheck>(`${ORCHARD}/branches/staging/promotion-check`, "mode=merge");
    expect(check.items.map((i) => i.key)).toEqual(["build", "backup", "migrations", "version", "lock"]);
    expect(check.items.map((i) => i.text).join(" ")).not.toMatch(/odoo|module/i);
  });

  test("production takes a branch's code, and the branch its stage", async () => {
    const offer = await get<ProductionSwitchOffer>(`${ORCHARD}/branches/staging/production-switch`);
    expect(offer.available).toBe(true);
    expect((await call("POST", "/session/confirm", { method: "totp", code: "123456" })).status).toBeLessThan(300);
    const body = { confirm: "Orchard Foods", confirm_production: true, promote_anyway: true };
    const job = await run("POST", `${ORCHARD}/branches/staging/production-switch`, body);
    expect(job.steps[0]!.title).toBe("Building the code of the branch");
    const live = await get<Instance>(`/instances/${LIVE}`);
    expect([live.git.branch, own(live).ref]).toEqual(["staging", "staging"]);
    expect((await branch("staging")).stage).toBe("production");
  });

  test("no step of any job of the project names Odoo", () => {
    const said = jobs
      .filter((j) => [LIVE, COPY, TRIAL].includes(j.instance))
      .flatMap((j) => [j.action, ...j.steps.map((s) => s.title), ...j.notes.map((n) => n.text)]);
    expect(said.length).toBeGreaterThan(10);
    expect(said.filter((text) => /odoo/i.test(text))).toEqual([]);
  });
});

describe("a project gets a repository", () => {
  const look = (repository: string, query = "framework=frappe") =>
    call("GET", "/projects/repository-app", undefined, `${query}&repository=${encodeURIComponent(repository)}`);

  test("only one that holds an app and has no project", async () => {
    const found = (await look("example-integrator/harbour-visits")).data as RepositoryAppInfo;
    expect(found).toMatchObject({ app: "harbour_visits", supports: ["15", "16"], requires: ["erpnext"], adopts: [] });
    expect(found.suggested.apps.map((a) => a.name)).toEqual(["frappe", "erpnext"]);
    expect(await look("example-integrator/odoo-common")).toMatchObject({ status: 409, code: "app_none" });
    expect((await look("example-integrator/orchard-packing")).status).toBe(409);
    expect((await look("example-integrator/nothing-here")).status).toBe(400);
  });

  test("a new project of it, whose apps can be changed for new instances", async () => {
    const repository = "https://github.com/example-integrator/harbour-visits";
    const made = await call("POST", "/projects", { framework: "frappe", repository, name: "Harbour Tools" });
    expect(made.status).toBe(201);
    const page = await get<ProjectDetail>("/projects/harbour-tools");
    expect(page.branches_list.map((b) => b.name).sort()).toEqual(["main", "route-map"]);
    const code = { version: "15", apps: page.code!.apps.filter((a) => a.name !== "erpnext") };
    expect(await call("PATCH", "/projects/harbour-tools", { code })).toMatchObject({ status: 409, code: "app_needs" });
  });

  test("an existing project: its instance on a branch of the app becomes that branch's", async () => {
    const url = "https://github.com/example-integrator/harbour-visits";
    const apps = [
      { name: "frappe", url: "https://github.com/frappe/frappe", ref: "v16.67.1" },
      { name: "erpnext", url: "https://github.com/frappe/erpnext", ref: "v16.64.0" },
      { name: "harbour_visits", url, ref: "main" },
    ];
    const body = { framework: "frappe", version: "16", apps, new_project: "Harbour Tools", name: "harbour-tools" };
    await run("POST", "/instances", { ...body, stage: "development" });
    const address = (await get<Instance>("/instances/harbour-tools")).url;
    const found = (await look(url, "project=harbour-tools")).data as RepositoryAppInfo;
    expect(found.adopts).toEqual([{ instance: "harbour-tools", branch: "main" }]);
    expect((await call("POST", "/projects/harbour-tools/connect-repository", { repository: url })).status).toBe(200);
    const instance = await get<Instance>("/instances/harbour-tools");
    expect([instance.git.branch, instance.url]).toEqual(["main", address]);
  });
});
