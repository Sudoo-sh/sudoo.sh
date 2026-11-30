import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import type { Project } from "@/api/types";

vi.mock("@/i18n", async () => {
  const projects = (await import("@/i18n/projects")).default;
  const common = (await import("@/i18n/common")).default;
  const pick = (d: unknown) => (d === common ? common.en : projects.en);
  return { useT: pick, words: pick, useLocale: () => "en", getLocale: () => "en" };
});
vi.mock("@/lib/format", () => ({ ago: () => "2 hours ago", fullDateTime: () => "" }));
const project = (id: string, name: string): Project =>
  ({
    id,
    name,
    repository: { full_name: `acme/${id}`, url: "" },
    odoo: { version: "18.0", edition: "community" },
    branches: { total: 1, production: 1, staging: 0, development: 0 },
    instances: { total: 0, by_status: {}, names: [] },
    attention: [],
    production_branches: ["main"],
    last_deploy: null,
  }) as unknown as Project;
const state = { offer: [] as string[], plain: false, may: true };
vi.mock("@/api/queries", () => ({
  keys: {},
  useCall: () => ({ mutate: () => {}, isPending: false }),
  useProjects: () => ({
    data: {
      projects: [
        project("daet-kall", "Daet Kall"),
        project("nile", "Nile Logistics"),
        ...(state.plain ? [{ ...project("lab", "Lab"), kind: "plain", repository: null }] : []),
      ],
      standalone: [],
      sandboxOffer: state.offer,
    },
    isPending: false,
    isError: false,
  }),
  useInstances: () => ({ data: [] }),
  useDeletedInstances: () => ({ data: [] }),
}));
vi.mock("@/api/sales", () => ({ useSales: () => ({ data: undefined }), useOrders: () => ({ data: undefined }) }));
vi.mock("@/components/Session", () => ({ useCan: () => () => true }));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: unknown }) => <main>{children as never}</main>,
  PageHead: ({ title }: { title: string }) => <h1>{title}</h1>,
  useCan: () => () => state.may,
  useSubCrumb: () => {},
}));

import { ProjectsPage } from "./Projects";

const render = (path: string) =>
  renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <ProjectsPage />
    </MemoryRouter>,
  );

describe("no instance is outside a project", () => {
  it("has no 'Without a project' section any more", () => {
    expect(render("/projects")).not.toContain("Without a project");
  });

  it("lists a plain project without a repository, labelled Plain Odoo", () => {
    state.plain = true;
    const html = render("/projects?view=list");
    state.plain = false;
    expect(html).toContain("Lab");
    expect(html).not.toContain("acme/lab");
  });

  it("offers the one-time Sandbox choice to someone who manages projects, once, with a count", () => {
    state.offer = ["a", "b"];
    const html = render("/projects");
    expect(html).toContain("Gather in Sandbox");
    expect(html).toContain("Keep them apart");
    expect(html).toContain("2 instances were");
    state.may = false;
    expect(render("/projects")).not.toContain("Gather in Sandbox");
    state.may = true;
    state.offer = [];
    expect(render("/projects")).not.toContain("Gather in Sandbox");
  });
});

describe("the Projects page's search", () => {
  it("reads the query from the address (?q=), so it can be shared and survives a reload", () => {
    const html = render("/projects?q=kall");
    expect(html).toContain('value="kall"');
    expect(html).toContain("Daet <mark>Kall</mark>");
    expect(html).not.toContain("Nile Logistics");
    expect(html).toContain("1 of 2 projects");
  });

  it("shows every project without a query, and says when nothing matches with a way to clear", () => {
    expect(render("/projects")).toContain("Nile Logistics");
    const none = render("/projects?q=zzz");
    expect(none).toContain("No projects match “zzz”");
    expect(none).toContain("Clear the search");
  });

  it("offers / to focus the search", () => {
    expect(render("/projects")).toContain('aria-keyshortcuts="/"');
  });
});
