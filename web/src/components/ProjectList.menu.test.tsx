// @vitest-environment jsdom
// The right-click menu of a project: the same actions as the buttons of its card, in the cards and in the list.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance, Project, ProjectListSettings } from "@/api/types";

const session = { permissions: [] as string[], list: undefined as ProjectListSettings | undefined };
vi.mock("@/components/Session", () => ({
  useCan: () => (permission: string) => session.permissions.includes(permission),
  useMe: () => ({ project_list: session.list }),
}));
vi.mock("@/components/Customise", () => ({
  useColumns: (_: string, columns: readonly string[]) => ({ shown: [...columns] }),
}));

import { ProjectCard, ProjectTable, type ProjectRow } from "./ProjectList";

const row = (extra: Partial<Project> = {}): ProjectRow => ({
  project: {
    id: "shop",
    name: "Shop",
    repository: { full_name: "acme/shop", url: "" },
    odoo: { version: "18.0", edition: "community" },
    branches: { total: 1, production: 1, staging: 0, development: 0 },
    instances: { total: 1, by_status: {}, names: ["shop-prod"] },
    attention: [],
    production_branches: ["main"],
    last_deploy: null,
    ...extra,
  } as unknown as Project,
  state: "live",
  production: {
    name: "shop-prod",
    status: "online",
    source: "repository",
    stage: "production",
    git: { branch: "main" },
  } as unknown as Instance,
  address: "https://shop.example.com",
  running: 1,
  paused: 0,
  branches: ["main"],
  addresses: [],
  workspace: null,
  deployedAt: null,
  expired: false,
  members: [],
  pinned: false,
});

beforeEach(() => {
  session.permissions = ["instances.update", "instances.logs", "projects.manage"];
  session.list = undefined;
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = () => {};
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const draw = (what: ReactElement) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{what}</MemoryRouter>
    </QueryClientProvider>,
  );
const card = (r = row()) => draw(<ProjectCard row={r} onTags={() => {}} />);
const list = (r = row()) =>
  draw(<ProjectTable rows={[r]} query="" sort="recent" onSort={() => {}} onTags={() => {}} />);
/** The names in the menu a right click on the project's name opens; null when the browser's own menu stays. */
const menu = () => {
  if (fireEvent.contextMenu(screen.getByText("Shop"), { button: 2 })) return null;
  return screen.getAllByRole("menuitem").map((item) => item.textContent?.trim());
};
const LINKS = ["Open in new tab", "Copy link", "Copy address"];

describe("a right click on a project", () => {
  it("has the actions of the card's buttons, in the cards and in the list", () => {
    card();
    const buttons = [...screen.getByRole("group").querySelectorAll("a, button")];
    const actions = ["Open Odoo", "Deploy", "Logs", "Settings", "Edit tags"];
    expect(buttons).toHaveLength(actions.length);
    expect(menu()).toEqual([...LINKS, ...actions]);
    cleanup();
    list();
    expect(menu()).toEqual([...LINKS, ...actions]);
  });

  it("names the application of a project that is not Odoo", () => {
    session.permissions = ["instances.logs"];
    const other = { odoo: null, framework_name: "ERPNext", kind: "plain", repository: null };
    card(row(other as unknown as Partial<Project>));
    const words = ["Open ERPNext", "Logs", "Edit tags"];
    expect([...screen.getByRole("group").querySelectorAll("a, button")]).toHaveLength(words.length);
    expect(menu()).toEqual([...LINKS, ...words]);
  });

  it("asks before a deploy, as the button does", () => {
    list();
    menu();
    fireEvent.click(screen.getByRole("menuitem", { name: "Deploy" }));
    expect(within(screen.getByRole("dialog")).getByText("Deploy to Shop?")).toBeTruthy();
  });

  it("leaves out what the role does not allow, and every action when the quick actions are off", () => {
    session.permissions = [];
    card(row());
    expect(menu()).toEqual([...LINKS, "Open Odoo", "Edit tags"]);
    cleanup();
    session.list = { pins: true, tags: true, tags_max: 8, people: 4, health: true, quick_actions: false };
    card();
    expect(menu()).toEqual(LINKS);
  });

  it("stays the browser's on a project shut to the person", () => {
    card(row({ shut: { state: "closed", by: "acme", at: 1, reason: "", ask_for_access: true } } as Partial<Project>));
    expect(menu()).toBeNull();
  });
});
