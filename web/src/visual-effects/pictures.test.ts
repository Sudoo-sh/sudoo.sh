// @vitest-environment jsdom
// Snow and balls that lie still are painted once and shown from a picture; what changed is painted again, and the
// pictures of what is gone are given back.

import { beforeEach, describe, expect, it, vi } from "vitest";
import winter from "@/demo/backend/effects/winter.json";
import type { Ball } from "./balls";
import { deepen, type DeepLedge } from "./deep";
import { makeLedge } from "./ledge";
import { createPictures } from "./pictures";
import type { Scene } from "./snow-drawing";
import type { Settle } from "./types";

/** Counts, for each canvas, how often a shape was painted, and where pictures were put. */
class Pen {
  fills = 0;
  shown: { from: unknown; x: number; y: number }[] = [];
  constructor(public canvas: HTMLCanvasElement | null) {}
  fill() {
    this.fills++;
  }
  drawImage(from: unknown, x: number, y: number) {
    this.shown.push({ from, x, y });
  }
  createLinearGradient() {
    return { addColorStop() {} };
  }
  createRadialGradient() {
    return { addColorStop() {} };
  }
  save() {}
  restore() {}
  setTransform() {}
  translate() {}
  beginPath() {}
  closePath() {}
  moveTo() {}
  lineTo() {}
  quadraticCurveTo() {}
  ellipse() {}
  arc() {}
  stroke() {}
}

const look = winter.settle as Settle;
let pens: Map<HTMLCanvasElement, Pen>;
let screen: Pen;
let scene: Scene;
const paints = () => [...pens.values()].reduce((sum, pen) => sum + pen.fills, 0);
const as = (pen: Pen) => pen as unknown as CanvasRenderingContext2D;

beforeEach(() => {
  pens = new Map();
  screen = new Pen(null);
  // no glints: they are the only thing painted on resting snow in every frame
  scene = { theme: "dark", dpr: 2, clock: 1, wind: 0, still: true, eyes: { x: NaN, y: NaN }, brand: "" };
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (this: HTMLCanvasElement) {
    if (!pens.has(this)) pens.set(this, new Pen(this));
    return pens.get(this) as never;
  } as never);
});

function card(x = 100, y = 300): DeepLedge {
  const ledge = deepen(makeLedge(document.createElement("div"), x, y, 400, 120, 12), 1.7);
  ledge.heights.fill(20);
  ledge.deep.known = true;
  return ledge;
}
const ball = (over: Partial<Ball> = {}) => ({ x: 200, y: 280, r: 20, turn: 0, seed: 1, marks: [], ...over }) as Ball;

describe("snow at rest", () => {
  it("is painted once, however many frames it is shown in", () => {
    const pictures = createPictures();
    const ledge = card();
    for (let frame = 0; frame < 60; frame++) pictures.snow(as(screen), ledge, look, scene, 0, 0);
    expect(paints()).toBe(1);
    expect(screen.fills).toBe(0);
    expect(screen.shown).toHaveLength(60);
  });

  it("is painted directly while it is being moved", () => {
    const pictures = createPictures();
    const ledge = card();
    ledge.deep.stirred = 1;
    for (let frame = 0; frame < 5; frame++) pictures.snow(as(screen), ledge, look, scene, 0, 0);
    expect(screen.fills).toBe(5);
    expect(pictures.count).toBe(0);
  });

  it("is painted again when it got higher, in another theme and on another screen, not for next to nothing", () => {
    const pictures = createPictures();
    const ledge = card();
    const show = (over: Partial<Scene> = {}) => {
      const before = paints();
      pictures.snow(as(screen), ledge, look, { ...scene, ...over }, 0, 0);
      return paints() - before;
    };
    expect(show()).toBe(1);
    ledge.heights[30] = 20.1;
    expect(show()).toBe(0);
    ledge.heights[30] = 20.5;
    expect(show()).toBe(1);
    ledge.deep.hang[30] = 0.2;
    expect(show()).toBe(1);
    expect(show({ theme: "light" })).toBe(1);
    expect(show({ theme: "light", dpr: 1.5 })).toBe(1);
    expect(show({ theme: "light", dpr: 1.5 })).toBe(0);
    expect(pictures.count).toBe(1);
  });

  it("goes with its card while the page scrolls, without being painted, and lies exactly right after that", () => {
    const pictures = createPictures();
    const ledge = card();
    pictures.snow(as(screen), ledge, look, scene, 0, 0);
    const [first] = screen.shown;
    for (let step = 1; step <= 10; step++) {
      ledge.y = 300 - step * 7.3;
      pictures.snow(as(screen), ledge, look, scene, 0, 0);
      expect(Math.abs(screen.shown.at(-1)!.y - (first!.y - step * 7.3 * 2))).toBeLessThanOrEqual(1);
    }
    expect(paints()).toBe(1);
    ledge.y = 229.7;
    pictures.snow(as(screen), ledge, look, scene, 0, 0);
    pictures.snow(as(screen), ledge, look, scene, 0, 0);
    expect(paints()).toBe(2); // its corner is between two pixels of the screen now
  });
});

describe("balls", () => {
  it("have a picture when they rest, and none while they roll", () => {
    const pictures = createPictures();
    const one = ball();
    for (let frame = 0; frame < 20; frame++) pictures.ball(as(screen), one, scene, 0, 0);
    expect(pictures.count).toBe(1);
    const direct = screen.fills;
    expect(direct).toBe(1); // the first frame: it may be rolling
    for (let frame = 0; frame < 5; frame++) {
      one.turn += 0.2;
      pictures.ball(as(screen), one, scene, 0, 0);
    }
    expect(screen.fills - direct).toBe(5);
    expect(pictures.count).toBe(0);
  });
});

describe("the memory of the pictures", () => {
  it("is given back when a card is not drawn any more", () => {
    const pictures = createPictures();
    const [stays, goes] = [card(), card(600)];
    for (const ledge of [stays, goes]) pictures.snow(as(screen), ledge, look, scene, 0, 0);
    expect(pictures.count).toBe(2);
    const { from } = screen.shown[1] as { from: HTMLCanvasElement };
    expect(from.width).toBeGreaterThan(800);
    pictures.snow(as(screen), stays, look, { ...scene, clock: 9 }, 0, 0);
    pictures.tidy(9);
    expect(pictures.count).toBe(1);
    expect(from.width).toBe(0);
  });

  it("is no more than the snow needs, also for a wide card on a sharp screen", () => {
    const pictures = createPictures();
    const ledge = deepen(makeLedge(document.createElement("div"), 0, 300, 2400, 900, 12), 1);
    ledge.heights.fill(34);
    pictures.snow(as(screen), ledge, look, scene, 0, 0);
    const { from } = screen.shown[0] as { from: HTMLCanvasElement };
    expect((from.width * from.height * 4) / 1e6).toBeLessThan(4);
  });
});
