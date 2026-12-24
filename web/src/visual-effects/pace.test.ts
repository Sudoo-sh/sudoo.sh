// @vitest-environment jsdom
// A browser that gets too few frames: the effect takes one step down after two slow counts of five seconds, looks
// whether that helped, and takes the step back when it did not. What else keeps a browser busy never counts.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import autumn from "@/demo/backend/effects/autumn.json";
import winter from "@/demo/backend/effects/winter.json";
import { placed, stubCanvas } from "@/test/canvas";
import { createEngine, type Engine, type EngineOptions } from "./engine";
import { SURFACE } from "./surfaces";
import type { Effect } from "./types";

let root: HTMLElement;
let engine: Engine | null = null;
let hidden = false;
let ready: DocumentReadyState = "complete";
/** milliseconds from one frame to the next, as this browser manages it now */
let gap: () => number;
const onSlow = vi.fn();

const run = (ms: number) => vi.advanceTimersByTime(ms);
const things = () => engine!.stats().particles;
const start = (over: Partial<EngineOptions> = {}) => {
  engine = createEngine({
    canvas: document.querySelector("canvas")!,
    root,
    view: () => ({ x: 0, y: 0, w: 1200, h: 800 }),
    effect: autumn as Effect,
    strength: 100,
    limits: { particles: 220, frame_ms: 1000, min_fps: 30 },
    theme: () => "dark",
    mode: "on",
    onSlow,
    ...over,
  });
  run(1000);
};
/** Every 300 ms for `ms`: `what`, as somebody at work does it. */
const during = (ms: number, what: () => void) => {
  for (let at = 0; at < ms; at += 300) {
    what();
    run(300);
  }
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
  vi.stubGlobal("requestAnimationFrame", (frame: FrameRequestCallback) =>
    window.setTimeout(() => frame(performance.now()), gap()),
  );
  vi.stubGlobal("cancelAnimationFrame", (id: number) => window.clearTimeout(id));
  stubCanvas();
  hidden = false;
  ready = "complete";
  gap = () => 50; // 20 frames a second, whatever the effect does
  onSlow.mockClear();
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  vi.spyOn(document, "readyState", "get").mockImplementation(() => ready);
  document.elementFromPoint = () => root;
  document.body.innerHTML = `<div class="main"><section ${SURFACE}="frost"></section><canvas data-effect-canvas></canvas></div>`;
  root = document.querySelector<HTMLElement>(".main")!;
  placed(root, 0, 0, 1200, 800);
  placed(root.querySelector("section")!, 100, 300, 800, 120);
});
afterEach(() => {
  engine?.destroy();
  engine = null;
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("a page that gets too few frames", () => {
  it("keeps a step that helped, and stays there once it is fast enough", () => {
    start();
    const all = things();
    gap = () => (things() < all ? 25 : 50); // fewer things: 40 frames a second
    run(8000);
    expect(things()).toBe(all); // one slow count is not enough
    run(4000);
    const fewer = things();
    expect(fewer).toBeLessThan(all);
    run(60_000);
    expect(things()).toBe(fewer);
    expect(onSlow).not.toHaveBeenCalled();
  });

  it("goes on step by step while each one helps, in the end still, and says so", () => {
    start();
    const all = things();
    gap = () => 50 + 100 * (things() / all); // better with each step, never good enough
    run(60_000);
    expect(onSlow).toHaveBeenCalledOnce();
    expect(engine!.stats().running).toBe(false);
  });

  it("takes a step back that did not help, and tries nothing for five minutes", () => {
    start();
    const all = things();
    run(11_000);
    expect(things()).toBeLessThan(all);
    run(6000);
    expect(things()).toBe(all);
    during(285_000, () => expect(things()).toBe(all));
    let least = all;
    during(30_000, () => (least = Math.min(least, things())));
    expect(least).toBeLessThan(all);
    expect(onSlow).not.toHaveBeenCalled();
  });

  it("leaves a browser alone that is fast enough, a screen with 30 frames a second, and one nobody asked about", () => {
    for (const [every, min_fps] of [
      [17, 30],
      [1000 / 30 + 0.2, 30],
      [40, 0],
      [40, undefined],
      [40, 20],
    ] as const) {
      gap = () => every;
      start({ limits: { particles: 220, frame_ms: 1000, min_fps } });
      const all = things();
      during(30_000, () => expect(things()).toBe(all));
      engine!.destroy();
    }
  });
});

describe("what does not count", () => {
  const nothingChanges = (what: () => void) => {
    start();
    const all = things();
    during(40_000, () => {
      what();
      expect(things()).toBe(all);
    });
    // and without it the same browser is too slow
    let least = all;
    during(16_000, () => (least = Math.min(least, things())));
    expect(least).toBeLessThan(all);
  };

  it("scrolling", () => nothingChanges(() => window.dispatchEvent(new Event("scroll"))));
  it("typing", () => nothingChanges(() => root.dispatchEvent(new Event("input", { bubbles: true }))));
  it("a key held", () => nothingChanges(() => root.dispatchEvent(new Event("keydown", { bubbles: true }))));

  it("cards that still arrive", async () => {
    start();
    const all = things();
    for (let i = 0; i < 12; i++) {
      const card = document.createElement("section");
      card.setAttribute(SURFACE, "");
      root.append(card);
      placed(card, 0, 500, 100, 40);
      await Promise.resolve(); // the page's changes are told in a microtask
      run(3000);
      expect(things()).toBe(all);
    }
  });

  it("a page that still loads", () => {
    ready = "interactive";
    start();
    const all = things();
    during(30_000, () => expect(things()).toBe(all));
  });

  it("a hidden tab, and a computer that slept", () => {
    start();
    const all = things();
    for (let i = 0; i < 6; i++) {
      run(4000);
      hidden = true;
      document.dispatchEvent(new Event("visibilitychange"));
      run(20_000);
      hidden = false;
      document.dispatchEvent(new Event("visibilitychange"));
      expect(things()).toBe(all);
    }
    for (let i = 0; i < 6; i++) {
      gap = () => 9000;
      run(9100);
      gap = () => 50;
      run(4000);
      expect(things()).toBe(all);
    }
  });

  it("an open dialog", async () => {
    start();
    const all = things();
    for (let i = 0; i < 6; i++) {
      run(4000);
      const dialog = document.createElement("div");
      dialog.setAttribute("role", "dialog");
      document.body.append(dialog);
      await Promise.resolve();
      run(6000);
      expect(engine!.stats().running).toBe(false);
      dialog.remove();
      await Promise.resolve();
      run(200);
      expect(engine!.stats().running).toBe(true);
      expect(things()).toBe(all);
    }
  });
});

describe("snow that can be played with", () => {
  const playable = () =>
    start({ effect: winter as Effect, play: true, snowed: { get: () => 25 * 60, set: () => {} }, brand: () => "" });
  const point = (type: string, x: number, buttons = 0) => {
    const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: 293, buttons });
    Object.assign(event, { pointerId: 1 });
    Object.defineProperty(event, "pointerType", { value: "mouse" });
    root.dispatchEvent(event);
  };
  const snow = () => engine!.stats().snow!;

  it("only lies there: fewer flakes, and playing goes on", () => {
    playable();
    const all = things();
    run(11_000);
    expect(things()).toBeLessThan(all);
    expect(snow().playing).toBe(true);
  });

  it("is played with: play stops only when that helps, and a snowball outlives a step that did not", () => {
    playable();
    const all = things();
    point("pointermove", 300);
    point("pointerdown", 300);
    for (let x = 310; x <= 500; x += 10) {
      point("pointermove", x, 1);
      run(50);
    }
    point("pointerup", 500);
    run(500);
    expect(snow().balls).toBe(1);
    let x = 600;
    const brush = () => point("pointermove", (x = x >= 860 ? 600 : x + 20));
    gap = () => (snow().grains > 175 ? 100 : 70); // less loose snow helps, but not enough
    let stopped = false;
    for (let i = 0; i < 200 && !stopped; i++) {
      brush();
      run(200);
      stopped = !snow().playing;
      if (!stopped) expect(things()).toBe(all);
    }
    expect(stopped).toBe(true);
    expect(snow().balls).toBe(1);
    run(6000); // no faster without it
    expect(snow()).toMatchObject({ playing: true, balls: 1 });
  }, 20_000);
});

it("destroyed, it listens to nothing any more", () => {
  const open = new Set<string>();
  vi.spyOn(window, "addEventListener").mockImplementation((name) => void open.add(name));
  vi.spyOn(window, "removeEventListener").mockImplementation((name) => void open.delete(name));
  start();
  expect([...open]).toEqual(expect.arrayContaining(["scroll", "keydown", "input"]));
  engine!.destroy();
  expect([...open]).toEqual([]);
});
