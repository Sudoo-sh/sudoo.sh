// @vitest-environment jsdom
// "Connect a repository": one question, then only the steps of the way that was chosen. The server is a small stand-in
// that keeps where the repository is; GitHub is never opened.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RepositorySetup } from "@/api/types";

const server = vi.hoisted(() => ({
  calls: [] as string[],
  state: {} as Record<string, unknown>,
  meta: { check_seconds: 5, check_minutes: 15 },
  answers: {} as Record<string, (body: Record<string, unknown>) => unknown>,
}));
const gone = vi.hoisted(() => ({ posted: [] as unknown[][] }));
vi.mock("@/api/client", async (original) => {
  const answer = async (method: string, path: string, body: Record<string, unknown> = {}) => {
    server.calls.push(`${method} ${path} ${JSON.stringify(body)}`);
    const change = server.answers[`${method} ${path}`]?.(body);
    if (change instanceof Error) throw change;
    if (change) server.state = { ...server.state, ...(change as object) };
    return { data: server.state, meta: server.meta };
  };
  return {
    ...(await original<typeof import("@/api/client")>()),
    api: {
      page: (path: string) => answer("GET", path),
      postPage: (path: string, body?: Record<string, unknown>) => answer("POST", path, body),
      post: async (path: string, body: unknown) => {
        server.calls.push(`POST ${path} ${JSON.stringify(body)}`);
        return { action: "https://github.com/x", manifest: { name: "panel" } };
      },
    },
  };
});
vi.mock("@/lib/connect-repository", async (original) => ({
  ...(await original<typeof import("@/lib/connect-repository")>()),
  postToGitHub: (...args: unknown[]) => gone.posted.push(args),
}));
vi.mock("@/components/Session", () => ({ useCan: () => () => true }));
vi.mock("@/i18n", async (original) => ({
  ...(await original<typeof import("@/i18n")>()),
  useT: (dictionary: { en: unknown }) => dictionary.en,
}));

import { away } from "@/lib/connect-repository";
import { ConnectRepository, ConnectRepositoryButton, type ConnectRepositoryProps } from "./ConnectRepository";

const NAME = "Acme/Shop";
const HOME = "/repository-setup/Acme/Shop"; // spelled as its project or key writes it
const messages = {
  repo: "acme/shop",
  name: NAME,
  set_up: false,
  address: null,
  address_changed: false,
  state: "off",
  via: null,
  last_push: null,
  last_refused: null,
  missed: null,
  setup: null,
  connected_by: "public",
  app_tells: false,
  check_minutes: 2,
  page_url: "https://github.com/acme/shop/settings/hooks",
  new_page_url: "https://github.com/acme/shop/settings/hooks/new",
  address_public: true,
} as const;
const app = (action: string, more = {}) => ({
  action,
  url: "https://github.com/settings/installations/7",
  possible: ["ready", "choose", "install", "resume", "create"].includes(action),
  app_owner: "Acme",
  owner_type: null,
  public: true,
  ...more,
});
const start = (more: Partial<Record<keyof RepositorySetup, unknown>> = {}) => {
  server.state = {
    repo: "acme/shop",
    name: NAME,
    way: null,
    step: "choose",
    started: false,
    reading: { ok: false, reason: "private" },
    github: app("choose"),
    instant: false,
    key: null,
    messages,
    ...more,
  };
};
const KEY = { public_key: "ssh-ed25519 AAAAkey sudoo", page_url: "https://github.com/acme/shop/settings/keys/new" };
const made = { ...messages, set_up: true, address: "https://panel.example.com/hooks/push/1", state: "waiting" };

const copied: string[] = [];
const opened: string[] = [];
beforeEach(() => {
  server.calls.length = 0;
  server.answers = {};
  server.meta = { check_seconds: 5, check_minutes: 15 };
  gone.posted.length = 0;
  copied.length = 0;
  opened.length = 0;
  localStorage.clear();
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: async (text: string) => void copied.push(text) },
  });
  window.open = ((url: string) => (
    opened.push(url),
    { opener: window, location: { href: "" }, close: () => {} }
  )) as never;
  window.matchMedia ??= ((query: string) => ({
    matches: false,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as never;
  start();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const show = (props: Partial<ConnectRepositoryProps> = {}) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ConnectRepository repository={NAME} onClose={() => {}} {...props} />
    </QueryClientProvider>,
  );
const press = (name: string | RegExp) => act(async () => void fireEvent.click(screen.getByRole("button", { name })));
const pressIn = (group: string, name: string) =>
  act(
    async () => void fireEvent.click(within(screen.getByRole("group", { name: group })).getByRole("button", { name })),
  );
const posts = () => server.calls.filter((call) => call.startsWith("POST"));

describe("the question", () => {
  it("asks for the address, looks by itself, and recommends GitHub", async () => {
    show({ repository: undefined });
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "https://github.com/Acme/Shop/tree/main" } });
    await waitFor(() => expect(screen.getByText("The panel cannot read this repository yet.")).toBeTruthy());
    expect(posts()).toEqual(['POST /repository-setup {"repo":"https://github.com/Acme/Shop/tree/main"}']);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /Connect with GitHub/ }).checked).toBe(true);
    expect(screen.getByText("recommended")).toBeTruthy();
  });

  it("does not ask the server about something that is no repository", async () => {
    show({ repository: undefined });
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "https://gitlab.com/acme/shop" } });
    await act(() => new Promise((done) => setTimeout(done, 600)));
    expect(server.calls).toEqual([]);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Connect with GitHub" }).disabled).toBe(true);
  });

  it.each([
    ["ask", /by a super admin/],
    ["elsewhere", /cannot reach repositories of other accounts/],
    ["missing", /there is none with this name/],
  ])("says why GitHub cannot be used (%s) and chooses the key", async (action, why) => {
    start({ github: app(action) });
    show();
    expect(await screen.findByText(why)).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /Connect with GitHub/ }).disabled).toBe(true);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /Use a deploy key/ }).checked).toBe(true);
    expect(screen.getByRole("button", { name: "Continue" })).toBeTruthy();
  });

  it("shows a refusal of the server in its place", async () => {
    server.answers["POST /repository-setup"] = () => new Error("not yours");
    show();
    expect((await screen.findByRole("alert")).textContent).toContain("not yours");
  });
});

