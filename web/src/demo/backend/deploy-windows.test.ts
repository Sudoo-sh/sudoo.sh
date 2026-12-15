// The demo's deploy windows (deploy-windows.ts, api.ts) through its /api/v1: a project's policy reaches its branches,
// a lock keeps the branches from their own, the state of a closed window, a forced update needs a reason, and a
// schedule can be set and cancelled. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { DeployWindowsBranch, DeployWindowsProject } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { describe as describePolicy } from "./deploy-windows";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; code?: string; detail?: string };

async function call(method: string, path: string, body?: unknown) {
  const [route, search] = path.split("?");
  const found = await answer(method, route!, new URLSearchParams(search ?? ""), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

const NEVER = { timezone: "UTC", windows: [], freezes: [{ start: "2000-01-01", end: "2999-12-31", reason: "Closed" }] };

beforeAll(() => {
  session.signedIn = true;
});

describe("deploy windows in the demo", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a policy follows the clock and freezes win", () => {
    const at = Date.UTC(2026, 11, 15, 12, 0); // a Tuesday
    const nightly = { timezone: "UTC", windows: [{ days: [0, 1, 2, 3, 4, 5, 6], start: "22:00", end: "02:00" }],
      freezes: [] }; // prettier-ignore
    const found = describePolicy(nightly, at);
    expect(found.status).toBe("waiting");
    expect(found.next_opening).toBe("2026-12-15T22:00:00Z");
    expect(describePolicy(nightly, Date.UTC(2026, 11, 16, 1, 0)).open).toBe(true);
    expect(describePolicy(NEVER, at).status).toBe("frozen");
    expect(describePolicy({ timezone: null, windows: [], freezes: [] }, at)).toMatchObject({
      restricted: false,
      open: true,
    });
  });

  test("the project's windows reach its branches, and a lock keeps them", async () => {
    const saved = await call("PUT", "/projects/acme-retail/deploy-windows", { policy: NEVER, locked: true });
    expect(saved.status).toBe(200);
    expect((saved.body.data as DeployWindowsProject).own.locked).toBe(true);
    const branch = (await call("GET", "/projects/acme-retail/branches/main/deploy-windows")).body
      .data as DeployWindowsBranch;
    expect(branch.source).toBe("project");
    expect(branch.status).toBe("frozen");
    expect(branch.bound).toBe("project");
    const refused = await call("PUT", "/projects/acme-retail/branches/main/deploy-windows", { policy: null });
    expect(refused.status).toBe(400);
  });

  test("forcing while closed needs a reason, scheduling can be cancelled", async () => {
    await call("PUT", "/projects/acme-retail/deploy-windows", { policy: NEVER });
    const branches = (await call("GET", "/projects/acme-retail")).body.data as {
      branches_list: { name: string; stage: string; instances: string[] }[];
    };
    const dev = branches.branches_list.find((b) => b.stage === "development" && b.instances.length)!;
    const path = `/projects/acme-retail/branches/${dev.name}/deploy-windows`;
    expect((await call("POST", `${path}/apply`, {})).status).toBe(400);
    expect((await call("POST", `${path}/apply`, { reason: "hotfix" })).status).toBe(202);
    const log = (await call("GET", path)).body.data as DeployWindowsBranch;
    expect(log.log[0]).toMatchObject({ kind: "forced", reason: "hotfix" });
    const later = new Date(Date.now() + 3600_000).toISOString();
    const scheduled = (await call("POST", `${path}/schedule`, { at: later })).body.data as DeployWindowsBranch;
    expect(scheduled.waiting?.scheduled?.at).toBeTruthy();
    const cancelled = (await call("DELETE", `${path}/schedule`)).body.data as DeployWindowsBranch;
    expect(cancelled.waiting).toBeNull();
  });
});
