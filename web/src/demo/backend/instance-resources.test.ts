// The demo's resources of one instance (resources.ts) through its /api/v1, as the Resources section of an instance's
// Settings tab uses them: the workers within the administrator's maximum, memory in common units, a preview that
// checks values as they are typed, and the memory a new instance reserves. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Instance, ResourceLimits, ResourcePlan } from "@/api/types";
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
  return {
    status: found.status,
    data: ((found.body ?? {}) as { data?: unknown }).data,
    detail: (found.body as { detail?: string } | undefined)?.detail,
  };
}

async function idle(stage: Instance["stage"]): Promise<string> {
  const list = (await call("GET", "/instances")).data as Instance[];
  return list.find((i) => i.stage === stage && !i.current_job && i.status !== "creating")!.name;
}

async function change(key: string, value: unknown) {
  const role = session.role;
  session.role = "super_admin";
  try {
    expect((await call("PATCH", "/settings", { [key]: value })).status).toBe(200);
  } finally {
    session.role = role;
  }
}

beforeAll(() => {
  session.signedIn = true;
});

describe("an instance's own resources", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("workers above the administrator's maximum are refused, as a project's are", async () => {
    const name = await idle("development");
    const refused = await call("PUT", `/instances/${name}/resources`, { limits: { odoo_workers: 50 } });
    expect(refused.status).toBe(400);
    expect(refused.detail).toContain("at most 8");
    expect((await call("PUT", `/instances/${name}/resources`, { limits: { odoo_workers: 8 } })).status).toBe(202);
  });

  test("memory reads GB, MiB and the other common units in any case, kept in Docker units", async () => {
    const name = await idle("development");
    const answer = await call("PUT", `/instances/${name}/resources`, { limits: { odoo_memory_limit: "2GB" } });
    expect(answer.status).toBe(202);
    const read = (await call("GET", `/instances/${name}/resources`)).data as { own: Partial<ResourceLimits> };
    expect(read.own.odoo_memory_limit).toBe("2g");
    const bad = await call("PUT", `/instances/${name}/resources`, { limits: { odoo_memory_limit: "2 TB" } });
    expect(bad.status).toBe(400);
  });

  test("a preview checks the values as they are typed and changes nothing, production included", async () => {
    const name = await idle("production");
    const before = (await call("GET", `/instances/${name}/resources`)).data as { own: Partial<ResourceLimits> };
    const preview = await call("PUT", `/instances/${name}/resources`, {
      limits: { odoo_workers: 2, odoo_memory_limit: "4gb" },
      preview: true,
    });
    expect(preview.status).toBe(200);
    const found = preview.data as { plan: ResourcePlan; limits: ResourceLimits; warnings: unknown[] };
    expect(found.plan.refusal).toBeNull();
    expect(found.limits.odoo_memory_limit).toBe("4g");
    const after = (await call("GET", `/instances/${name}/resources`)).data as { own: Partial<ResourceLimits> };
    expect(after.own).toEqual(before.own);
    const bad = await call("PUT", `/instances/${name}/resources`, { limits: { odoo_workers: 50 }, preview: true });
    expect(bad.status).toBe(400);
  });

  test("a change the server cannot hold is refused, in the preview too", async () => {
    const name = await idle("production");
    const body = { limits: { odoo_memory_limit: "64g" }, confirm_production: true };
    const preview = await call("PUT", `/instances/${name}/resources`, { ...body, preview: true });
    expect((preview.data as { plan: ResourcePlan }).plan.refusal).toContain("this server can spare");
    expect((await call("PUT", `/instances/${name}/resources`, body)).status).toBe(409);
  });
});

describe("creating an instance", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("is refused when its memory would pass what the server can spare, unless the check is off", async () => {
    await change("development_odoo_memory_limit", "64g");
    try {
      const refused = await call("POST", "/instances", { version: "19.0", edition: "community", name: "too-big" });
      expect(refused.status).toBe(409);
      expect(refused.detail).toContain("this server can spare");
      await change("resources_reservation_check", false);
      const made = await call("POST", "/instances", { version: "19.0", edition: "community", name: "too-big" });
      expect(made.status).toBe(202);
    } finally {
      await change("development_odoo_memory_limit", "0");
      await change("resources_reservation_check", true);
    }
  });
});