describe("with GitHub", () => {
  const through = () => {
    server.answers[`POST ${HOME}/way`] = () => ({ way: "github", step: "github", started: true });
  };

  it("opens GitHub in another tab when the page behind must stay, and notices when it is done", async () => {
    through();
    const onReady = vi.fn();
    show({ keepPage: true, onReady });
    await screen.findByText("recommended");
    await press("Connect with GitHub");
    expect(opened).toEqual(["about:blank"]);
    expect(away()).toEqual({ repo: NAME, tab: true });
    expect(screen.getByText(/add .*Acme\/Shop.* to the chosen repositories/)).toBeTruthy();
    server.answers[`GET ${HOME}?check=true`] = () => ({ step: "done", instant: true });
    await press("Check now");
    expect(screen.getByText("Everything is ready")).toBeTruthy();
    expect(onReady).toHaveBeenCalledTimes(1);
  });

  it("the first time creates an app everybody can add, and asks nothing about accounts", async () => {
    start({ github: app("create", { owner_type: "Organization" }) });
    through();
    show();
    expect(await screen.findByText(/press Create, then Install/)).toBeTruthy();
    await press("Connect with GitHub");
    expect(posts().at(-1)).toBe('POST /github/app/manifest {"public":true}');
    expect(gone.posted).toEqual([["https://github.com/x", { name: "panel" }, undefined]]);
  });

  it("shows a link when the browser blocks the new tab", async () => {
    start({ github: app("install", { url: "https://github.com/apps/panel/installations/new" }) });
    through();
    window.open = (() => null) as never;
    show({ keepPage: true });
    await screen.findByText("recommended");
    await press("Connect with GitHub");
    const link = screen.getByRole("link", { name: "Open the page on GitHub" });
    expect(link.getAttribute("href")).toBe("https://github.com/apps/panel/installations/new");
    expect(link.getAttribute("target")).toBe("_blank");
    expect(screen.getByText("Your browser did not open the new tab.")).toBeTruthy();
  });

  it("also when GitHub is to create the app first: the button sends its description", async () => {
    start({ github: app("create") });
    through();
    window.open = (() => null) as never;
    show({ keepPage: true });
    await screen.findByText("recommended");
    await press("Connect with GitHub");
    const form = screen.getByRole("button", { name: "Open the page on GitHub" }).closest("form")!;
    expect([form.method, form.action, form.target]).toEqual(["post", "https://github.com/x", "_blank"]);
    expect(new FormData(form).get("manifest")).toBe('{"name":"panel"}');
    expect(gone.posted).toEqual([]);
  });

  it("says what to do when GitHub offers only a request, or nothing", async () => {
    start({ way: "github", step: "github", started: true, github: app("install") });
    show();
    fireEvent.click(await screen.findByText("Something else on GitHub?"));
    expect(screen.getByText("The button says Request instead of Install.")).toBeTruthy();
    expect(screen.getByText(/does not allow apps/)).toBeTruthy();
  });

  it("says when an owner of the organisation must approve", async () => {
    start({ way: "github", step: "github", started: true });
    show({ asked: true });
    expect(await screen.findByText(/sent your request to an owner/)).toBeTruthy();
  });
});

