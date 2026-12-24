// @vitest-environment jsdom
// An effect without settle.deep and play is drawn exactly as before they existed: every call to the canvas, with its
// numbers and colours, for 6 seconds with the same random numbers. The recorded sums were made with the engine of
// Sudoo.sh 3.15.1. A deliberate change of how such effects look records them again and says why.

import { afterEach, beforeEach, expect, it, vi } from "vitest";
import autumn from "@/demo/backend/effects/autumn.json";
import winter from "@/test/effects/winter-1.0.0.json";
import { placed, stubCanvas } from "@/test/canvas";
import { createEngine } from "./engine";
import { seeded } from "./random";
import { SURFACE } from "./surfaces";
import type { Effect, Theme } from "./types";

/** Everything said to a canvas, as one number. */
function record() {
  let sum = 0x811c9dc5;
  let said = 0;
  const say = (text: string) => {
    said++;
    for (let i = 0; i < text.length; i++) sum = Math.imul(sum ^ text.charCodeAt(i), 0x01000193) >>> 0;
  };
  const show = (value: unknown) =>
    typeof value === "number" ? value.toFixed(3) : typeof value === "string" ? value : "";
  const pen = new Proxy({} as Record<string, unknown>, {
    get: (target, name: string) =>
      name in target
        ? target[name]
        : (...args: unknown[]) => {
            say(`${name}(${args.map(show).join()})`);
            return name.startsWith("create") ? { addColorStop: (...stop: unknown[]) => say(stop.map(show).join()) } : 0;
          },
    set: (target, name: string, value) => {
      say(`${name}=${show(value)}`);
      target[name] = value;
      return true;
    },
  });
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => pen) as never);
  return () => `${said} ${sum.toString(16)}`;
}

beforeEach(() => {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "requestAnimationFrame", "cancelAnimationFrame", "performance"],
  });
  stubCanvas();
  vi.spyOn(Math, "random").mockImplementation(seeded(42));
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

it.each([
  ["Winter 1.0.0", winter, "dark", "336682 640b93d0"],
  ["Winter 1.0.0", winter, "light", "338557 909af869"],
  ["Autumn leaves", autumn, "dark", "39365 48c67613"],
] as const)(
  "%s, %#: drawn as before, and nothing listens to the pointer",
  (_name, effect, theme, sum) => {
    document.body.innerHTML = `<div class="main"><section ${SURFACE}="frost"></section><canvas></canvas></div>`;
    const root = document.querySelector<HTMLElement>(".main")!;
    placed(root, 0, 0, 1200, 800);
    placed(root.querySelector("section")!, 100, 300, 800, 120);
    const listened = [window, document, root].map((target) => vi.spyOn(target, "addEventListener"));
    const recorded = record();
    const engine = createEngine({
      canvas: document.querySelector("canvas")!,
      root,
      view: () => ({ x: 0, y: 0, w: 1200, h: 800 }),
      effect: effect as Effect,
      strength: 100,
      limits: { particles: 220, frame_ms: 1000 },
      theme: () => theme as Theme,
      mode: "on",
      play: true,
    });
    vi.advanceTimersByTime(6_000);
    expect(recorded()).toBe(sum);
    engine.destroy();
    const names = listened.flatMap((spy) => spy.mock.calls.map(([name]) => name as string));
    expect(names.filter((name) => /pointer|touch|mouse|click/.test(name))).toEqual([]);
  },
  30_000,
);
