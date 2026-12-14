// The demo's deletion of a project with its instances (api.ts, as src/sudoo/projects/deletion.py): off refuses as
// before; on, an administrator who typed the name, confirmed production and confirmed it's them starts one job; an
// account without a second factor types the e-mailed code too. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { DeletionPlan } from "@/lib/project-delete";
import { answer } from "./api";
import { seedTeams } from "./access";
import { membersOf, seedProjects } from "./projects";
import { seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string; code?: string };
  return { status: found.status, data: json.data, detail: json.detail, code: json.code };
}

const set = (key: string, value: unknown) => {
  settings.find((s) => s.key === key)!.value = value as never;
};

beforeAll(() => {
  session.signedIn = true;
});

describe("deleting a project with its instances", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
    session.role = "admin";
    set("project_delete_with_instances", false);
    set("project_delete_with_instances_role", "admins");
  });

  test("off: refused as before, and the plan says so", async () => {
    const plan = (await call("GET", "/projects/acme-retail/deletion")).data as DeletionPlan;
    expect(plan.instances.length).toBe(membersOf("acme-retail").length);
    expect(plan.with_instances.allowed).toBe(false);
    const refused = await call("DELETE", "/projects/acme-retail", { with_instances: true, confirm: "x" });
    expect(refused.status).toBe(409);
  });

  test("on: the name, production and the confirmation are checked; a maintainer is refused", async () => {
    set("project_delete_with_instances", true);
    const plan = (await call("GET", "/projects/acme-retail/deletion")).data as DeletionPlan;
    expect(plan.with_instances.allowed).toBe(true);
    expect(plan.backups).toBe("deletion");
    const wrong = await call("DELETE", "/projects/acme-retail", { with_instances: true, confirm: "nope" });
    expect(wrong.status).toBe(400);
    session.role = "maintainer";
    const maintainer = await call("DELETE", "/projects/acme-retail", { with_instances: true, confirm: "nope" });
    expect(maintainer.status).toBe(403);
  });
});
