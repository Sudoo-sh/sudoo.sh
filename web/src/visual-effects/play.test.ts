// @vitest-environment jsdom
// Playing with the snow in the engine: a press takes hold only of snow, a button under it still gets its click, a
// finger still scrolls, and nothing can be played with while nothing moves.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import winter from "@/demo/backend/effects/winter.json";
import { placed, stubCanvas, type Drawn } from "@/test/canvas";
import { createEngine, type Engine, type EngineOptions } from "./engine";
import { SURFACE } from "./surfaces";
import type { Effect } from "./types";

let drawn: Drawn;
let root: HTMLElement;
let canvas: HTMLCanvasElement;
let engine: Engine | null = null;
let hidden = false;
let under: Element | null = null;

const run = (ms: number) => vi.advanceTimersByTime(ms);
const start = (over: Partial<EngineOptions> = {}) => {
  engine = createEngine({
    canvas,
    root,
    view: () => ({ x: 0, y: 0, w: 1200, h: 800 }),
    effect: winter as Effect,
    strength: 100,
    limits: { particles: 220, frame_ms: 1000 },
    theme: () => "dark",
    mode: "on",
    play: true,
    snowed: { get: () => 25 * 60, set: () => {} },
    ...over,
  });
  run(1500);
  return engine;
};
const snow = () => engine!.stats().snow!;

function pointer(type: string, x: number, y: number, over: MouseEventInit & { pointerType?: string } = {}) {
  const event = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, ...over });
  Object.assign(event, { pointerId: 1 });
  Object.defineProperty(event, "pointerType", { value: over.pointerType ?? "mouse" });
  (under ?? root).dispatchEvent(event);
  return event;
}
/** Rolls a ball from the snow at x0 to x1, along the card's top edge. */
function roll(x0 = 300, x1 = 500) {
  pointer("pointermove", x0, 295);
  pointer("pointerdown", x0, 295);
  for (let i = 1; i <= 20; i++) {
    pointer("pointermove", x0 + ((x1 - x0) * i) / 20, 292, { buttons: 1 });
    run(20);
  }
}
const touchPoints = (count: number) =>
  Object.defineProperty(navigator, "maxTouchPoints", { value: count, configurable: true });
const release = (x: number, y: number) => pointer("pointerup", x, y);

function touch(type: string, x: number, y: number, count = 1) {
  const event = new Event(type, { bubbles: true, cancelable: true });
  const one = { identifier: 7, clientX: x, clientY: y };
  const touches = Array.from({ length: count }, (_, i) => ({ ...one, identifier: 7 + i }));
  Object.assign(event, { touches: type === "touchend" ? [] : touches, changedTouches: [one] });
  under!.dispatchEvent(event);
  return event;
}

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "requestAnimationFrame", "cancelAnimationFrame", "performance"],
  });
  drawn = stubCanvas();
  hidden = false;
  touchPoints(0);
  vi.spyOn(document, "hidden", "get").mockImplementation(() => hidden);
  document.elementFromPoint = () => under;
  document.body.innerHTML =
    `<div class="main"><button>Go</button><section class="card" ${SURFACE}="frost"></section>` +
    `<canvas data-effect-canvas></canvas></div>`;
  root = document.querySelector<HTMLElement>(".main")!;
  canvas = document.querySelector("canvas")!;
  under = root;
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

