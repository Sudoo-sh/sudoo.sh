// A project of plain Odoo: no repository, so its instances come first and nothing of its page speaks of branches or
// builds; a repository can be given to it. The pages run against the demo backend.

// @vitest-environment jsdom
import { beforeAll, expect, it, vi } from "vitest";
import { Route, Routes } from "react-router";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));

import { api } from "@/api/client";
import { membersOf, projects } from "@/demo/backend/projects";
import { address } from "@/demo/backend/branch-flows";
import { renderPage, startDemo } from "@/test/demo-page";
import { InstancePage } from "./Instance";
import { ProjectPage } from "./Projects";

beforeAll(startDemo);

async function draw(path: string): Promise<HTMLElement> {
  const page = document.createElement("div");
  page.innerHTML = await renderPage(
    path,
    <Routes>
      <Route path="/projects/:id/:tab?" element={<ProjectPage />} />
    </Routes>,
  );
  return page;
}
const plain = () => projects.get("odoo-19-0-community-7c2e")!; // by its id: the demo has other projects without one
const linked = () => [...projects.values()].find((one) => !one.plain && membersOf(one.id).length)!;
const tabs = (page: HTMLElement, id: string) =>
  [...page.querySelectorAll(`a[href^="/projects/${id}"]`)].map((link) => link.textContent?.trim());

it("lists the instances of a project without a repository, and offers a new one and a repository", async () => {
  const { id } = plain();
  const page = await draw(`/projects/${id}`);
  const [one] = membersOf(id);
  const row = page.querySelector("[data-testid=project-instances] li")!;
  expect(row.querySelector(`a[href="/i/${one!.name}"]`)).toBeTruthy();
  expect(row.textContent).toContain(one!.odoo!.version);
  if (one!.url && !one!.expired_at) expect(row.textContent).toContain(new URL(one!.url).host);
  expect(page.querySelector(`a[href="/new?project=${id}"]`)).toBeTruthy();
  expect(page.textContent).toContain("Connect a repository");
  expect(page.textContent).not.toMatch(/git (init|push|remote)/);
  expect(tabs(page, id)[0]).toBe("Instances");
  expect(tabs(page, id)).not.toContain("Builds");
});

it("has no cards about GitHub in its settings", async () => {
  const page = await draw(`/projects/${plain().id}/settings`);
  expect(page.textContent).toContain("Community");
  expect(page.textContent).not.toMatch(/GitHub|pull request|Odoo\.sh/i);
});

it("speaks of no branches in its settings and access, and still shows a lock that is there", async () => {
  const project = plain();
  expect((await draw(`/projects/${project.id}/settings`)).textContent).not.toMatch(/branch/i);
  const access = await draw(`/projects/${project.id}/access`);
  expect(access.textContent).toContain("See instances, their status and history");
  // the one sentence left is about what the premium teams package does in general
  expect(access.textContent!.replace("projects and branches", "")).not.toMatch(/branch|builds|\b1 rights/i);
  project.access.locks["*"] = { locked_by: "sara", locked_at: 0, reason: "Year end", allow: [] };
  try {
    const page = await draw(`/projects/${project.id}/access`);
    expect(page.textContent).toContain("Locked branches");
    expect(page.textContent).toContain("Year end");
  } finally {
    delete project.access.locks["*"];
  }
});

it("still shows a lock of the Open Odoo confirmation that is on, so it can be taken off", async () => {
  const project = plain();
  expect((await draw(`/projects/${project.id}/settings`)).textContent).not.toContain("weaker confirmation");
  const path = `/projects/${project.id}/open-odoo`;
  await api.put(path, { production_confirmation: "passkey_only", production_confirmation_locked: true });
  try {
    expect((await draw(`/projects/${project.id}/settings`)).textContent).toContain("weaker confirmation");
  } finally {
    await api.put(path, { production_confirmation: null, production_confirmation_locked: false });
  }
});

it("keeps branches and builds of a project with a repository", async () => {
  const { id } = linked();
  const page = await draw(`/projects/${id}`);
  expect(tabs(page, id).slice(0, 2)).toEqual(["Branches", "Builds"]);
  expect(page.querySelector("[data-testid=project-instances]")).toBeNull();
  expect((await draw(`/projects/${id}/settings`)).textContent).toContain("Branches on GitHub");
});

it("says nothing of the way back to Odoo.sh on its backups, unlike a project with a repository", async () => {
  expect((await draw(`/projects/${plain().id}/backups`)).textContent).not.toMatch(/Odoo\.sh|branch/i);
  expect((await draw(`/projects/${linked().id}/backups`)).querySelector("[data-testid=odoosh-back]")).toBeTruthy();
});

it("speaks of no branch in the settings of its instance", async () => {
  const [one] = membersOf(plain().id);
  const page = document.createElement("div");
  page.innerHTML = await renderPage(
    `/i/${one!.name}/settings`,
    <Routes>
      <Route path="/i/:name/:tab?" element={<InstancePage />} />
    </Routes>,
  );
  expect(page.textContent).toContain("From the stage or project");
  expect(page.textContent).not.toMatch(/branch/i);
});

it("finds production's address without a branch", () => {
  const project = plain();
  const [one] = membersOf(project.id);
  const stage = one!.stage;
  one!.stage = "production";
  try {
    expect(address(project, true)).toMatchObject({ instance: one!.name });
    expect(address(project, true).address).toBeTruthy();
  } finally {
    one!.stage = stage;
  }
});
