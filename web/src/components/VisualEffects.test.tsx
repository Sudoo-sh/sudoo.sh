// @vitest-environment jsdom
// Who sees the effect, and what loads: nothing of it while none shows or the person turned effects off; the person's
// own pause and "off" in the account menu and in My account; still for people who ask for less motion.

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { keys } from "@/api/queries";
import { PREFERENCES_KEY } from "@/lib/preferences";
import type { Session } from "@/api/types";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

const { loaded, drawing } = vi.hoisted(() => ({ loaded: { count: 0 }, drawing: { props: [] as unknown[] } }));
vi.mock("@/visual-effects/VisualEffect", () => {
  loaded.count++;
  return {
    default: (props: unknown) => {
      drawing.props.push(props);
      return <canvas data-testid="effect" />;
    },
  };
});

import { ToastProvider } from "./app/overlay";
import { VisualEffects, VisualEffectsCard } from "./VisualEffects";
import { useEffectSurface, setEffectShowing } from "@/visual-effects/surfaces";

const SHOWING = { showing: { id: "com.sudoo.effects-winter", revision: "1.0.0-100" }, default: true };
let root: Root | null = null;
let host: HTMLElement;
let less = false;
const sent: unknown[] = [];

beforeEach(() => {
  less = false;
  loaded.count = 0;
  drawing.props = [];
  sent.length = 0;
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: less && query.includes("reduced-motion"),
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  vi.stubGlobal("fetch", async (_url: string, init?: RequestInit) => {
    const body = JSON.parse(String(init?.body ?? "{}")) as Record<string, unknown>;
    sent.push(body);
    return new Response(JSON.stringify({ data: body }), { headers: { "Content-Type": "application/json" } });
  });
});
afterEach(() => {
  act(() => root?.unmount());
  root = null;
  host.remove();
  vi.unstubAllGlobals();
});

const PLAYABLE = { showing: { ...SHOWING.showing, play: true }, default: true };

async function show(
  element: React.ReactNode,
  effects: Session["visual_effects"],
  preference?: string,
  playing?: boolean,
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  client.setQueryData(keys.session, { visual_effects: effects } as Session);
  client.setQueryData(PREFERENCES_KEY, {
    ...(preference && { visual_effects: preference }),
    ...(playing !== undefined && { visual_effects_play: playing }),
  });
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
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20));
  });
}
const effect = () => host.querySelector("[data-testid=effect]");

describe("the effect over the page", () => {
  it.each([
    ["none shows", { showing: null, default: true }, undefined],
    ["a client, or an older panel", null, undefined],
    ["the person turned effects off", SHOWING, "off"],
    ["the panel's default is off and the person has not chosen", { ...SHOWING, default: false }, undefined],
  ])("adds nothing to the page and loads nothing: %s", async (_name, effects, preference) => {
    await show(<VisualEffects />, effects, preference);
    expect(effect()).toBeNull();
    expect(loaded.count).toBe(0);
  });

  it("moves for everyone else, and for those who turned it on where the default is off", async () => {
    await show(<VisualEffects />, SHOWING);
    expect(drawing.props.at(-1)).toMatchObject({ still: false });
    act(() => root?.unmount());
    host.remove();
    await show(<VisualEffects />, { ...SHOWING, default: false }, "on");
    expect(effect()).not.toBeNull();
  });

  it("is still when paused", async () => {
    await show(<VisualEffects />, SHOWING, "paused");
    expect(drawing.props.at(-1)).toMatchObject({ still: true });
  });

  it("is still for people who ask their device for less motion", async () => {
    less = true;
    await show(<VisualEffects />, SHOWING, "on");
    expect(drawing.props.at(-1)).toMatchObject({ still: true });
  });
});

describe("My account", () => {
  it("has no card while no effect shows", async () => {
    await show(<VisualEffectsCard />, { showing: null, default: true });
    expect(host.querySelector("section")).toBeNull();
  });

  it("keeps the person's choice on the server", async () => {
    await show(<VisualEffectsCard />, SHOWING);
    const off = [...host.querySelectorAll("button")].find((button) => button.textContent === "Off")!;
    await act(async () => off.click());
    expect(sent).toContainEqual({ visual_effects: "off" });
  });
});

describe("playing with the snow", () => {
  const toggle = () => host.querySelector<HTMLButtonElement>("[role=switch]");

  it("is on where the effect and the panel allow it, until the person switches it off", async () => {
    await show(<VisualEffects />, PLAYABLE);
    expect(drawing.props.at(-1)).toMatchObject({ still: false, play: true });
    act(() => root?.unmount());
    host.remove();
    await show(<VisualEffects />, PLAYABLE, undefined, false);
    expect(drawing.props.at(-1)).toMatchObject({ still: false, play: false });
    act(() => root?.unmount());
    host.remove();
    await show(<VisualEffects />, SHOWING, undefined, true); // not allowed, or an older panel
    expect(drawing.props.at(-1)).toMatchObject({ play: false });
  });

  it("has its own switch in My account, beside the choice of moving", async () => {
    await show(<VisualEffectsCard />, PLAYABLE);
    expect(toggle()!.getAttribute("aria-checked")).toBe("true");
    await act(async () => toggle()!.click());
    expect(sent).toContainEqual({ visual_effects_play: false });
  });

  it("offers no switch where there is nothing to play with, and a disabled one while nothing moves", async () => {
    await show(<VisualEffectsCard />, SHOWING);
    expect(toggle()).toBeNull();
    for (const [preference, reduced] of [
      ["paused", false],
      ["on", true],
    ] as const) {
      act(() => root?.unmount());
      host.remove();
      less = reduced;
      await show(<VisualEffectsCard />, PLAYABLE, preference);
      expect(toggle()!.disabled).toBe(true);
    }
  });
});

describe("a card that offers its edges", () => {
  function Card() {
    return <section {...useEffectSurface("frost")} />;
  }

  it("is marked only while an effect shows", async () => {
    await show(<Card />, SHOWING);
    const card = host.querySelector("section")!;
    expect(card.attributes).toHaveLength(0);
    act(() => setEffectShowing(true));
    expect(card.getAttribute("data-effect-surface")).toBe("frost");
    act(() => setEffectShowing(false));
    expect(card.attributes).toHaveLength(0);
  });
});
