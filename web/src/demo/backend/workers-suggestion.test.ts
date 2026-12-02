// The demo's workers suggestion (resources.ts, as src/sudoo/instances/worker_suggestion.py) through its /api/v1: the
// resources page carries it, and reading it changes nothing. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { InstanceResources } from "@/api/types";
import { answer } from "./api";
import { instances, seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(""), body);
  return { status: found.status, data: ((found.body ?? {}) as { data?: unknown }).data };
}

beforeAll(() => {
  session.signedIn = true;
});

describe("workers suggestion", () => {
  beforeEach(() => seedAll());

  test("the resources page carries a suggestion with its inputs, separate from the effective limits", async () => {
    const name = [...instances.values()].find((i) => i.stage === "production")!.name;
    const { status, data } = await call("GET", `/instances/${name}/resources`);
    const page = data as InstanceResources;
    expect(status).toBe(200);
    const s = page.suggestion!;
    const roomMb = Math.floor(s.inputs.room_bytes / 1024 ** 2);
    expect(s.inputs.reserve_bytes).toBe(1024 ** 3 + Math.floor(s.inputs.total_bytes / 10));
    expect(s.inputs.room_bytes).toBe(
      s.inputs.total_bytes -
        s.inputs.reserve_bytes -
        s.inputs.panel_bytes -
        s.inputs.others_reserved_bytes -
        s.inputs.fixed_bytes,
    );
    expect(s.suggestion).toMatchObject({
      odoo_workers: Math.min(2 * s.inputs.cores, Math.floor(roomMb / 2560)), // memory is the bound on this server
      odoo_limit_memory_soft_mb: 2048,
      odoo_limit_memory_hard_mb: 2560,
      odoo_limit_time_cpu: 600,
      odoo_limit_time_real: 1200,
    });
    expect(s.inputs.cores).toBe(8);
    expect(s.inputs.room_bytes).toBeGreaterThan(0);
    expect(page.limits.odoo_workers).not.toBe(s.suggestion?.odoo_workers); // the effective limits are not the suggestion
  });

  test("reading it, even twice, changes no limit and starts no job", async () => {
    const name = [...instances.values()].find((i) => i.stage === "production")!.name;
    const before = (await call("GET", `/instances/${name}/resources`)).data as InstanceResources;
    await call("GET", `/instances/${name}/resources`);
    const after = (await call("GET", `/instances/${name}/resources`)).data as InstanceResources;
    expect(after.own).toEqual(before.own);
    expect(after.limits).toEqual(before.limits);
    expect(after.pending).toBe(false);
  });
});
