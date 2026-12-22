// @vitest-environment jsdom
// Coming back from GitHub (/github/app/created and /github/app/installed) while a repository is being connected: from
// the new app straight to choosing the repository, and from there to that repository on Code access.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ posts: [] as string[], super: true, left: [] as string[] }));
vi.mock("@/api/client", async (original) => ({
  ...(await original<typeof import("@/api/client")>()),
  api: {
    post: async (path: string) => {
      state.posts.push(path);
      return { install_url: "https://github.com/apps/panel/installations/new" };
    },
  },
}));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: ReactNode }) => <main>{children}</main>,
  PageHead: () => null,
  useCan: () => (permission: string) => permission !== "settings.manage" || state.super,
}));
vi.mock("@/components/Repositories", () => ({ Repositories: () => null }));

import { away, looksLikeRepository, rememberAway } from "@/lib/connect-repository";
import { GitHubReturnPage } from "./GitHub";

const Where = () => {
  const { pathname, search } = useLocation();
  return <p data-testid="where">{pathname + search}</p>;
};
const come = (address: string) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[address]}>
        <Routes>
          <Route path="/github/app/:step" element={<GitHubReturnPage />} />
          <Route path="/github" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
const at = () => screen.findByTestId("where").then((found) => found.textContent);

beforeEach(() => {
  Object.assign(state, { posts: [], super: true, left: [] });
  localStorage.clear();
  vi.stubGlobal("location", { ...window.location, assign: (url: string) => state.left.push(url) });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("goes from the new app straight to choosing the repository", async () => {
  rememberAway({ repo: "Acme/Shop", tab: false });
  come("/github/app/created?code=good-code&state=s");
  await waitFor(() => expect(state.left).toEqual(["https://github.com/apps/panel/installations/new"]));
  expect(state.posts).toEqual(["/github/app"]);
  expect(away()?.repo).toBe("Acme/Shop"); // still on the way
});

it("then to that repository, which is ready", async () => {
  rememberAway({ repo: "Acme/Shop", tab: false });
  come("/github/app/installed?installation_id=7&setup_action=install");
  expect(await at()).toBe("/github?connect=Acme%2FShop");
  expect(state.posts).toEqual([]); // the repository's own check asks GitHub: the id in the address proves nothing
  expect(away()).toBeNull();
});

it("without one, a super admin's installation is recorded", async () => {
  come("/github/app/installed?installation_id=7&setup_action=install");
  expect(await at()).toBe("/github");
  expect(state.posts).toEqual(["/github/app/installations"]);
});

it("says that a request waits for the organisation's owner", async () => {
  rememberAway({ repo: "Acme/Shop", tab: false });
  come("/github/app/installed?setup_action=request");
  expect(await at()).toBe("/github?connect=Acme%2FShop&asked=1");
});

it("somebody who may not manage the app comes back too, and records nothing", async () => {
  state.super = false;
  rememberAway({ repo: "Acme/Shop", tab: false });
  come("/github/app/installed?installation_id=7");
  expect(await at()).toBe("/github?connect=Acme%2FShop");
  expect(state.posts).toEqual([]);
});

it("in a tab of its own says that it can be closed", async () => {
  rememberAway({ repo: "Acme/Shop", tab: true });
  come("/github/app/installed?installation_id=7");
  expect(await screen.findByText(/close this tab/)).toBeTruthy();
});

it("without a repository on the way returns to Code access, as before", async () => {
  come("/github/app/created?code=good-code&state=s");
  expect(await at()).toBe("/github");
  expect(state.left).toEqual([]);
});

it("knows what may be a repository", () => {
  for (const good of [
    "acme/shop",
    "https://github.com/acme/shop.git",
    "git@github.com:acme/shop",
    " github.com/a/b/tree/x ",
  ])
    expect(looksLikeRepository(good)).toBe(true);
  for (const bad of ["", "acme", "https://gitlab.com/a/b", "gitlab.com/a/b", "https://github.com/acme"])
    expect(looksLikeRepository(bad)).toBe(false);
});
