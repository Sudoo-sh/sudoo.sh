// @vitest-environment jsdom
// With Odoo switched off for new instances (ODOO_ENABLED), a project of plain Odoo that exists still gets its
// instances: its page opens New instance for it, and only existing projects can be chosen there.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";

const { posted } = vi.hoisted(() => ({ posted: [] as [string, Record<string, unknown>][] }));
const PROJECTS = [
  { id: "p-ours", name: "Ours", kind: "plain", framework: "odoo" },
  { id: "p-books", name: "Books", kind: "plain", framework: "frappe" },
];
vi.mock("@/api/client", async (original) => ({
  ...(await original<typeof import("@/api/client")>()),
  api: {
    get: async (path: string) => {
      if (path === "/versions") return [{ version: "19.0", enterprise: false }];
      if (path === "/settings" || path === "/frameworks") return [];
      if (path === "/instance-quota") return { instances: 0, own_instances: 0, max_instances: null };
      if (path.startsWith("/instance-plan")) return { name: "odoo-19", database: "odoo_19" };
      return null;
    },
    page: async (path: string) => ({ data: path.startsWith("/projects") ? PROJECTS : [], meta: {} }),
    post: async (path: string, body: Record<string, unknown>) => {
      posted.push([path, body]);
      return { instance: "odoo-19" };
    },
  },
}));
vi.mock("@/components/Session", () => ({ useCan: () => () => false }));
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

import words from "@/i18n/new-instance";
import { OdooContext } from "@/lib/odoo";
import { NewInstancePage } from "./NewInstance";

afterEach(cleanup);
const t = words.en;

const open = (path: string) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <OdooContext.Provider value={{ offered: false, shown: true }}>
          <NewInstancePage />
        </OdooContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  );

it("makes an instance in the project it was opened for", async () => {
  open("/new?project=p-ours");
  await waitFor(() => expect(screen.getAllByText("Ours").length).toBeGreaterThan(0));
  expect(screen.queryByText(t.fromRepository)).toBeNull();
  expect(screen.queryByText(t.projectNew)).toBeNull();
  const create = await waitFor(() => {
    const button = screen.getByRole<HTMLButtonElement>("button", { name: t.create });
    expect(button.disabled).toBe(false);
    return button;
  });
  fireEvent.click(create);
  await waitFor(() => expect(posted).toHaveLength(1));
  expect(posted[0]).toEqual(["/instances", expect.objectContaining({ project: "p-ours", version: "19.0" })]);
  expect(posted[0]![1]).not.toHaveProperty("new_project");
});

it.each(["/new", "/new?project=p-books", "/new?project=p-gone"])("offers no Odoo form otherwise: %s", async (path) => {
  open(path);
  await waitFor(() => expect(screen.getByText(t.nothingOffered)).toBeTruthy());
  expect(screen.queryByText(t.create)).toBeNull();
});
