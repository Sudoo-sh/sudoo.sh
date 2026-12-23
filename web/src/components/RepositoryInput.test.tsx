// @vitest-environment jsdom
// The field that asks for a repository: the connected ones below it, and connecting another without leaving the form.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { GitHubRepository } from "@/api/types";

const state = {
  list: [] as GitHubRepository[],
  meta: {} as Record<string, unknown>,
  manage: true,
  asked: [] as string[],
};
type Dialog = { repository?: string; onReadable: (name: string) => void; onClose: () => void };
const dialog = { props: null as Dialog | null };
vi.mock("@/i18n", () => ({ useT: (words: { en: unknown }) => words.en }));
vi.mock("@/lib/debounced", () => ({ useDebounced: (value: unknown) => value }));
vi.mock("@/components/Session", () => ({ useCan: () => () => state.manage }));
vi.mock("@/components/ConnectRepository", () => ({
  ConnectRepository: (props: Dialog) => {
    dialog.props = props;
    return <div role="dialog">{props.repository ?? "another"}</div>;
  },
}));
vi.mock("@/api/client", () => ({
  api: {
    page: (path: string) => {
      state.asked.push(path);
      return Promise.resolve({ data: state.list, meta: state.meta });
    },
  },
}));

import { RepositoryInput, type Picked } from "./RepositoryInput";

const repository = (full_name: string, more: Partial<GitHubRepository> = {}): GitHubRepository => ({
  full_name,
  url: `https://github.com/${full_name}`,
  private: null,
  default_branch: null,
  description: "",
  pushed_at: null,
  account: "acme",
  connected_by: "deploy-key",
  status: "connected",
  can_connect: true,
  project: null,
  ...more,
});
const picked: Picked[] = [];
const connected = vi.fn();
function Form() {
  const [value, setValue] = useState("");
  return (
    <RepositoryInput
      value={value}
      onChange={setValue}
      onPick={(found) => {
        picked.push({ url: found.url, default_branch: found.default_branch });
        setValue(found.url);
      }}
      onConnected={connected}
    />
  );
}
const settled = () => act(() => new Promise((done) => setTimeout(done, 20)));
const show = async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Form />
    </QueryClientProvider>,
  );
  await settled();
};
const field = () => screen.getByRole<HTMLInputElement>("textbox");
const button = (name: RegExp) => screen.getByRole("button", { name });

beforeEach(() => {
  Object.assign(state, { list: [], meta: { connected: false, complete: true }, manage: true, asked: [] });
  picked.length = 0;
  dialog.props = null;
  connected.mockClear();
});
afterEach(cleanup);

it("lists repositories with a key and of the app, also without an app, and says who uses them", async () => {
  state.list = [
    repository("acme/shop", { project: { id: "p", name: "Shop" } }),
    repository("acme/web", { connected_by: "github-app", default_branch: "main" }),
  ];
  await show();
  expect(button(/acme\/shop/).textContent).toMatch(/Connected with a deploy key · used by .?Shop/);
  expect(button(/acme\/web/).textContent).toContain("Connected with GitHub");
  fireEvent.click(button(/acme\/shop/));
  expect(picked).toEqual([{ url: "https://github.com/acme/shop", default_branch: null }]);
  expect(screen.queryByRole("list")).toBeNull();
});

it("opens Finish setup for one that is not finished, and picks it when its code can be read", async () => {
  state.list = [repository("acme/half", { status: "unfinished" })];
  await show();
  expect(button(/acme\/half/).textContent).toContain("Not finished");
  fireEvent.click(button(/acme\/half/));
  expect(screen.getByRole("dialog").textContent).toBe("acme/half");
  expect(picked).toEqual([]);
  act(() => dialog.props!.onReadable("acme/half"));
  act(() => dialog.props!.onClose());
  expect(picked).toEqual([{ url: "https://github.com/acme/half", default_branch: null }]);
  expect(connected).toHaveBeenCalledOnce();
});

it("connects another repository, which is then picked by itself; closing without connecting picks nothing", async () => {
  state.list = [repository("acme/shop")];
  await show();
  fireEvent.click(button(/Connect another repository/));
  expect(screen.getByRole("dialog").textContent).toBe("another");
  act(() => dialog.props!.onClose());
  expect(picked).toEqual([]);
  act(() => field().blur());
  act(() => field().focus());
  fireEvent.click(button(/Connect another repository/));
  act(() => dialog.props!.onReadable("Acme/New"));
  act(() => dialog.props!.onClose());
  expect(field().value).toBe("https://github.com/Acme/New");
});

it("offers no connecting to who may not", async () => {
  state.manage = false;
  state.list = [repository("acme/half", { status: "unfinished", can_connect: false })];
  await show();
  expect(screen.queryByRole("button", { name: /Connect another/ })).toBeNull();
  fireEvent.click(button(/acme\/half/));
  expect(picked).toHaveLength(1);
});

it("searches what is typed, keeps an address as it is, and says when GitHub has not answered", async () => {
  state.meta = { connected: true, complete: false };
  await show();
  expect(screen.getByRole("status").textContent).toContain("GitHub has not answered yet");
  fireEvent.change(field(), { target: { value: "shop" } });
  await settled();
  expect(state.asked.at(-1)).toBe("/github/repositories?q=shop");
  fireEvent.change(field(), { target: { value: "https://github.com/acme/typed" } });
  expect(screen.queryByRole("button")).toBeNull();
  expect(field().value).toBe("https://github.com/acme/typed");
});

it("is reached with the arrow keys", async () => {
  state.list = [repository("acme/shop")];
  await show();
  fireEvent.keyDown(field(), { key: "ArrowDown" });
  expect(document.activeElement).toBe(button(/acme\/shop/));
  fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
  expect(document.activeElement).toBe(button(/Connect another/));
});
