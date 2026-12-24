// A project of plain Odoo: no repository, so its instances come first and nothing of its page speaks of branches or
// builds; a repository can be given to it. The pages run against the demo backend.

// @vitest-environment jsdom
import { beforeAll, expect, it, vi } from "vitest";
import { Route, Routes } from "react-router";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));

import { membersOf, projects } from "@/demo/backend/projects";
import { address } from "@/demo/backend/branch-flows";
import { renderPage, startDemo } from "@/test/demo-page";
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
  expect((await draw(`/projects/${project.id}/settings`)).textContent).not.toMatch(
    /its branches|repository and branches/,
  );
  expect((await draw(`/projects/${project.id}/access`)).textContent).not.toMatch(
    /Locked branches|Branches tab|\b1 rights/,
  );
  project.access.locks["*"] = { locked_by: "sara", locked_at: 0, reason: "Year end", allow: [] };
  try {
    const page = await draw(`/projects/${project.id}/access`);
    expect(page.textContent).toContain("Locked branches");
    expect(page.textContent).toContain("Year end");
  } finally {
    delete project.access.locks["*"];
  }
});

it("keeps branches and builds of a project with a repository", async () => {
  const { id } = linked();
  const page = await draw(`/projects/${id}`);
  expect(tabs(page, id).slice(0, 2)).toEqual(["Branches", "Builds"]);
  expect(page.querySelector("[data-testid=project-instances]")).toBeNull();
  expect((await draw(`/projects/${id}/settings`)).textContent).toContain("Branches on GitHub");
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
