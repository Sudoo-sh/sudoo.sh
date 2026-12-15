// The demo's upgrade rehearsals through its /api/v1, as the Upgrade tab reads them. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Upgrade, UpgradeRehearsal } from "@/api/types";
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
  return { status: found.status, data: ((found.body ?? {}) as { data?: unknown }).data };
}

beforeAll(() => {
  session.signedIn = true;
});

describe("upgrade rehearsals", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a rehearsal starts a job and is listed with its temporary instance", async () => {
    const name = "nile-logistics-upgrade-18";
    const upgrade = (await call("GET", `/instances/${name}/upgrade`)).data as Upgrade;
    expect(upgrade.rehearsal_keep_days).toBe(3);
    expect((await call("GET", `/instances/${name}/upgrade/rehearsals`)).data).toEqual([]);
    const started = await call("POST", `/instances/${name}/upgrade/rehearsals`, {
      target: upgrade.targets[0],
      subscription_code: "M2026-DEMO-1234",
      accept_odoo_terms: true,
    });
    expect(started.status).toBe(202);
    const listed = (await call("GET", `/instances/${name}/upgrade/rehearsals`)).data as UpgradeRehearsal[];
    expect(listed[0]!.state).toBe("running");
    expect(listed[0]!.instance).toContain("rehearsal");
  });
});
