// @vitest-environment jsdom
// New project (/projects/new): once "Create project" is pressed, the name's check keeps its last answer. Creating
// refreshes the list of projects before the page moves on, and that list then has the new project: the field must not
// say for a moment that its own name is taken. A failed create lets the field check again.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const server = vi.hoisted(() => ({
  projects: [] as { id: string; name: string }[],
  fail: false,
  release: null as null | (() => void),
}));
vi.mock("@/api/client", async (original) => {
  const real = await original<typeof import("@/api/client")>();
  const brandNew = { id: "brand-new", name: "Brand New" };
  return {
    ...real,
    api: {
      get: async (path: string) => {
        if (path === "/versions") return [{ version: "18.0", enterprise: false }];
        if (path.startsWith("/projects/name-check")) {
          const name = new URLSearchParams(path.split("?")[1]).get("name") ?? "";
          return { name, available: name !== "Kept Elsewhere" && !server.projects.some((p) => p.name === name) };
        }
        throw new Error(`unexpected GET ${path}`);
      },
      page: async (path: string) => {
        if (path === "/projects") return { data: [...server.projects], meta: {} };
        throw new Error(`unexpected page ${path}`);
      },
      post: (path: string) => {
        if (path !== "/projects") throw new Error(`unexpected POST ${path}`);
        if (server.fail) return Promise.reject(new real.ApiError(500, "Could not reach GitHub"));
        server.projects.push(brandNew);
        // the page moves on only when the test says so: the refreshed list is seen first
        return new Promise((resolve) => (server.release = () => resolve(brandNew)));
      },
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

import { NewProjectPage } from "./Projects";

const TAKEN = "Another project is already called";

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const seen: string[] = [];
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/projects/new"]}>
        <Routes>
          <Route path="/projects/new" element={<NewProjectPage />} />
          <Route path="/projects/:id" element={<p>Project opened</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  // every text the page shows, as it changes, so a flash between two checks is caught too
  const watcher = new MutationObserver(() => seen.push(document.body.textContent ?? ""));
  watcher.observe(document.body, { subtree: true, childList: true, characterData: true });
  return { ...view, seen, stop: () => watcher.disconnect() };
}

async function fillIn() {
  fireEvent.change(screen.getByPlaceholderText("https://github.com/acme/odoo-addons"), {
    target: { value: "https://github.com/acme/brand-new" },
  });
  const name = screen.getAllByRole("textbox").find((box) => box.getAttribute("maxlength") === "60")!;
  fireEvent.change(name, { target: { value: "Brand New" } });
  await screen.findByText("This name is free.", undefined, { timeout: 3000 });
  const create = screen.getByRole("button", { name: /Create project/ });
  await waitFor(() => expect((create as HTMLButtonElement).disabled).toBe(false));
  return create;
}

afterEach(() => {
  cleanup();
  server.projects = [];
  server.fail = false;
  server.release = null;
});

describe("New project: the name's check after Create project", () => {
  it("never says the new project's own name is taken while the page moves on", async () => {
    const page = renderPage();
    const create = await fillIn();
    fireEvent.click(create);
    // the list of projects is refreshed (it now has "Brand New") before the page moves on
    await waitFor(() => expect(server.release).not.toBeNull());
    await act(async () => {
      server.release!();
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    await screen.findByText("Project opened");
    page.stop();
    expect(page.seen.filter((text) => text.includes(TAKEN))).toEqual([]);
  });

  it("checks the name again when creating fails", async () => {
    server.fail = true;
    renderPage();
    const create = await fillIn();
    fireEvent.click(create);
    await waitFor(() => expect((create as HTMLButtonElement).disabled).toBe(false));
    // the field is no longer held: a name a project the person cannot see has is reported again
    const name = screen.getAllByRole("textbox").find((box) => box.getAttribute("maxlength") === "60")!;
    fireEvent.change(name, { target: { value: "Kept Elsewhere" } });
    await screen.findByText(new RegExp(TAKEN), undefined, { timeout: 3000 });
  });
});
