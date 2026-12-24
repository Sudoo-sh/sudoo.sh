// @vitest-environment jsdom
// The engine's promises: it draws only while it should, stops for a hidden tab, a dialog, a pause and reduced motion,
// gives way when frames are slow, keeps off words, and leaves nothing behind.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import winter from "@/demo/backend/effects/winter.json";
import autumn from "@/demo/backend/effects/autumn.json";
import { placed, stubCanvas, type Drawn } from "@/test/canvas";
import { createEngine, type Engine, type EngineOptions } from "./engine";
import { SURFACE } from "./surfaces";
import type { Effect } from "./types";

let drawn: Drawn;
let root: HTMLElement;
let canvas: HTMLCanvasElement;
let engine: Engine | null = null;
let hidden = false;

const run = (ms: number) => vi.advanceTimersByTime(ms);
const start = (over: Partial<EngineOptions> = {}) =>
  (engine = createEngine({
    canvas,
    root,
    view: () => ({ x: 0, y: 0, w: 1200, h: 800 }),
    effect: winter as Effect,
    strength: 100,
    limits: { particles: 220, frame_ms: 4 },
    theme: () => "dark",
    mode: "on",
    ...over,
  }));

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "requestAnimationFrame", "cancelAnimationFrame", "performance"],
  });
  drawn = stubCanvas();
  hidden = false;
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  document.body.innerHTML = `<div class="main"><section ${SURFACE}="frost"><p>Words</p></section><canvas></canvas></div>`;
  root = document.querySelector<HTMLElement>(".main")!;
  canvas = document.querySelector("canvas")!;
  canvas.setAttribute("data-effect-canvas", "");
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

describe("a running effect", () => {
  it("draws frame after frame, with as many things as the window and the setting allow", () => {
    start();
    run(500);
    const { running, frames, particles, surfaces } = engine!.stats();
    expect(running).toBe(true);
    expect(frames).toBeGreaterThan(20);
    expect(particles).toBe(Math.round(((1200 * 800) / 1e6) * winter.particles[0]!.density));
    expect(surfaces).toBe(1);
    engine!.destroy();
    start({ limits: { particles: 30, frame_ms: 4 } });
    run(100);
    expect(engine!.stats().particles).toBe(30);
  });

  it("puts one frost canvas in the card and draws it once, not per frame", () => {
    start();
    run(1500);
    expect(root.querySelectorAll("canvas.effect-frost")).toHaveLength(1);
    const pixels = drawn.calls.putImageData;
    expect(pixels).toBe(1);
    run(3000);
    expect(drawn.calls.putImageData).toBe(pixels);
    // the other theme: once more
    engine!.repaint();
    run(200);
    expect(drawn.calls.putImageData).toBe(1); // the theme said by the page is still the same
  });

  it("changes nothing of the page but its own canvases", () => {
    const before = root.querySelector("section")!.innerHTML;
    start({ effect: autumn as Effect });
    run(1500);
    expect(root.querySelector("section")!.innerHTML).toBe(before); // leaves grow no frost
  });
});

