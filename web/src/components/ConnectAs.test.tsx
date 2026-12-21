// Open Odoo on an instance that is asleep (components/ConnectAs.tsx): the new tab wakes it and, once the panel says it
// runs, is sent on to the sign-in link, so the person ends signed in rather than on Odoo's login page.
// Run with `npm test`.
// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance, InstanceStatus } from "@/api/types";

const server = vi.hoisted(() => ({
  statuses: [] as InstanceStatus[],
  get: vi.fn(),
  post: vi.fn(),
  pass: vi.fn(),
  toast: vi.fn(),
}));

vi.mock("@/i18n", () => ({
  useT: (words: { en: unknown }) => words.en,
  words: (words: { en: unknown }) => words.en,
  intlTag: () => "en",
  getLocale: () => "en",
}));
vi.mock("@/api/client", () => ({
  api: { get: server.get, post: server.post },
  errorText: (error: unknown) => String(error),
}));
vi.mock("@/api/access-rules", () => ({ openThroughPass: server.pass }));
vi.mock("./app/overlay", async (original) => ({
  ...(await original<typeof import("./app/overlay")>()),
  useToast: () => server.toast,
}));

import { ConnectButton, WAKE_ASK_MS, WAKE_LIMIT_MS } from "./ConnectAs";

const LINK = {
  url: "https://shop.example.test/__sudoo/connect?token=one",
  expires_at: "2099-01-01T00:00:00Z",
  login: "admin",
};

const instance = (over: Partial<Instance> = {}) =>
  ({
    name: "shop",
    url: "https://shop.example.test",
    stage: "development",
    status: "paused",
    lock: null,
    ...over,
  }) as unknown as Instance;

/** A stand-in for the tab window.open returns: where it was sent, and whether the person closed it. */
const fakeTab = () => ({ closed: false, opener: {} as unknown, location: { href: "" } });

const show = (i: Instance) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ConnectButton instance={i} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

const openOdoo = () => screen.getByRole("link", { name: /Open Odoo/ });
/** Lets the given number of the panel's asks happen. */
const asks = async (n: number) => {
  for (let i = 0; i < n; i++) await act(() => vi.advanceTimersByTimeAsync(WAKE_ASK_MS));
};

beforeEach(() => {
  vi.useFakeTimers();
  server.statuses = [];
  server.get.mockImplementation(async () => instance({ status: server.statuses.shift() ?? "starting" }));
  server.post.mockResolvedValue(LINK);
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  server.get.mockReset();
  server.post.mockReset();
  server.pass.mockReset();
  server.toast.mockReset();
});

describe("Open Odoo on a paused instance", () => {
  it("opens the instance at once, waits until it runs, then signs the same tab in", async () => {
    const tab = fakeTab();
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    server.statuses = ["paused", "starting", "online"];
    show(instance());

    const click = fireEvent.click(openOdoo());

    expect(click).toBe(false); // the link's own navigation is replaced by the tab opened here
    expect(open).toHaveBeenCalledWith("https://shop.example.test", "_blank");
    expect(tab.opener).toBeNull();
    expect(screen.getByRole("button", { name: /Waking up/ })).toBeTruthy();

    await asks(2);
    expect(server.post).not.toHaveBeenCalled(); // not before it runs: signing in needs Odoo
    await asks(1);

    expect(server.get).toHaveBeenCalledWith("/instances/shop");
    expect(server.post).toHaveBeenCalledWith("/instances/shop/connect", { default: true });
    expect(tab.location.href).toBe(LINK.url);
    expect(open).toHaveBeenCalledTimes(1); // no second tab
  });

  it("does the same for a stopped instance", async () => {
    const tab = fakeTab();
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    server.statuses = ["online"];
    show(instance({ status: "stopped" }));

    fireEvent.click(openOdoo());
    await asks(1);

    expect(tab.location.href).toBe(LINK.url);
  });

  it("stops waiting when the person closes the tab", async () => {
    const tab = fakeTab();
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    show(instance());

    fireEvent.click(openOdoo());
    await asks(1);
    tab.closed = true;
    server.statuses = ["online"];
    await asks(3);

    expect(server.post).not.toHaveBeenCalled();
    expect(server.toast).not.toHaveBeenCalled();
    expect(openOdoo()).toBeTruthy(); // the button is back
  });

  it("says so when it does not run in time, and leaves the tab where it is", async () => {
    const tab = fakeTab();
    vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    show(instance());

    fireEvent.click(openOdoo());
    await asks(WAKE_LIMIT_MS / WAKE_ASK_MS + 1);

    expect(server.post).not.toHaveBeenCalled();
    expect(tab.location.href).toBe("");
    expect(server.toast).toHaveBeenCalledWith("error", "Odoo is not running yet", expect.any(String));
  });

  it("lets the link open the address when the browser holds the tab back, then offers the sign-in link", async () => {
    vi.spyOn(window, "open").mockReturnValue(null);
    server.statuses = ["online"];
    show(instance());

    const click = fireEvent.click(openOdoo());
    expect(click).toBe(true); // the link opens the instance as before (and wakes it)
    await asks(1);

    expect(server.post).toHaveBeenCalledWith("/instances/shop/connect", { default: true });
    expect(screen.getByText("Your sign-in link is ready")).toBeTruthy();
  });

  it("opens a production instance through the panel's pass, and signs that tab in", async () => {
    const tab = fakeTab();
    const open = vi.spyOn(window, "open");
    server.pass.mockReturnValue(tab);
    server.statuses = ["online"];
    show(instance({ stage: "production" }));

    fireEvent.click(openOdoo());
    expect(server.pass).toHaveBeenCalledWith("shop", "https://shop.example.test");
    await asks(1);

    expect(server.post).toHaveBeenCalledWith("/instances/shop/connect", { default: true });
    expect(tab.location.href).toBe(LINK.url);
    expect(open).not.toHaveBeenCalled();
  });
});

describe("Open Odoo where a visit does not wake it", () => {
  it.each([
    ["switched off", instance({ status: "switched_off" })],
    ["on a locked branch", instance({ lock: { locked_by: "sam", locked_at: 1, reason: "", allow: [] } })],
  ])("only opens the address when the instance is %s", async (_, shown) => {
    const open = vi.spyOn(window, "open");
    show(shown);

    fireEvent.click(openOdoo());
    await asks(2);

    expect(open).not.toHaveBeenCalled();
    expect(server.get).not.toHaveBeenCalled();
    expect(server.post).not.toHaveBeenCalled();
  });

  it("signs in at once when the instance runs", async () => {
    const tab = fakeTab();
    const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
    show(instance({ status: "online" }));

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: /Open Odoo/ }));
    });

    expect(server.post).toHaveBeenCalledWith("/instances/shop/connect", { default: true });
    expect(open).toHaveBeenCalledWith(LINK.url, "_blank");
    expect(server.get).not.toHaveBeenCalled();
  });
});
