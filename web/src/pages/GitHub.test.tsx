// @vitest-environment jsdom
// Code access: the GitHub App first, in a short line, then the repositories.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";

const answer = vi.hoisted(() => ({ app: null as unknown }));
vi.mock("@/i18n", async (original) => ({
  ...(await original<typeof import("@/i18n")>()),
  useT: (dictionary: { en: unknown }) => dictionary.en,
}));
vi.mock("@/api/queries", async (original) => ({
  ...(await original<typeof import("@/api/queries")>()),
  useGitHubApp: () => ({ data: { app: answer.app, can_manage: true, trigger_running: true }, isPending: false }),
}));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: ReactNode }) => <main>{children}</main>,
  PageHead: () => null,
  useCan: () => () => true,
}));
vi.mock("@/components/Repositories", () => ({ Repositories: () => <section data-testid="repositories" /> }));
import { GitHubPage } from "./GitHub";

const account = { id: 7, account: "Acme", account_type: "Organization", repository_selection: "all", added: 1 };
const app = {
  name: "Acme panel",
  owner: { login: "Acme", type: "Organization" },
  public: true,
  only_owners: [],
  settings_url: "https://github.com/settings/apps/panel",
  install_url: "https://github.com/apps/panel/installations/new",
  installations: [{ ...account, suspended: false }],
};
const show = (connected: unknown) => {
  answer.app = connected;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <GitHubPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const card = screen.getByTestId("github-app");
  expect(card.compareDocumentPosition(screen.getByTestId("repositories"))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  return card;
};
afterEach(cleanup);

it("connected: one line, with the rest folded", () => {
  const card = show(app);
  expect(card.textContent).toContain("Connected");
  expect(card.textContent).toContain("installed on 1 account");
  expect(card.querySelector("details")!.open).toBe(false);
});

it("connected, but an account stopped it: that is shown at once", () => {
  const card = show({ ...app, installations: [{ ...account, suspended: true }] });
  expect(card.querySelector("details")!.open).toBe(true);
});

it("not connected: says that it is optional", () => {
  const card = show(null);
  expect(card.textContent).toContain("Optional.");
  expect(card.textContent).toContain("Deploy keys work without it.");
  expect(screen.getByRole("button", { name: "Connect GitHub" }).className).not.toMatch(/bg-primary/);
});