describe("the mouse", () => {
  it("rolls a ball out of the snow, and lets it go", () => {
    start();
    expect(snow()).toMatchObject({ playing: true, balls: 0, depth: 24 });
    roll();
    expect(snow().balls).toBe(1);
    expect(root.style.cursor).toBe("grabbing");
    release(500, 292);
    run(500);
    expect(snow().balls).toBe(1);
  });

  it("brushes without a press", () => {
    start();
    for (let x = 200; x < 600; x += 20) {
      pointer("pointermove", x, 294);
      run(16);
    }
    expect(snow().grains).toBeGreaterThan(0);
    expect(snow().balls).toBe(0);
  });

  it("takes nothing where there is no snow, nor with another button or a key held", () => {
    start();
    for (const [x, y, over] of [
      [300, 150, {}],
      [300, 380, {}],
      [300, 295, { button: 2 }],
      [300, 295, { shiftKey: true }],
      [300, 295, { ctrlKey: true }],
    ] as const) {
      const event = pointer("pointerdown", x, y, over);
      expect(event.defaultPrevented).toBe(false);
    }
    expect(snow().balls).toBe(0);
  });

  it("leaves a button under the snow its press and its click", () => {
    start();
    under = root.querySelector("button")!;
    const clicked = vi.fn();
    under.addEventListener("click", clicked);
    pointer("pointermove", 300, 295);
    run(50);
    expect(root.style.cursor).toBe("");
    pointer("pointerdown", 300, 295);
    release(300, 295);
    pointer("click", 300, 295);
    expect(clicked).toHaveBeenCalledOnce();
    expect(snow().balls).toBe(0);
  });

  it("holds back only the click that ends a throw; the page still sees the press, and the next click", () => {
    start();
    const pressed = vi.fn();
    const clicked = vi.fn();
    root.addEventListener("pointerdown", pressed);
    root.addEventListener("click", clicked);
    roll();
    expect(pressed).toHaveBeenCalledOnce(); // an open menu closes
    release(500, 292);
    pointer("click", 500, 292);
    expect(clicked).not.toHaveBeenCalled();
    run(10);
    pointer("click", 500, 150);
    expect(clicked).toHaveBeenCalledOnce();
  });

  it("holds back selecting text only while a ball is in the hand", () => {
    start();
    const select = () => {
      const event = new Event("selectstart", { bubbles: true, cancelable: true });
      root.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(select()).toBe(false);
    roll();
    expect(select()).toBe(true);
    release(500, 292);
    expect(select()).toBe(false);
  });
});

describe("a finger", () => {
  beforeEach(() => touchPoints(5));

  it("scrolls the page when it goes up or down over the snow", () => {
    start();
    touch("touchstart", 300, 295);
    expect(touch("touchmove", 301, 270).defaultPrevented).toBe(false);
    expect(touch("touchmove", 340, 270).defaultPrevented).toBe(false); // decided on the first move
    expect(snow().balls).toBe(0);
  });

  it("takes the snow it is on, also when the phone gives it a link beside it, and not what is on a link", () => {
    start();
    const link = root.querySelector("button")!;
    const sideways = (over: Element) => {
      document.elementFromPoint = () => over;
      under = link; // where the phone sends the touch
      touch("touchstart", 300, 295);
      const taken = touch("touchmove", 320, 295).defaultPrevented;
      touch("touchend", 320, 295);
      return taken;
    };
    expect(sideways(link)).toBe(false);
    expect(sideways(root)).toBe(true);
  });

  it("rolls a ball when it goes sideways, and takes a ball any way", () => {
    start();
    touch("touchstart", 300, 295);
    for (let x = 316; x < 500; x += 10) {
      expect(touch("touchmove", x, 292).defaultPrevented).toBe(true);
      run(20);
    }
    touch("touchend", 500, 292);
    run(600);
    expect(snow().balls).toBe(1);
  });

  it("with another beside it zooms as always", () => {
    start();
    touch("touchstart", 300, 295, 2);
    expect(touch("touchmove", 330, 295, 2).defaultPrevented).toBe(false);
  });

  it("is only waited for while there is snow in the window", () => {
    const listens = vi.spyOn(root, "addEventListener");
    root.querySelector("section")!.remove();
    start();
    expect(listens.mock.calls.filter(([name]) => String(name).startsWith("touch"))).toEqual([]);
  });
});

it("without a touch screen, no listener ever blocks scrolling", () => {
  touchPoints(0);
  const spies = [window, document, root].map((target) => vi.spyOn(target, "addEventListener"));
  start();
  const blocking = spies.flatMap((spy) =>
    spy.mock.calls.filter(([, , how]) => typeof how === "object" && how?.passive === false),
  );
  expect(blocking).toEqual([]);
});

describe("nothing to play with", () => {
  const cannotTake = () => {
    roll();
    release(500, 292);
    expect(snow().balls).toBe(0);
  };

  it("with less motion or a pause: the snow lies still, as deep as it was", () => {
    const frame = vi.spyOn(window, "requestAnimationFrame");
    start({ mode: "still" });
    expect(snow()).toMatchObject({ playing: false, depth: 24 });
    expect(drawn.calls.fill).toBeGreaterThan(0);
    cannotTake();
    expect(frame).not.toHaveBeenCalled();
    engine!.setMode("on");
    expect(snow().playing).toBe(true);
  });

  it("when the panel or the person switched playing off; what was made goes", () => {
    start({ play: false });
    cannotTake();
    expect(snow().depth).toBe(24);
    engine!.setPlay(true);
    roll();
    release(500, 292);
    expect(snow().balls).toBe(1);
    engine!.setPlay(false);
    cannotTake();
  });

  it("when the effect does not name what is allowed", () => {
    start({ effect: { ...(winter as Effect), play: undefined } });
    cannotTake();
  });

  it.each([
    ["beside the page", () => document.body],
    ["inside the page", () => root],
  ])("while a dialog is open %s: the ball in the hand is let go, and none is taken", async (_where, place) => {
    start();
    roll();
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    place().append(dialog);
    await Promise.resolve();
    run(200);
    expect(engine!.stats().running).toBe(false);
    expect(root.style.cursor).toBe("");
    const { balls } = snow();
    roll(600, 700);
    release(700, 292);
    expect(snow().balls).toBe(balls);
    expect(root.style.cursor).toBe("");
    dialog.remove();
    await Promise.resolve();
    run(200);
    expect(engine!.stats().running).toBe(true);
  });

  it("while a dialog was open from the start: nothing until it is gone", async () => {
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    root.append(dialog);
    start();
    cannotTake();
    dialog.remove();
    await Promise.resolve();
    run(1500);
    roll();
    expect(snow().balls).toBe(1);
  });

  it("while the tab is hidden", () => {
    start();
    hidden = true;
    document.dispatchEvent(new Event("visibilitychange"));
    cannotTake();
  });
});

it("goes with the page: a card that leaves takes its balls, one that moves keeps them", async () => {
  start();
  roll();
  release(500, 292);
  run(800);
  const section = root.querySelector("section")!;
  placed(section, 140, 200, 800, 120);
  run(800);
  expect(snow().balls).toBe(1);
  placed(section, 140, 200, 500, 120); // narrower
  run(1500);
  expect(engine!.stats().surfaces).toBe(1);
  section.remove();
  await Promise.resolve();
  run(1500);
  expect(snow().balls).toBe(0);
});

it("says how long it has snowed, for the next page or a reload", () => {
  const set = vi.fn();
  start({ snowed: { get: () => 100, set } });
  run(12_000);
  engine!.destroy();
  expect(set.mock.calls.at(-1)![0]).toBeGreaterThan(110);
});

it("leaves no listener and no timer behind", () => {
  touchPoints(5);
  const targets = [window, document, root, document.documentElement];
  const open = new Set<string>();
  targets.forEach((target, i) => {
    vi.spyOn(target, "addEventListener").mockImplementation((name) => void open.add(`${i} ${name}`));
    vi.spyOn(target, "removeEventListener").mockImplementation((name) => void open.delete(`${i} ${name}`));
  });
  start();
  expect([...open]).toContain("2 touchmove");
  engine!.destroy();
  expect([...open]).toEqual([]);
  expect(vi.getTimerCount()).toBe(0);
});

it("on a slow computer: less loose snow, then no play, then fewer flakes, then still", () => {
  let extra = 0;
  const now = performance.now.bind(performance);
  vi.spyOn(performance, "now").mockImplementation(() => now() + (extra += 4.5));
  const steps: string[] = [];
  start({ limits: { particles: 220, frame_ms: 4, grains: 400 }, onSlow: () => steps.push("still") });
  const flakes = engine!.stats().particles;
  for (let i = 0; i < 400 && !steps.includes("still"); i++) {
    run(20);
    const { particles } = engine!.stats();
    if (!snow().playing && !steps.includes("no play")) {
      steps.push("no play");
      expect(particles).toBe(flakes);
    }
    if (particles < flakes && particles > 0 && !steps.includes("fewer")) steps.push("fewer");
  }
  expect(steps).toEqual(["no play", "fewer", "still"]);
});
