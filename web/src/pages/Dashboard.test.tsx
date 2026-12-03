import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance, Project } from "@/api/types";

// the words read the chosen language from the page when they load: no page here
vi.mock("@/i18n", async () => {
  const dashboard = (await import("@/i18n/dashboard")).default;
  const projects = (await import("@/i18n/projects")).default;
  const cards = (await import("@/i18n/project-cards")).default;
  const common = (await import("@/i18n/common")).default;
  const pick = (d: unknown) =>
    d === projects ? projects.en : d === cards ? cards.en : d === common ? common.en : dashboard.en;
  return { useT: pick, words: pick };
});
vi.mock("@/lib/format", () => ({
  ago: () => "2 hours ago",
  bytes: (n: number) => `${n} B`,
  duration: () => "1 day",
  fullDateTime: () => "",
  ms: (n: number) => `${n} ms`,
  number: (n: number) => String(n),
  percent: (n: number) => `${n}%`,
}));

const data: {
  projects: Project[];
  instances: Instance[] | undefined;
  orders: { status: string }[];
  can: boolean;
  figures: boolean;
} = {
  projects: [],
  instances: [],
  orders: [],
  can: true,
  figures: true,
};
vi.mock("@/api/queries", () => ({
  useProjects: () => ({ data: { projects: data.projects, standalone: [] } }),
  useInstances: () => ({ data: data.instances }),
  useLiveInstances: () => ({ data: data.instances?.filter((i) => !i.expired_at) }),
  useMetrics: () => ({ data: undefined }),
  useFigures: () => data.figures,
  useHistory: () => ({ data: undefined }),
  useSettings: () => ({ data: [] }),
}));
vi.mock("@/api/sales", () => ({
  useSales: () => ({ data: { me: { layers: [], specialist: false } } }),
  useOrders: (enabled: boolean) => ({ data: enabled ? { orders: data.orders } : undefined }),
  useDemoRequests: () => ({ data: undefined }),
}));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: unknown }) => <main>{children as never}</main>,
  PageHead: ({ title, actions, children }: { title: string; actions: unknown; children: unknown }) => (
    <header>
      <h1>{title}</h1>
      {actions as never}
      {children as never}
    </header>
  ),
  useCan: () => (permission: string) => data.can || permission === "instances.view",
  useMe: () => ({ first_name: "Sara", display_name: "Sara Haddad" }),
}));
vi.mock("@/components/Session", () => ({ useCan: () => () => data.can, useMe: () => null }));
vi.mock("@/components/CapacityQueue", () => ({ CapacityQueue: () => null }));
vi.mock("@/components/ExpiringSoon", () => ({ ExpiringSoon: () => null }));
vi.mock("@/components/RecentActivity", () => ({ RecentActivity: () => null }));
vi.mock("@/components/charts/Bars", () => ({ Bars: () => null }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: () => null }));
vi.mock("@/components/charts/Ring", () => ({ Ring: () => null }));
vi.mock("@/components/StatCard", () => ({ StatCard: ({ label }: { label: string }) => <div>{label}</div> }));

import { DashboardPage, productionOf } from "./Dashboard";

const project = (id: string, name: string, names: string[]): Project =>
  ({
    id,
    name,
    repository: { full_name: `acme/${id}`, url: "" },
    odoo: { version: "18.0", edition: "community" },
    branches: { total: 3, production: 1, staging: 1, development: 1 },
    instances: { total: names.length, by_status: {}, names },
    attention: [],
    production_branches: ["main"],
    last_deploy:
      id === "empty"
        ? null
        : {
            branch: "main",
            status: "success",
            at: "2026-11-30T08:05:00Z",
            by: "sara",
            commit: { sha: "abcdef1234567", subject: "Fix the invoice report", author: "Sara" },
          },
  }) as unknown as Project;