describe("with a deploy key", () => {
  it("goes from the key to the pushes to ready, by itself", async () => {
    server.answers[`POST ${HOME}/way`] = () => ({ way: "key", step: "key", started: true, key: KEY });
    show();
    fireEvent.click(await screen.findByRole("radio", { name: /Use a deploy key/ }));
    await press("Continue");
    expect(screen.getByText("Step 1 of 2")).toBeTruthy();
    expect(screen.getByText("Allow write access")).toBeTruthy();
    await press("Copy the key and open GitHub");
    expect(copied).toEqual([KEY.public_key]);
    expect(opened).toEqual([KEY.page_url]);
    server.answers[`GET ${HOME}?check=true`] = () => ({ step: "messages", key: null });
    server.answers[`POST ${HOME}/messages`] = () => ({ messages: { ...made, secret: "s3cret-value" } });
    await press("Check now");
    await screen.findByRole("group", { name: "Copy: Secret" });
    expect(document.body.textContent).not.toContain("s3cret-value"); // dots, until the person asks
    await pressIn("Copy: Secret", "Copy");
    expect(copied.at(-1)).toBe("s3cret-value");
    await pressIn("Copy: Secret", "Show the value");
    expect(screen.getByText("s3cret-value")).toBeTruthy();
    expect(screen.getByText("Step 2 of 2")).toBeTruthy();
    expect(document.activeElement?.textContent).toBe("Get new pushes at once");
    expect(screen.getByRole("button", { name: "Do this later" })).toBeTruthy();
    server.answers[`GET ${HOME}`] = () => ({ step: "done", instant: true, messages: { ...made, state: "ready" } });
    await press("Check now");
    expect(screen.getByText("Everything is ready")).toBeTruthy();
  });

  it("shows a link when the browser blocks GitHub's page", async () => {
    start({ way: "key", step: "key", started: true, key: KEY });
    window.open = (() => null) as never;
    show();
    await screen.findByText("Step 1 of 2");
    await press("Copy the key and open GitHub");
    expect(copied).toEqual([KEY.public_key]);
    expect(screen.getByRole("link", { name: "Open the page on GitHub" }).getAttribute("href")).toBe(KEY.page_url);
  });

  it("never puts the secret in the steps for a colleague", async () => {
    start({ way: "key", step: "messages", started: true });
    server.answers[`POST ${HOME}/messages`] = () => ({ messages: { ...made, secret: "s3cret-value" } });
    show();
    await screen.findByRole("group", { name: "Copy: Secret" });
    await press("Send these steps to a colleague");
    expect(copied[0]).toContain(made.address);
    expect(copied[0]).not.toContain("s3cret-value");
  });

  it("offers a new secret when it goes on after the page was closed", async () => {
    start({ way: "key", step: "messages", started: true, messages: made });
    server.answers[`POST ${HOME}/messages`] = () => ({ messages: { ...made, secret: "another" } });
    show();
    await screen.findByText(/shown once/);
    expect(posts()).toHaveLength(1); // nothing is made without asking
    await press("Make a new secret");
    expect(posts().at(-1)).toBe(`POST ${HOME}/messages {"new_secret":true}`);
    await pressIn("Copy: Secret", "Copy");
    expect(copied).toEqual(["another"]);
  });

  it("says when the key was added to another repository, and makes a new one", async () => {
    start({ way: "key", step: "key", started: true, key: KEY, reading: { ok: false, reason: "key_elsewhere" } });
    server.answers[`POST ${HOME}/key`] = () => ({ key: { ...KEY, public_key: "ssh-ed25519 SECOND" }, reading: null });
    show();
    expect(await screen.findByText(/but for another repository/)).toBeTruthy();
    fireEvent.click(screen.getByText("Something else on GitHub?"));
    await press("Make a new key");
    await pressIn("Copy: Key", "Copy");
    expect(copied).toEqual(["ssh-ed25519 SECOND"]);
    expect(screen.queryByText(/but for another repository/)).toBeNull();
  });
});

it("changing the way offers the other one and keeps what works", async () => {
  start({ way: "github", step: "done", started: true, github: app("ready"), instant: true });
  show({ change: true });
  expect(await screen.findByText("used now")).toBeTruthy();
  expect(screen.getByRole<HTMLInputElement>("radio", { name: /Use a deploy key/ }).checked).toBe(true);
  expect(screen.getByText(/keeps working as it is/)).toBeTruthy();
});

it("a new secret is made at once, and is ready only when GitHub used it", async () => {
  start({ way: "key", step: "done", messages: { ...made, state: "working", via: "repository" } });
  server.answers[`POST ${HOME}/messages`] = () => ({
    step: "messages",
    started: true,
    messages: { ...made, secret: "renewed" },
  });
  show({ renew: true });
  await screen.findByRole("group", { name: "Copy: Secret" });
  expect(posts().at(-1)).toBe(`POST ${HOME}/messages {"new_secret":true}`);
  expect(screen.getByText("Update webhook")).toBeTruthy();
});

it("from another page: ready stays on the screen, and the page is told when the dialog closes", async () => {
  start({ way: "github", step: "github", started: true });
  const onReady = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ConnectRepositoryButton repository={NAME} onReady={onReady} />
    </QueryClientProvider>,
  );
  await press("Connect it");
  server.answers[`GET ${HOME}?check=true`] = () => ({ step: "done", instant: true });
  await waitFor(() => expect(screen.getByRole("button", { name: "Check now" })).toBeTruthy());
  await press("Check now");
  expect(screen.getByText("Everything is ready")).toBeTruthy();
  expect(onReady).not.toHaveBeenCalled();
  await press("Done");
  expect(onReady).toHaveBeenCalledTimes(1);
});
