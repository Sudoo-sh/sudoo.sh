// @vitest-environment jsdom
// Projects whose repository is one app (AppProject.tsx): connecting a repository to an ERPNext project, a new project
// of one, and the version and apps of its new instances.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const URL_ = "https://github.com/orchard-foods/orchard-packing";
const server = vi.hoisted(() => ({ sent: [] as { path: string; body: unknown }[], problem: "" }));
const FRAPPE = { name: "frappe", url: "https://github.com/frappe/frappe", ref: "v16.68.0" };
const ERPNEXT = { name: "erpnext", url: "https://github.com/frappe/erpnext", ref: "v16.60.0" };
vi.mock("@/api/client", async (original) => {
  const real = await original<typeof import("@/api/client")>();
  const send = async (path: string, body: unknown) => {
    server.sent.push({ path, body });
    return { id: "orchard" };
  };
  return {
    ...real,
    api: {
      get: async (path: string) => {
        if (path.startsWith("/projects/repository-app")) {
          if (server.problem) throw new real.ApiError(409, server.problem);
          return {
            app: "orchard_packing",
            supports: ["16"],
            requires: ["erpnext"],
            versions: ["16"],
            repository: "orchard-foods/orchard-packing",
            default_branch: "main",
            suggested: { version: "16", apps: [FRAPPE, ERPNEXT] },
            adopts: path.includes("project=") ? [{ instance: "orchard-foods", branch: "main" }] : [],
          };
        }
        if (path.startsWith("/frameworks/frappe/apps"))
          return [FRAPPE, ERPNEXT].map((app) => ({
            name: app.name,
            url: app.url,
            required: app === FRAPPE,
            releases: ["v16.99.0", app.ref],
            problem: null,
          }));
        if (path === "/frameworks") return [];
        if (path.startsWith("/projects/name-check")) return { name: "x", available: true };
        throw new Error(`unexpected GET ${path}`);
      },
      page: async () => ({ data: [], meta: {} }),
      post: send,
      patch: send,
    },
  };
});
vi.mock("@/components/ConnectRepository", () => ({ RepositoryStatus: () => null }));
vi.mock("@/components/RepositoryInput", () => ({
  RepositoryInput: ({ value, onChange }: { value: string; onChange: (v: string) => void }) => (
    <input aria-label="address" value={value} onChange={(e) => onChange(e.target.value)} />
  ),
}));
vi.mock("@/components/app/overlay", async (original) => ({
  ...(await original<typeof import("@/components/app/overlay")>()),
  useToast: () => () => {},
}));

import type { FrameworkInfo, ProjectDetail } from "@/api/types";
import { AppProjectConnect, NewAppProject, ProjectCode, takesRepositoryApp } from "./AppProject";

function show(element: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
}
const type = (value: string) => fireEvent.change(screen.getByLabelText("address"), { target: { value } });
const button = (name: string) => screen.getAllByRole("button", { name }).at(-1) as HTMLButtonElement;

beforeEach(() => {
  server.sent = [];
  server.problem = "";
});
afterEach(cleanup);

describe("connecting a repository to an ERPNext project", () => {
  const project = { id: "orchard", name: "Orchard Foods", framework: "frappe", framework_name: "ERPNext" };

  it("says which app it holds and which instances get a branch, and sends the version and apps", async () => {
    show(<AppProjectConnect project={project} />);
    fireEvent.click(button("Connect a repository"));
    expect(button("Connect").disabled).toBe(true);
    type(URL_);
    expect((await screen.findByTestId("repository-app")).textContent).toContain("orchard_packing");
    expect(document.body.textContent).toContain("orchard-foods · main");
    await waitFor(() => expect(button("Connect").disabled).toBe(false));
    await act(async () => void fireEvent.click(button("Connect")));
    expect(server.sent).toEqual([
      {
        path: "/projects/orchard/connect-repository",
        body: { repository: URL_, version: "16", apps: [FRAPPE, ERPNEXT] },
      },
    ]);
  });

  it("says why a repository cannot be used, and does not send it", async () => {
    server.problem = "This repository is not a Frappe app.";
    show(<AppProjectConnect project={project} />);
    fireEvent.click(button("Connect a repository"));
    type(URL_);
    await screen.findByText(/not a Frappe app/);
    expect(button("Connect").disabled).toBe(true);
  });
});

it("makes a new project of a repository, named after it", async () => {
  const framework = { id: "frappe", name: "ERPNext", versions: ["16"] } as FrameworkInfo;
  show(<NewAppProject framework={framework} />);
  type(URL_);
  await screen.findByTestId("repository-app");
  // an app the own one needs, and Frappe, cannot be left out
  const switches = await screen.findAllByRole("switch");
  expect(switches.every((one) => (one as HTMLButtonElement).disabled)).toBe(true);
  await waitFor(() => expect(button("Create project").disabled).toBe(false));
  await act(async () => void fireEvent.click(button("Create project")));
  expect(server.sent[0]).toEqual({
    path: "/projects",
    body: { framework: "frappe", repository: URL_, name: "Orchard Packing", version: "16", apps: [FRAPPE, ERPNEXT] },
  });
});

it("shows the version and apps of new instances, for reading only without the right to change them", async () => {
  const code = { app: "orchard_packing", supports: ["16"], version: "16", apps: [FRAPPE, ERPNEXT] };
  show(<ProjectCode project={{ id: "orchard", framework: "frappe", code } as ProjectDetail} editable={false} />);
  await screen.findAllByRole("switch");
  expect(screen.getByTestId("project-code").textContent).toContain("v16.60.0");
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
});

it("is for frameworks that take one app as a repository", () => {
  expect(takesRepositoryApp({ capabilities: ["repository_app"] })).toBe(true);
  expect(takesRepositoryApp({ capabilities: ["tests"] })).toBe(false);
  expect(takesRepositoryApp({})).toBe(false);
});
