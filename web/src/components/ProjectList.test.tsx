import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { Instance, Project } from "@/api/types";

vi.mock("@/i18n", async () => {
  const projects = (await import("@/i18n/projects")).default;
  return { useT: () => projects.en, words: () => projects.en };
});
vi.mock("@/lib/format", () => ({ ago: () => "2 hours ago", fullDateTime: () => "" }));
vi.mock("@/components/Session", () => ({ useCan: () => () => true }));
vi.mock("@/api/sales", () => ({
  useSales: () => ({ data: { me: { layers: [], specialist: false } } }),
  useOrders: () => ({
    data: {
      orders: [
        { project: "store-one", created_by: "api:store", status: "installed", customer_name: "Nour Trading" },
        { project: "daet-kall", created_by: "omar", status: "pending", customer_name: "Panel order" },
      ],
    },
  }),
}));

import { ProjectCard, searchRows, sortRows, type ProjectRow } from "./ProjectList";

const project = (id: string, name: string, deployed: string | null, extra: Partial<Project> = {}): Project =>
  ({
    id,
    name,
    repository: { full_name: `acme/${id}`, url: "" },
    odoo: { version: id === "old" ? "16.0" : "18.0", edition: "community" },
    branches: { total: 2, production: 1, staging: 0, development: 1 },
    instances: { total: 0, by_status: {}, names: [] },
    attention: [],
    production_branches: ["main"],
    last_deploy: deployed
      ? {
          branch: "main",
          status: "success",
          at: deployed,
          by: "sara",
          commit: { sha: "abc1234def", subject: "Fix", author: "Sara" },
        }
      : null,
    ...extra,
  }) as unknown as Project;

const row = (p: Project, extra: Partial<ProjectRow> = {}): ProjectRow => ({
  project: p,
  state: "live",
  production: null,
  address: `https://${p.id}.example.com`,
  running: 1,
  paused: 0,
  branches: ["main", `feature/${p.id}-work`],
  addresses: [`https://${p.id}.example.com`, `https://staging-${p.id}.example.com`],
  workspace: null,
  deployedAt: p.last_deploy?.at ?? null,
  expired: false,
  ...extra,
});

const rows = [
  row(project("daet-kall", "Daet Kall", "2026-11-29T10:00:00Z")),
  row(project("zahra", "عيادة الزّهراء", "2026-11-30T10:00:00Z"), { state: "failed" }),
  row(project("old", "Old Shop", null), { state: "none", address: null }),
  row(project("store-one", "Store One", "2026-11-28T10:00:00Z"), { workspace: "Nour Trading", state: "paused" }),
];
const names = (found: ProjectRow[]) => found.map((r) => r.project.id);

describe("searching projects", () => {
  it("matches the name, repository, branches, addresses, company and Odoo version, partially", () => {
    expect(names(searchRows(rows, "daet"))).toEqual(["daet-kall"]);
    expect(names(searchRows(rows, "acme/old"))).toEqual(["old"]);
    expect(names(searchRows(rows, "zahra-work"))).toEqual(["zahra"]);
    expect(names(searchRows(rows, "staging-store"))).toEqual(["store-one"]);
    expect(names(searchRows(rows, "nour"))).toEqual(["store-one"]);
    expect(names(searchRows(rows, "16.0"))).toEqual(["old"]);
    expect(names(searchRows(rows, "عياده الزهراء"))).toEqual(["zahra"]);
    expect(searchRows(rows, "")).toHaveLength(4);
  });
});

describe("sorting projects", () => {
  it("puts the most recent deploy first by default, failed first for attention, by name on request", () => {
    expect(names(sortRows(rows, "recent"))).toEqual(["zahra", "daet-kall", "store-one", "old"]);
    expect(names(sortRows(rows, "attention"))).toEqual(["zahra", "store-one", "daet-kall", "old"]);
    expect(names(sortRows(rows, "name"))[0]).toBe("daet-kall");
    const expired = [...rows.slice(0, 3), { ...rows[3]!, expired: true, state: "off" as const }];
    expect(names(sortRows(expired, "attention")).slice(0, 2)).toEqual(["zahra", "store-one"]);
  });
});

describe("a project's card", () => {
  const card = (r: ProjectRow, query = "") =>
    renderToStaticMarkup(
      <MemoryRouter>
        <ProjectCard row={r} query={query} />
      </MemoryRouter>,
    );

  it("shows the name, state, address, last deploy and repository, and marks what the search matched", () => {
    const html = card(rows[0]!, "kall");
    expect(html).toContain("Daet <mark>Kall</mark>");
    expect(html).toContain('data-state="live"');
    expect(html).toContain('href="https://daet-kall.example.com"');
    expect(html).toContain("abc1234");
    expect(html).toContain("2 hours ago");
    expect(html).toContain("acme/daet-<mark>kall</mark>");
    expect(html).toContain('href="/projects/daet-kall"');
  });

  it("says when there is no production branch or deploy yet", () => {
    const html = card(rows[2]!);
    expect(html).toContain("No production branch yet");
    expect(html).toContain("No deploys yet");
    expect(html).toContain("No production");
  });

  it("shows a store Workspace project's customer company instead of its repository", () => {
    const html = card(rows[3]!);
    expect(html).toContain("Workspace");
    expect(html).toContain("Nour Trading");
    expect(html).not.toContain("acme/store-one");
  });

  it("keeps a very long name on one line (truncated by the stylesheet), whole in the page", () => {
    const long = "A very long project name ".repeat(12).trim();
    const html = card(row(project("long", long, null)));
    expect(html).toContain(long);
    expect(html).toMatch(/class="pl-name truncate"/);
  });
});

export type { Instance };