describe("stopping", () => {
  const drawsNothingFor = (ms: number) => {
    const { frames } = engine!.stats();
    const cleared = drawn.calls.clearRect;
    run(ms);
    expect(engine!.stats().frames).toBe(frames);
    expect(drawn.calls.clearRect).toBe(cleared);
  };

  it("stops completely while the tab is hidden and goes on when it is back", () => {
    start();
    run(1500);
    hidden = true;
    document.dispatchEvent(new Event("visibilitychange"));
    expect(engine!.stats().running).toBe(false);
    drawsNothingFor(5000);
    hidden = false;
    document.dispatchEvent(new Event("visibilitychange"));
    run(200);
    expect(engine!.stats().running).toBe(true);
  });

  it("waits while a dialog is open", async () => {
    start();
    run(1500);
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.append(dialog);
    await Promise.resolve(); // the observer is told
    expect(engine!.stats().running).toBe(false);
    drawsNothingFor(2000);
    dialog.remove();
    await Promise.resolve();
    expect(engine!.stats().running).toBe(true);
  });

  describe.each([
    ["beside the page", () => document.body],
    ["inside the page", () => root],
    ["deep inside the page", () => root.querySelector("section")!],
  ])("with a dialog %s", (_where, place) => {
    const open = () => {
      const dialog = document.createElement("div");
      dialog.setAttribute("role", "dialog");
      place().append(dialog);
      return dialog;
    };
    /** The observers are told, and what they put off for a moment is done. */
    const settled = async () => {
      await Promise.resolve();
      run(200);
      await Promise.resolve();
    };

    it("waits while it is open, and goes on when it is gone", async () => {
      start();
      run(1500);
      const dialog = open();
      await settled();
      expect(engine!.stats().running).toBe(false);
      drawsNothingFor(2000);
      dialog.remove();
      await settled();
      expect(engine!.stats().running).toBe(true);
    });

    it("that was open before the effect: it draws as soon as it is gone", async () => {
      const dialog = open();
      start();
      run(3000);
      expect(engine!.stats()).toMatchObject({ running: false, frames: 0 });
      dialog.remove();
      await settled();
      run(1000);
      expect(engine!.stats().running).toBe(true);
      expect(engine!.stats().frames).toBeGreaterThan(20);
    });

    it("lies still in the still mode, before, during and after it", async () => {
      const dialog = open();
      start({ mode: "still" });
      run(1500);
      expect(drawn.calls.fill).toBeGreaterThan(0);
      dialog.remove();
      await settled();
      expect(engine!.stats()).toMatchObject({ running: false, frames: 0 });
      open();
      await settled();
      engine!.setMode("on");
      run(500);
      expect(engine!.stats()).toMatchObject({ running: false, frames: 0 });
    });

    it.each([
      ["an attribute", (el: HTMLElement, hide: boolean) => el.toggleAttribute("hidden", hide)],
      ["a class", (el: HTMLElement, hide: boolean) => el.classList.toggle("away", hide)],
      ["a class around it", (el: HTMLElement, hide: boolean) => el.parentElement!.classList.toggle("away", hide)],
    ])("follows one that is only hidden, by %s", async (_how, hide) => {
      const style = document.createElement("style");
      style.textContent = ".away, [hidden] { display: none }";
      document.head.append(style);
      const dialog = open();
      hide(dialog, true);
      start();
      run(500);
      expect(engine!.stats().running).toBe(true);
      for (const hidden of [false, true]) {
        hide(dialog, hidden);
        await settled();
        expect(engine!.stats().running).toBe(hidden);
      }
      style.remove();
      document.body.classList.remove("away");
    });
  });

  it("looks for dialogs a few times a second at most, however much the page changes", async () => {
    start();
    run(1500);
    const look = vi.spyOn(document, "querySelectorAll");
    for (let i = 0; i < 100; i++) {
      root.append(document.createElement("p"));
      await Promise.resolve();
      run(10);
    }
    expect(look.mock.calls.length).toBeLessThanOrEqual(12);
    expect(look.mock.calls.length).toBeGreaterThan(0);
  });

  it("paused: nothing falls and no loop runs, but the frost and the settled snow stay", () => {
    start();
    run(1500);
    engine!.setMode("still");
    run(1500);
    expect(engine!.stats()).toMatchObject({ running: false, particles: 0, surfaces: 1 });
    expect(root.querySelectorAll("canvas.effect-frost")).toHaveLength(1);
    drawsNothingFor(5000);
    engine!.setMode("on");
    run(200);
    expect(engine!.stats().running).toBe(true);
  });

  it("started still (reduced motion), it never runs a frame", () => {
    const frame = vi.spyOn(window, "requestAnimationFrame");
    start({ mode: "still" });
    run(3000);
    expect(frame).not.toHaveBeenCalled();
    expect(engine!.stats()).toMatchObject({ running: false, frames: 0, particles: 0 });
    expect(drawn.calls.fill).toBeGreaterThan(0); // the settled snow is there
  });

  it("destroyed: no frame, no timer, no listener's work and none of its canvases is left", () => {
    start();
    run(1500);
    engine!.destroy();
    expect(vi.getTimerCount()).toBe(0);
    const calls = { ...drawn.calls };
    root.append(document.createElement("p"));
    window.dispatchEvent(new Event("scroll"));
    document.dispatchEvent(new Event("visibilitychange"));
    run(5000);
    expect(drawn.calls).toEqual(calls);
    expect(vi.getTimerCount()).toBe(0);
    expect(root.querySelectorAll("canvas.effect-frost")).toHaveLength(0);
    expect(engine!.stats()).toMatchObject({ running: false, particles: 0, surfaces: 0 });
  });
});

describe("slow frames", () => {
  it("draws fewer things, then stops moving and says so", () => {
    // every frame takes 9 ms to draw, more than the 4 the setting allows
    let extra = 0;
    const now = performance.now.bind(performance);
    vi.spyOn(performance, "now").mockImplementation(() => now() + (extra += 4.5));
    const onSlow = vi.fn();
    start({ onSlow });
    run(1000);
    const many = engine!.stats().particles;
    run(1000);
    expect(engine!.stats().particles).toBeLessThan(many);
    run(4000);
    expect(onSlow).toHaveBeenCalledOnce();
    expect(engine!.stats().running).toBe(false);
  });
});
