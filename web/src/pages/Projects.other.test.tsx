// A project that does not run Odoo (docs/FRAMEWORKS.md): the list, the cards and the project's own pages say what it
// runs, and the word Odoo is nowhere on them. The pages run against the demo backend, whose projects are answered as
// ERPNext ones.

// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from "vitest";
import { Route, Routes } from "react-router";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import { membersOf, projects } from "@/demo/backend/projects";
import { renderPage, startDemo } from "@/test/demo-page";
import { ProjectPage, ProjectsPage } from "./Projects";

type Facts = Record<string, unknown>;
const UPDATES = {
  choice: "server",
  server_mode: "per_project",
  production_follows_server: false,
  applies: { production: false, staging: false, development: false },
};
const asProject = (project: Facts): Facts => ({
  ...project,
  name: `Books ${String(project.name).replace(/odoo/gi, "x")}`, // a name people gave says nothing
  framework: "frappe",
  framework_name: "ERPNext",
  capabilities: ["mail_catcher"],
  odoo: null,
  // an older panel sends it for every project, whatever it runs
  odoo_updates: UPDATES,
  kind: "plain",
  repository: null,
  last_deploy: null,
  workspace: null,
  tags: [],
  attention: [],
  ...("branches_list" in project
    ? { branches_list: [], plain_instances: (project.instances as { names: string[] }).names }
    : {}),
});
const asInstance = (instance: Facts): Facts => ({
  ...instance,
  odoo: null,
  runtime: { framework: "frappe", name: "ERPNext", version: "16", edition: null, database: null },
  apps: [{ name: "frappe" }, { name: "erpnext" }],
  source: "plain",
  git: { ...(instance.git as Facts), repository: null, branch: null, commit: null },
});

beforeAll(() => {
  startDemo();
  for (const project of projects.values()) project.framework = "frappe"; // what the demo's own answers go by
  const demo = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const reply = await demo(input, init);
    const path = new URL(String(input), "http://panel.test/").pathname.replace("/api/v1", "");
    if (path === "/frameworks") return Response.json({ data: [{ id: "frappe", name: "ERPNext", offered: true }] });
    const change = /^\/projects(\/[^/]+)?$/.test(path) ? asProject : path === "/instances" ? asInstance : null;
    if (!change || !reply.ok) return reply;
    const body = (await reply.json()) as { data: Facts | Facts[] };
    return Response.json({ ...body, data: Array.isArray(body.data) ? body.data.map(change) : change(body.data) });
  });
});

/** What people read or hear on the page at `path`. */
let shown: HTMLElement;
async function read(path: string): Promise<string> {
  const page = document.createElement("div");
  shown = page;
  page.innerHTML = await renderPage(
    path,
    <Routes>
      <Route path="/projects" element={<ProjectsPage />} />
      <Route path="/projects/:id/:tab?" element={<ProjectPage />} />
    </Routes>,
  );
  const named = [...page.querySelectorAll("[aria-label], [title]")].flatMap((e) => [
    e.getAttribute("aria-label"),
    e.getAttribute("title"),
  ]);
  return [page.innerText ?? page.textContent, ...named].filter(Boolean).join(" | ");
}
const odoo = (text: string) => text.match(/.{0,60}odoo.{0,60}/gi) ?? [];

/** The same page as elements. */
async function draw(path: string): Promise<HTMLElement> {
  await read(path);
  return shown;
}

describe("a project of another application", () => {
  // first: the page opens on the tab used last
  it("has its instances first, and nothing of branches, builds or a repository", async () => {
    const id = [...projects.keys()][0]!;
    const page = await draw(`/projects/${id}`);
    const links = [...page.querySelectorAll("a")].map((link) => link.getAttribute("href") ?? "");
    const own = membersOf(id);
    expect(own.length).toBeGreaterThan(1);
    const rows = [...page.querySelectorAll("[data-testid=project-instances] li")].map((row) => row.textContent ?? "");
    expect(rows).toHaveLength(own.length);
    for (const one of own) {
      expect(links).toContain(`/i/${one.name}`);
      expect(rows.find((row) => row.includes(one.name))).toContain("16ERPNext");
    }
    expect(links).toContain(`/new?project=${id}`);
    expect(links).not.toContain(`/projects/${id}/builds`);
    expect(page.textContent).not.toMatch(/git (init|push|remote)|Branches|Connect a repository/);
  });

  it.each(["grid", "list"])("is not called Odoo among the projects: %s", async (view) => {
    const text = await read(`/projects?view=${view}`);
    expect(text).toContain("ERPNext 16");
    expect(odoo(text)).toEqual([]);
  });

  it.each(["", "/settings", "/status", "/backups", "/access"])("is not called Odoo on its own page%s", async (tab) => {
    const id = [...projects.keys()][0]!;
    const text = await read(`/projects/${id}${tab}`);
    expect(text).toContain("ERPNext");
    expect(odoo(text)).toEqual([]);
    if (tab === "/status") {
      expect(text).toContain("Last restore test"); // the health score is there, with what this application can have
      expect(text).not.toMatch(/Code checks|scheduled actions/i);
    }
  });

  it("shows its first tab where a build list was asked for", async () => {
    expect(
      (await draw(`/projects/${[...projects.keys()][0]!}/builds`)).querySelector("[data-testid=project-instances]"),
    ).toBeTruthy();
  });

  it("has no GitHub settings", async () => {
    const text = await read(`/projects/${[...projects.keys()][0]!}/settings`);
    expect(text.match(/.{0,60}(GitHub|pull request).{0,60}/gi) ?? []).toEqual([]);
  });

  it("lists its backups by instance", async () => {
    const id = [...projects.keys()][0]!;
    const page = await draw(`/projects/${id}/backups`);
    const headings = [...page.querySelectorAll("section.card h2 a")].map((link) => link.textContent);
    expect(headings.length).toBeGreaterThan(0);
    expect(membersOf(id).map((one) => one.name)).toEqual(expect.arrayContaining(headings));
  });

  it("lists only the rights that mean something there", async () => {
    const text = await read(`/projects/${[...projects.keys()][0]!}/access`);
    expect(text).toContain("See ERPNext passwords and ports");
    expect(text).toContain("Open the ERPNext shell");
    expect(text).toContain("Read caught e-mails");
    expect(text).not.toMatch(/\(Connect\)|newer|profiler/i);
  });
});