const instance = (name: string, extra: Partial<Instance> = {}): Instance =>
  ({
    name,
    status: "online",
    stage: "production",
    url: `https://${name}.example.com`,
    project: { id: "daet-kall", name: "Daet Kall" },
    git: { branch: "main", repository: "acme/daet-kall", branch_deleted_on_github: false, commit: null },
    update_failure: null,
    drift: null,
    expires_at: null,
    ...extra,
  }) as unknown as Instance;

const render = (path = "/") =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <DashboardPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("the Overview page", () => {
  beforeEach(() => {
    data.projects = [project("daet-kall", "Daet Kall", ["dk-main", "dk-dev"]), project("empty", "Empty One", [])];
    data.instances = [
      instance("dk-main"),
      instance("dk-dev", { stage: "development", status: "paused", git: { branch: "dev" } as Instance["git"] }),
    ];
    data.orders = [];
    data.can = true;
    data.figures = true;
  });

  it("does not say 0 instances while the instances are still loading", () => {
    data.instances = undefined;
    const html = render();
    expect(html).not.toContain("of 0 instances");
    expect(html).toContain("…");
    data.instances = [];
    expect(render()).toContain("of 0 instances");
  });

  it("names the page, then counts projects, running and paused instances and what needs attention", () => {
    const html = render();
    expect(html).toMatch(/<h1[^>]*>Overview<\/h1>/);
    expect(html).not.toContain("Good ");
    expect(html).toContain("Projects");
    expect(html).toContain("of 2 instances");
    expect(html).toContain("All clear");
  });

  it("shows each project by its name, the repository under it, its production and last deploy", () => {
    const html = render();
    expect(html).toContain("<bdi>Daet Kall</bdi>");
    expect(html).toContain("acme/daet-kall");
    expect(html).toContain("Live");
    expect(html).toContain("No production branch yet");
    expect(html).toContain("Fix the invoice report");
    expect(html).toContain("abcdef1");
    expect(html).toContain("2 hours ago");
    expect(html).toContain("No deploys yet");
    expect(html).toContain('href="https://dk-main.example.com"'); // the production Odoo, in one click
    expect(html).toContain('href="/projects/daet-kall"');
    expect(html).not.toContain('href="/?filter'); // the former instance list is gone
  });

  it("lists a failed update and the orders waiting, the failure first", () => {
    data.instances![0] = instance("dk-main", {
      update_failure: { message: "x", failed_at: null, rolled_back: true, job: null },
    });
    data.orders = [{ status: "pending" }, { status: "completed" }];
    const html = render();
    expect(html).toContain("The last update failed and was put back");
    expect(html).toContain("1 order waits for approval");
    expect(html.indexOf("dk-main</bdi>")).toBeLessThan(html.indexOf("1 order waits"));
    expect(html).not.toContain("All clear");
  });

  it("offers New project only to those who may create one", () => {
    expect(render()).toContain('href="/projects/new"');
    data.can = false;
    expect(render()).not.toContain('href="/projects/new"');
  });

  it("shows the server's figures only to who may see resource figures", () => {
    expect(render()).toContain('aria-labelledby="ov-server"');
    data.figures = false;
    expect(render()).not.toContain('aria-labelledby="ov-server"');
  });

  it("sends the former instance list's links (?filter=, ?view=) to Projects", () => {
    expect(render("/?filter=expiring")).not.toContain("Your projects at a glance");
    expect(render("/?view=deleted")).not.toContain("Your projects at a glance");
  });
});

describe("productionOf", () => {
  it("takes the worst state of a project's production instances, a failure first", () => {
    expect(productionOf([]).state).toBe("none");
    expect(productionOf([instance("a", { stage: "staging" })]).state).toBe("none");
    expect(productionOf([instance("a", { status: "paused" })]).state).toBe("paused");
    expect(productionOf([instance("a", { status: "paused" }), instance("b")]).state).toBe("live");
    expect(productionOf([instance("a"), instance("b", { status: "unreachable" })]).state).toBe("failed");
    expect(productionOf([instance("a", { status: "busy" })]).state).toBe("updating");
  });
});
