// The demo's Create branch (api.ts): what the New branch dialog reads and what pressing the button does, with the
// GitHub App's access different per sample project. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { BranchCreateAccess, BranchCreated, ProjectDetail } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(""), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string };
  return { status: found.status, data: json.data, detail: json.detail };
}

beforeAll(() => {
  session.signedIn = true;
});

describe("create branch", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("the access is read per project: write, read-only, not in the installation", async () => {
    const write = (await call("GET", "/projects/acme-retail/branches/create-access")).data as BranchCreateAccess;
    expect(write).toMatchObject({ available: true, state: "write", stages: ["staging", "development"] });
    const readOnly = (await call("GET", "/projects/nile-logistics/branches/create-access")).data as BranchCreateAccess;
    expect(readOnly).toMatchObject({ available: false, state: "read_only" });
    const outside = (await call("GET", "/projects/zahra-clinic/branches/create-access")).data as BranchCreateAccess;
    expect(outside).toMatchObject({ available: false, state: "repo_not_in_installation" });
  });

  test("a branch is created for staging or development, shows in the project with its stage", async () => {
    const body = { name: "feature/new-pos", base: "main", stage: "development" };
    const made = await call("POST", "/projects/acme-retail/branches", body);
    expect(made.status).toBe(201);
    expect((made.data as BranchCreated).branch).toBe("feature/new-pos");
    const project = (await call("GET", "/projects/acme-retail")).data as ProjectDetail;
    expect(project.branches_list.find((b) => b.name === "feature/new-pos")?.stage).toBe("development");
    const again = await call("POST", "/projects/acme-retail/branches", body);
    expect(again.status).toBe(409);
    expect(again.detail).toContain("exists already");
  });

  test("production, a tag as the base and a bad name are refused; read-only access is refused plainly", async () => {
    const base = { name: "x1", base: "main" };
    expect((await call("POST", "/projects/acme-retail/branches", { ...base, stage: "production" })).status).toBe(400);
    expect(
      (await call("POST", "/projects/acme-retail/branches", { name: "x2", base: "v1.0", stage: "staging" })).status,
    ).toBe(400);
    expect(
      (await call("POST", "/projects/acme-retail/branches", { name: "a..b", base: "main", stage: "staging" })).status,
    ).toBe(400);
    const lost = await call("POST", "/projects/nile-logistics/branches", { ...base, stage: "staging" });
    expect(lost.status).toBe(409);
    expect(lost.detail).toContain("no longer has write access");
  });

  test("a development and a staging branch start their instance with the project's defaults", async () => {
    const dev = (
      await call("POST", "/projects/acme-retail/branches", { name: "d-1", base: "main", stage: "development" })
    ).data as BranchCreated;
    expect(dev.instance).toBeTruthy();
    expect(dev.instance_retry).toBe(false);
    const stg = (await call("POST", "/projects/acme-retail/branches", { name: "s-1", base: "main", stage: "staging" }))
      .data as BranchCreated;
    expect(stg.instance).toBeTruthy();
    expect(stg.instance_note).toMatch(/neutralised copy of production|empty database/);
  });

  test("development_only and false leave staging, or both, without an instance; a project can choose its own", async () => {
    const set = async (value: string) =>
      call("PATCH", "/projects/acme-retail", { options: { branch_create_start_instance: value } });
    await set("development_only");
    const stg = (await call("POST", "/projects/acme-retail/branches", { name: "s-2", base: "main", stage: "staging" }))
      .data as BranchCreated;
    expect(stg.instance).toBeNull();
    expect(stg.instance_note).toContain("does not start an instance");
    const dev = (
      await call("POST", "/projects/acme-retail/branches", { name: "d-2", base: "main", stage: "development" })
    ).data as BranchCreated;
    expect(dev.instance).toBeTruthy();
    await set("false");
    const none = (
      await call("POST", "/projects/acme-retail/branches", { name: "d-3", base: "main", stage: "development" })
    ).data as BranchCreated;
    expect(none.instance).toBeNull();
  });
});
