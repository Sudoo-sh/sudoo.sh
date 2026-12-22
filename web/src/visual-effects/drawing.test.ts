// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { placed, stubCanvas } from "@/test/canvas";
import { falloff, freedomAround, sheenBehindWords, sheenPixels, turn } from "./frost";
import { drop, fill, findRoom, lieDown, makeLedge, mostPieces } from "./ledge";
import { mapQuietPlaces } from "./quiet";
import { seeded } from "./random";
import { pageArea } from "./run";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

describe("the corners of the frost", () => {
  it("are mirrored for right-to-left pages", () => {
    expect(turn("top-end", false)).toEqual({ x: 1, y: 1 });
    expect(turn("top-end", true)).toEqual({ x: -1, y: 1 });
    expect(turn("bottom-start", false)).toEqual({ x: -1, y: -1 });
    expect(turn("bottom-start", true)).toEqual({ x: 1, y: -1 });
  });
});

describe("the sheen", () => {
  it("fades to nothing, always downwards", () => {
    const steps = Array.from({ length: 21 }, (_, i) => falloff(i / 20));
    expect(steps[0]).toBe(1);
    expect(steps.at(-1)).toBe(0);
    for (let i = 1; i < steps.length; i++) expect(steps[i]!).toBeLessThanOrEqual(steps[i - 1]!);
  });

  it("has no visible steps: neighbours on the same ring do not all have the same strength", () => {
    stubCanvas();
    const mark = { colour: "#5c7094", strength: 0.42 };
    const image = sheenPixels(300, 40, ["top-end"], false, 200, mark, seeded(1));
    const column = Array.from({ length: 40 }, (_, y) => image.data[(y * 300 + 180) * 4 + 3]!);
    expect(new Set(column).size).toBeGreaterThan(1);
    expect(Math.max(...column) - Math.min(...column)).toBeLessThan(12);
  });
});

describe("the sheen behind words", () => {
  it("is limited more for a colour far from the card's, and not at all for the card's own", () => {
    expect(sheenBehindWords("#19191b", "dark")).toBe(1);
    expect(sheenBehindWords("#ffffff", "dark")).toBeLessThan(sheenBehindWords("#5c7094", "dark"));
    expect(sheenBehindWords("#5c7094", "dark")).toBeGreaterThan(0.1);
    expect(sheenBehindWords("#000000", "light")).toBeLessThan(0.1);
  });

  it("holds behind the words at any strength, and eases back around them", () => {
    stubCanvas();
    const words = { freedom: freedomAround([{ x: 90, y: 20, w: 40, h: 16 }], 400, 60), most: 0.15 };
    const strongest = { colour: "#ffffff", strength: 1 };
    const { data } = sheenPixels(400, 60, ["top-end"], false, 900, strongest, seeded(1), words);
    const strength = (x: number, y: number) => data[(y * 400 + x) * 4 + 3]! / 255;
    for (let x = 90; x < 130; x++) for (let y = 20; y < 36; y++) expect(strength(x, y)).toBeLessThanOrEqual(0.155);
    for (let x = 134; x < 390; x += 8) {
      expect(strength(x + 8, 28)).toBeGreaterThanOrEqual(strength(x, 28) - 0.005);
      expect(strength(x + 8, 28) - strength(x, 28)).toBeLessThan(0.12); // no edge to see
    }
    expect(strength(390, 5)).toBeGreaterThan(0.8);
  });
});

describe("what settles on an edge", () => {
  const ledge = () => makeLedge(document.createElement("div"), 0, 0, 600, 100, 12);

  it("stays within its height, uneven, and leaves the round corners free", () => {
    const edge = ledge();
    findRoom(edge, 5, () => true);
    fill(edge, seeded(3));
    expect(Math.max(...edge.heights)).toBeLessThanOrEqual(5);
    expect(Math.max(...edge.heights)).toBeGreaterThan(2);
    expect(new Set([...edge.heights].map((h) => Math.round(h * 2))).size).toBeGreaterThan(3);
    expect(edge.heights[0]).toBe(0);
    expect(drop(edge, 0)).toBe(12);
    expect(drop(edge, 300)).toBe(0);
  });

  it("does not settle where words are just above the edge", () => {
    const edge = ledge();
    findRoom(edge, 5, (x) => x < 200 || x > 400);
    fill(edge, seeded(3));
    for (let x = 201; x < 400; x += 3) expect(edge.heights[Math.floor(x / 3)]).toBe(0);
    expect(edge.heights[30]).toBeGreaterThan(0);
  });

  it("holds only a few resting pieces, apart from each other", () => {
    const edge = ledge();
    findRoom(edge, 7, () => true);
    for (let i = 0; i < 500; i++) lieDown(edge, (i * 37) % 600, 14, i, 7);
    expect(edge.pieces.length).toBeGreaterThan(3);
    expect(edge.pieces.length).toBeLessThanOrEqual(mostPieces(edge));
  });
});

describe("the quiet places", () => {
  const view = { x: 0, y: 0, w: 1000, h: 600 };

  it("are words, buttons, fields and logs; the rest is free, and what is not known is not", () => {
    document.body.innerHTML = `<main><p>Words</p><button></button><input><pre></pre><div class="empty"></div></main>`;
    const root = document.querySelector("main")!;
    Range.prototype.getClientRects = function (this: Range) {
      return (this.toString() ? [{ left: 100, top: 100, width: 80, height: 20 }] : []) as unknown as DOMRectList;
    };
    placed(root.querySelector("button")!, 300, 100, 90, 32);
    placed(root.querySelector("input")!, 500, 100, 90, 32);
    placed(root.querySelector("pre")!, 100, 300, 600, 200);
    placed(root.querySelector(".empty")!, 800, 300, 100, 100);
    const map = mapQuietPlaces(root, view).step(1000)!;
    for (const [x, y] of [
      [140, 110],
      [340, 116],
      [540, 116],
      [400, 400],
    ] as const)
      expect(map.at(x, y, 2)).toBe(true);
    expect(map.at(850, 350, 4)).toBe(false);
    expect(map.at(240, 110, 4)).toBe(false);
    expect(map.at(97, 110, 4)).toBe(true); // its edge would touch
    expect(map.at(850, 5000, 4)).toBe(true);
  });

  it("move with the page when it is scrolled", () => {
    document.body.innerHTML = `<main><button></button></main>`;
    const root = document.querySelector("main")!;
    placed(root.querySelector("button")!, 300, 400, 90, 32);
    const map = mapQuietPlaces(root, view).step(1000)!;
    vi.spyOn(window, "scrollY", "get").mockReturnValue(200);
    expect(map.at(340, 216, 2)).toBe(true);
    expect(map.at(340, 416, 2)).toBe(false);
  });
});

describe("where the page's effect is drawn", () => {
  it("is beside the sidebar and starts below the top bar, so nothing shows behind the bar's words", () => {
    const root = document.createElement("div");
    root.innerHTML = '<header class="topbar"></header>';
    placed(root, 240, 0, 1000, 3000);
    placed(root.firstElementChild!, 240, 0, 1000, 96);
    expect(pageArea(root)).toEqual({ left: 240, top: 96, width: 1000, height: window.innerHeight - 96 });
  });
});
