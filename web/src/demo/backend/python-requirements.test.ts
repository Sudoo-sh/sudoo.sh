// The demo's Python requirements: the branch build option (build-options.ts) as the web app reads and changes it, the
// builds' step that installs requirements.txt, and the settings of the Settings page.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { BranchBuildOptions } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session, settings, UPDATE_STEPS } from "./state";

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

beforeAll(() => {
  session.signedIn = true;
});

describe("python requirements", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a branch installs requirements.txt by default and can switch it off", async () => {
    const path = "/projects/acme-retail/branches/loyalty-points/options";
    const read = await call("GET", path);
    expect((read.body.data as BranchBuildOptions).options.python_requirements).toBe(true);
    const put = await call("PUT", path, { python_requirements: false });
    expect(put.status).toBe(200);
    const found = put.body.data as BranchBuildOptions;
    expect(found.options.python_requirements).toBe(false);
    expect(found.sources.python_requirements).toBe("branch");
    expect((await call("PUT", path, { python_requirements: "yes" })).status).toBe(400);
  });

  test("an update installs the code's requirements before the modules are upgraded", () => {
    const at = UPDATE_STEPS.indexOf("Installing Python requirements");
    expect(at).toBeGreaterThan(-1);
    expect(at).toBeLessThan(UPDATE_STEPS.indexOf("Upgrading modules: changed modules"));
  });

  test("the settings are on the Settings page with their defaults", () => {
    const value = (key: string) => settings.find((s) => s.key === key)?.value;
    expect(value("install_python_requirements")).toBe(true);
    expect(value("install_python_requirements_timeout_seconds")).toBe(600);
    expect(value("install_python_requirements_max_mb")).toBe(500);
    expect(value("requirements_protect_system")).toBe(true);
    expect(value("shell_pip_protect_system")).toBe(true);
  });
});
