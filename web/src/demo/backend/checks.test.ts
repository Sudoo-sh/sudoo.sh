// The demo's code checks (checks.ts, api.ts) through its /api/v1: a project's Checks card with the server's lock, a
// build's results, and the branch list's badge. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Build, BuildCodeChecks, ProjectCodeChecks, ProjectDetail } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; detail?: string };

async function call(method: string, path: string, body?: unknown) {
  const [route, search] = path.split("?");
  const found = await answer(method, route!, new URLSearchParams(search ?? ""), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

const set = (key: string, value: unknown) => {
  const found = settings.find((s) => s.key === key)!;
  found.value = value as typeof found.value;
};

beforeAll(() => {
  session.signedIn = true;
});

describe("code checks in the demo", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a project's checks follow the server until the project or a stage switches them", async () => {
    const read = (await call("GET", "/projects/acme-retail/checks")).body.data as ProjectCodeChecks;
    expect(read.can_change).toBe(true);
    expect(read.checks.map((c) => c.id).slice(0, 7)).toEqual([
      "formatting",
      "lint",
      "module",
      "frontend",
      "tests",
      "security",
      "repository",
    ]);
    expect(read.checks.find((c) => c.id === "repository")!.stages.development.value).toBe("off");
    const changed = await call("PUT", "/projects/acme-retail/checks", {
      own: { tests: "off" },
      stages: { staging: { tests: "on" } },
      custom: [{ name: "Our rules", command: "true", minutes: 2 }],
    });
    expect(changed.status).toBe(200);
    const data = changed.body.data as ProjectCodeChecks;
    const tests = data.checks.find((c) => c.id === "tests")!;
    expect(tests.stages.development).toMatchObject({ value: "off", source: "project" });
    expect(tests.stages.staging).toMatchObject({ value: "on", source: "stage" });
    expect(data.checks.at(-1)).toMatchObject({ id: "project:our-rules", kind: "custom", level: "project" });
    expect((await call("PUT", "/projects/acme-retail/checks", { own: { nope: "on" } })).status).toBe(400);
  });

  test("a locked check cannot be switched off", async () => {
    set("checks_locked", "security");
    const refused = await call("PUT", "/projects/acme-retail/checks", { own: { security: "off" } });
    expect(refused.status).toBe(400);
    expect(refused.body.detail).toContain("CHECKS_LOCKED");
    const read = (await call("GET", "/projects/acme-retail/checks")).body.data as ProjectCodeChecks;
    expect(read.checks.find((c) => c.id === "security")!.locked).toBe(true);
    set("checks_locked", "");
  });

  test("finished builds carry their checks, and the branch list shows the newest", async () => {
    const project = (await call("GET", "/projects/acme-retail")).body.data as ProjectDetail;
    const branch = project.branches_list.find((b) => b.instances.length)!;
    const history = (await call("GET", `/projects/acme-retail/branches/${branch.name}/history`)).body.data as Build[];
    const build = history.find((e) => e.type === "build" && e.checks)!;
    expect(build.checks!.status).toMatch(/pass|warning/);
    const found = (await call("GET", `/projects/acme-retail/builds/${build.id}/checks`)).body.data as BuildCodeChecks;
    expect(found.status).toBe("done");
    expect(found.summary).toEqual(build.checks);
    expect(found.results.find((r) => r.id === "tests")!.status).toBe("pass");
    expect(branch.checks).not.toBeUndefined();
    set("checks_enabled", false);
    const off = (await call("GET", `/projects/acme-retail/builds/${build.id}/checks`)).body.data as BuildCodeChecks;
    expect(off.status).toBe("none");
    set("checks_enabled", true);
  });
});
