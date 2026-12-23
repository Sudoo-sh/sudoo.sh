// @vitest-environment jsdom
// The Odoo version of a new instance follows the branch's name.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("@/api/client", async (original) => {
  const real = await original<typeof import("@/api/client")>();
  return {
    ...real,
    api: {
      get: async (path: string) => {
        if (path === "/versions") return ["18.0", "19.0", "20.0"].map((version) => ({ version, enterprise: false }));
        if (path === "/settings") return [];
        if (path === "/instance-quota") return { instances: 0, own_instances: 0, max_instances: null };
        if (path.startsWith("/instance-plan")) return { name: "acme-main", database: "acme_main" };
        if (path.startsWith("/repositories/branches")) return { branches: ["19.0", "main"], default: "19.0" };
        if (path.startsWith("/repositories/access-check"))
          return { enabled: true, ok: true, problems: [], checked_at: 1 };
        return null;
      },
      page: async () => ({ data: [], meta: {} }),
      post: async () => ({}),
    },
  };
});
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

import { NewInstancePage } from "./NewInstance";

afterEach(cleanup);

const chosen = (version: string) => screen.getByRole("radio", { name: version }).getAttribute("aria-checked");

it("starts with the version in the branch's name, until another one is picked", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <NewInstancePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByRole("radio", { name: "20.0" });
  expect(chosen("20.0")).toBe("true"); // no branch yet: the newest

  fireEvent.change(screen.getByPlaceholderText("https://github.com/acme/odoo-addons"), {
    target: { value: "https://github.com/acme/logistic" },
  });
  await waitFor(() => expect(chosen("19.0")).toBe("true"), { timeout: 3000 });

  fireEvent.click(screen.getByRole("radio", { name: "18.0" }));
  expect(chosen("18.0")).toBe("true");
});
