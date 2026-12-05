import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { Instance, Project, ProjectListSettings } from "@/api/types";

vi.mock("@/i18n", async () => {
  const projects = (await import("@/i18n/projects")).default;
  const cards = (await import("@/i18n/project-cards")).default;
  const common = (await import("@/i18n/common")).default;
  const pick = (d: unknown) => (d === cards ? cards.en : d === common ? common.en : projects.en);
  return { useT: pick, words: pick, useLocale: () => "en", getLocale: () => "en" };
});
const session = {
  permissions: new Set<string>(["instances.update", "instances.logs", "projects.manage"]),
  list: undefined as ProjectListSettings | undefined,
};
vi.mock("@/components/Session", () => ({
  useCan: () => (permission: string) => session.permissions.has(permission),
  useMe: () => ({ project_list: session.list }),
}));
vi.mock("@/lib/format", () => ({ ago: () => "2 hours ago", fullDateTime: () => "" }));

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
  members: [],
  pinned: !!p.pinned,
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

  it("puts a project shut to the person last, whatever the sort and even when pinned", () => {
    const shut = { state: "closed", by: "client", reason: "" } as unknown as ProjectRow["project"]["shut"];
    const withShut = rows.map((r) =>
      r.project.id === "zahra" ? { ...r, pinned: true, project: { ...r.project, shut } } : r,
    );
    for (const sort of ["recent", "attention", "name"] as const) {
      expect(names(sortRows(withShut, sort, true)).at(-1)).toBe("zahra");
    }
  });
});

describe("a project's card", () => {
  const card = (r: ProjectRow, query = "") =>
    renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ProjectCard row={r} query={query} />
        </MemoryRouter>
      </QueryClientProvider>,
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

describe("pins, tags, people, health and quick actions", () => {
  const production = {
    name: "daet-prod",
    status: "online",
    source: "repository",
    stage: "production",
    git: { branch: "main", branch_deleted_on_github: false },
    update_failure: null,
    gateway_error: null,
    drift: null,
    expires_at: null,
  } as unknown as Instance;
  const card = (r: ProjectRow) =>
    renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ProjectCard row={r} onTags={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );

  it("puts pinned projects first, each group in the chosen order", () => {
    const pinned = rows.map((r) => (r.project.id === "old" ? { ...r, pinned: true } : r));
    expect(names(sortRows(pinned, "recent", true))).toEqual(["old", "zahra", "daet-kall", "store-one"]);
    expect(names(sortRows(pinned, "recent", false))[0]).toBe("zahra");
  });

  it("finds a project by its tag", () => {
    const tagged = [row(project("t", "Tagged", null, { tags: ["Retail"] })), ...rows];
    expect(names(searchRows(tagged, "retail"))).toEqual(["t"]);
  });

  it("shows the star, the tags, at most the people sent with +N, and the quick actions the role allows", () => {
    const p = project("daet-kall", "Daet Kall", null, {
      pinned: true,
      tags: ["Retail", "Gaza"],
      people: { shown: [{ name: "sara", display_name: "Sara Haddad" }], total: 3 },
    });
    const html = card(row(p, { production }));
    expect(html).toContain('aria-pressed="true"');
    expect(html).toContain("Unpin Daet Kall");
    expect(html).toContain("Retail");
    expect(html).toContain(">SH<");
    expect(html).toContain("+2");
    expect(html).toContain("Open Odoo");
    expect(html).toContain("Deploy");
    expect(html).toContain('href="/i/daet-prod/logs"');
    expect(html).toContain('href="/projects/daet-kall/settings"');
    expect(html).toContain('data-level="green"');
  });

  it("hides the actions a role does not allow, and what the panel turned off", () => {
    session.permissions = new Set();
    const html = card(row(project("daet-kall", "Daet Kall", null, { tags: ["Retail"] }), { production }));
    expect(html).not.toContain("Deploy");
    expect(html).not.toContain("/logs");
    expect(html).not.toContain("/settings");
    session.list = { pins: false, tags: false, tags_max: 0, people: 0, health: false, quick_actions: false };
    const off = card(row(project("daet-kall", "Daet Kall", null, { tags: ["Retail"] }), { production }));
    expect(off).not.toContain("aria-pressed");
    expect(off).not.toContain("Retail");
    expect(off).not.toContain("data-level");
    expect(off).not.toContain("Open Odoo");
    session.list = undefined;
    session.permissions = new Set(["instances.update", "instances.logs", "projects.manage"]);
  });
});

describe("a project shut to the caller", () => {
  const shutProject = project("closed", "Closed one", null, {
    shut: { state: "closed", by: "acme", at: 1, reason: "Payment is overdue", ask_for_access: true },
  });
  const render = () =>
    renderToStaticMarkup(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ProjectCard row={row(shutProject)} />
        </MemoryRouter>
      </QueryClientProvider>,
    );

  it("shows the ribbon in words, the client's reason and Ask for access, and no link inside", () => {
    const html = render();
    expect(html).toContain("Closed by client");
    expect(html).toContain("Payment is overdue");
    expect(html).toContain("Ask for access");
    expect(html).not.toContain("/projects/closed");
    expect(html).not.toContain("acme/closed");
  });
});
