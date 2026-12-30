// @vitest-environment jsdom
// Who sees a colour plugin: nobody while none shows, everyone who did not turn it off, and only those who turned it on
// where COLOUR_PLUGINS_DEFAULT is off; and the switch in My account.

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { keys } from "@/api/queries";
import type { Session } from "@/api/types";
import evening from "@/demo/backend/colours/evening-glow.json";
import type { Colours } from "@/lib/colours";
import { PREFERENCES_KEY } from "@/lib/preferences";
import { ToastProvider } from "./app/overlay";
import { ColoursCard, PanelColours } from "./Colours";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

const SHOWING = { showing: { id: "x", colours: evening as Colours, dark: 100, light: 100 }, default: true };
let root: Root | null = null;
let host: HTMLElement;
const sent: unknown[] = [];

beforeEach(() => {
  sent.length = 0;
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    sent.push(body);
    return new Response(JSON.stringify({ data: body }), { headers: { "Content-Type": "application/json" } });
  });
});
const leave = () => {
  act(() => root?.unmount());
  root = null;
};
afterEach(() => {
  leave();
  host.remove();
  vi.unstubAllGlobals();
});

async function show(element: React.ReactNode, colours: Session["colours"], preference?: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(keys.session, { colours, brand_color: "#714B67" } as Session);
  client.setQueryData(PREFERENCES_KEY, preference ? { colours: preference } : {});
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root!.render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <ToastProvider>{element}</ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}
const onPage = () => document.documentElement.dataset.colours !== undefined;

describe("the colours on the page", () => {
  it.each([
    ["none shows", { showing: null, default: true }, undefined, false],
    ["a client, or an older panel", null, undefined, false],
    ["one shows", SHOWING, undefined, true],
    ["the person turned it off", SHOWING, "off", false],
    ["off for people who have not chosen", { ...SHOWING, default: false }, undefined, false],
    ["off for those, but this person turned it on", { ...SHOWING, default: false }, "on", true],
  ])("%s", async (_what, colours, preference, seen) => {
    await show(<PanelColours />, colours, preference);
    expect(onPage()).toBe(seen);
  });

  it("go when the person signs out", async () => {
    await show(<PanelColours />, SHOWING);
    leave();
    expect(onPage()).toBe(false);
  });
});

describe("the switch in My account", () => {
  it("is there only while colours show", async () => {
    await show(<ColoursCard />, { showing: null, default: true });
    expect(host.querySelector("section")).toBeNull();
  });

  it("turns them off for this person only", async () => {
    await show(
      <>
        <PanelColours />
        <ColoursCard />
      </>,
      SHOWING,
    );
    expect(host.textContent).toContain("Evening glow");
    const toggle = host.querySelector<HTMLElement>("[role=switch], input[type=checkbox]")!;
    await act(async () => toggle.click());
    expect(sent).toEqual([{ colours: "off" }]);
    expect(onPage()).toBe(false);
  });
});
