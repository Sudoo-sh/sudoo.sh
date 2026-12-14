// The demo's projects allowed as submodules and modules of submodules (projects.ts, build-options.ts, api.ts), as
// the web app reads them, and the seeded failed job of a submodule that is another project's repository.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { BranchBuildOptions, Job, ProjectDetail } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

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

describe("submodules of other projects", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a project lists the projects allowed as its submodules", async () => {
    const put = await call("PUT", "/projects/acme-retail/submodule-projects", { projects: ["nile-logistics"] });
    expect(put.status).toBe(200);
    const project = put.body.data as ProjectDetail;
    expect(project.submodule_projects).toEqual([
      { id: "nile-logistics", name: "Nile Logistics", repository: "example-integrator/nile-logistics", hidden: false },
    ]);
    expect((await call("PUT", "/projects/acme-retail/submodule-projects", { projects: ["acme-retail"] })).status).toBe(
      400,
    );
    expect((await call("PUT", "/projects/acme-retail/submodule-projects", { projects: ["nope"] })).status).toBe(404);
    expect((await call("PUT", "/projects/acme-retail/submodule-projects", { projects: "x" })).status).toBe(400);
  });

  test("the modules of submodules follow branch, project and panel", async () => {
    const patch = await call("PATCH", "/projects/acme-retail", {
      options: { submodule_modules: "chosen", submodule_paths: "vendor/nile_shared, oca/web" },
    });
    expect(patch.status).toBe(200);
    expect((patch.body.data as ProjectDetail).options.submodule_paths).toBe("vendor/nile_shared,oca/web");
    const bad = await call("PATCH", "/projects/acme-retail", { options: { submodule_paths: "../x" } });
    expect(bad.status).toBe(400);
    const path = "/projects/acme-retail/branches/loyalty-points/options";
    const branch = await call("PUT", path, { submodule_modules: "all" });
    expect(branch.status).toBe(200);
    const found = branch.body.data as BranchBuildOptions;
    expect(found.options.submodule_modules).toBe("all");
    expect(found.project_defaults.submodule_modules).toBe("chosen");
    expect((await call("PUT", path, { submodule_modules: "chosen", submodule_paths: "" })).status).toBe(400);
  });

  test("the failed download names the submodule and the project where it can be allowed", async () => {
    const { body } = await call("GET", "/jobs?instance=acme-retail-loyalty-points");
    const jobs = (body.data as Job[]) ?? [];
    const failed = jobs.find((j) => j.failure?.submodule);
    expect(failed?.failure?.submodule?.code).toBe("other_project");
    expect(failed?.failure?.submodule?.home).toBe("acme-retail");
    expect(failed?.failure?.reason).toContain("vendor/nile_shared");
  });
});
