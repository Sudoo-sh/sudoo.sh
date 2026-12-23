// @vitest-environment jsdom
// The code access check of the create forms: once a repository and a branch are chosen, the New instance page and a
// branch's Create instance dialog ask GET /repositories/access-check, show a problem with its fix and "Check again",
// and keep Create disabled while it lasts, with demo data on or off alike (the check never depends on it). A
// repository that can be read lets Create go.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ProjectBranch, ProjectDetail } from "@/api/types";

const server = vi.hoisted(() => ({ checks: [] as string[], manages: false }));
const PROBLEM = {
  code: "submodule_access",
  message: "server english",
  hint: "server english hint",
  fix: { url: "/github", label: "Open code access" },
  repository: "acme/payroll-private",
  path: "vendor/payroll",
};
vi.mock("@/api/client", async (original) => {
  const real = await original<typeof import("@/api/client")>();
  return {
    ...real,
    api: {
      get: async (path: string) => {
        if (path === "/versions") return [{ version: "18.0", enterprise: false }];
        if (path === "/settings") return [];
        if (path === "/instance-quota") return { instances: 0, own_instances: 0, max_instances: null };
        if (path.startsWith("/instance-plan")) return { name: "acme-main", database: "acme_main" };
        if (path.startsWith("/repositories/branches")) return { branches: ["main"], default: "main" };
        if (path.startsWith("/repositories/access-check")) {
          server.checks.push(path);
          const broken = path.includes("private");
          return { enabled: true, ok: !broken, problems: broken ? [PROBLEM] : [], checked_at: 1 };
        }
        return null;
      },
      page: async () => ({ data: [], meta: {} }),
      post: async () => ({}),
    },
  };
});
vi.mock("@/components/Session", () => ({ useCan: () => () => server.manages }));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: ReactNode }) => <main>{children}</main>,
  PageHead: ({ title }: { title: string }) => <h1>{title}</h1>,
  useCan: () => () => true,
  useMe: () => ({ role: "admin" }),
  usePageTitleParts: () => {},
  useSubCrumb: () => {},
}));
vi.mock("@/components/app/overlay", async (original) => ({
  ...(await original<typeof import("@/components/app/overlay")>()),
  useToast: () => () => {},
}));
vi.mock("@/components/ModulePicker", () => ({
  useModuleChoice: () => ({ request: {}, tooMany: false }),
  ModulePicker: () => null,
}));
vi.mock("@/components/StarterDataRules", () => ({
  useStarterDataChoice: () => ({ field: null, request: {}, decidesDemo: false, blocked: false }),
}));
vi.mock("@/premium/components", () => ({ PremiumSlot: () => null }));

import en from "@/i18n/access-check";
import { NewInstancePage } from "@/pages/NewInstance";
import { CreateDialog } from "./BranchDialogs";

const t = en.en;

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const createButton = (name: RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;
const demoSwitch = (name: RegExp) => screen.getByRole("switch", { name });

afterEach(() => {
  cleanup();
  server.checks = [];
  server.manages = false;
});

describe("the New instance page", () => {
  async function chooseRepository(address: string) {
    wrap(<NewInstancePage />);
    const field = await screen.findByPlaceholderText(/github\.com/i);
    fireEvent.change(field, { target: { value: address } });
  }

  it.each([false, true])("shows a submodule it cannot read and keeps Create disabled (demo data %s)", async (demo) => {
    await chooseRepository("https://github.com/acme/private-addons");
    const problem = await screen.findByTestId("code-access-problem");
    expect(problem.textContent).toContain(t.problems.submoduleAccess("vendor/payroll", "acme/payroll-private"));
    expect(problem.textContent).toContain(t.title);
    expect(screen.getByRole("link", { name: t.openCodeAccess }).getAttribute("href")).toBe("/github");
    if (demo) fireEvent.click(demoSwitch(/Load demo data/));
    expect(demoSwitch(/Load demo data/).getAttribute("aria-checked")).toBe(String(demo));
    expect(createButton(/Create instance/).disabled).toBe(true);
    expect(server.checks.every((path) => !path.includes("refresh"))).toBe(true);
    await act(async () => fireEvent.click(screen.getByRole("button", { name: t.checkAgain })));
    await waitFor(() => expect(server.checks.some((path) => path.endsWith("&refresh=true"))).toBe(true));
    expect(createButton(/Create instance/).disabled).toBe(true);
  });

  it("connects that repository right there, for who manages repository access", async () => {
    server.manages = true;
    await chooseRepository("https://github.com/acme/private-addons");
    await screen.findByTestId("code-access-problem");
    fireEvent.click(screen.getByRole("button", { name: "Connect it" }));
    expect((await screen.findByRole("dialog")).textContent).toContain("acme/payroll-private");
    expect(screen.queryByRole("link", { name: t.openCodeAccess })).toBeNull();
  });

  it("lets Create go once the repository, the branch and its submodules can be read", async () => {
    await chooseRepository("https://github.com/acme/addons");
    await screen.findByTestId("code-access-ok");
    expect(screen.queryByTestId("code-access-problem")).toBeNull();
    await waitFor(() => expect(createButton(/Create instance/).disabled).toBe(false));
  });
});

describe("a branch's Create instance dialog", () => {
  const project = (address: string, demo: boolean) =>
    ({
      id: "acme",
      repository: { full_name: "acme/x", url: address },
      odoo: { version: "18.0", edition: "community" },
      options: { development_demo_data: demo },
      branches_list: [],
    }) as unknown as ProjectDetail;
  const branch = { name: "main", stage: "development", instances: [], odoo_version: null } as unknown as ProjectBranch;

  it.each([false, true])("shows the problem and keeps Create disabled (demo data %s)", async (demo) => {
    wrap(
      <CreateDialog
        project={project("https://github.com/acme/private-addons", demo)}
        branch={branch}
        production={null}
        onClose={() => {}}
        onJob={() => {}}
      />,
    );
    const problem = await screen.findByTestId("code-access-problem");
    expect(problem.textContent).toContain(t.problems.submoduleAccessHint("acme/payroll-private"));
    expect(createButton(/^Create/).disabled).toBe(true);
    fireEvent.click(demoSwitch(/demo data/i));
    expect(createButton(/^Create/).disabled).toBe(true);
  });

  it("lets Create go when everything can be read", async () => {
    wrap(
      <CreateDialog
        project={project("https://github.com/acme/addons", true)}
        branch={branch}
        production={null}
        onClose={() => {}}
        onJob={() => {}}
      />,
    );
    await screen.findByTestId("code-access-ok");
    await waitFor(() => expect(createButton(/^Create/).disabled).toBe(false));
  });
});
