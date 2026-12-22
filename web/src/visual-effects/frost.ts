// Frost on a card: a cold sheen, a thin bright rim that fades away from the corner, short grainy cracks growing in
// from the edges, and fine crystals gathering in one or two corners. It is drawn once for a size and a theme, on a
// canvas behind the card's content, and never per frame.
//
// Everything is drawn for the top right corner and turned for the others.

import { around, channels, rgba, seeded, type Random } from "./random";
import type { Corner, Growth, Mark, Theme } from "./types";

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Room kept around words and controls, in pixels: no crack or crystal is drawn there. */
export const CLEAR = 4;
/** How far from words the sheen has its full strength again, in pixels: wide, so no edge shows around them. */
const EASE = 110;
/** The distance to words is worked out for squares of this many pixels, and smoothed between them. */
const GRID = 6;
/** The card behind the words, and how much of their contrast the sheen may take: the panel's faintest small text has
 *  5.4:1 on a dark card and its status colours 5:1 on a light one, and 4.5:1 must be left (WCAG 1.4.3). */
const PLAIN = {
  dark: { card: [25, 25, 27], share: 1.18 },
  light: { card: [255, 255, 255], share: 1.1 },
} as const;
/** The second corner is a little quieter than the first. */
const SECOND = 0.72;

interface Card {
  w: number;
  h: number;
  /** the card's corner radius */
  r: number;
  rtl: boolean;
  dpr: number;
  seed: number;
}

/** The canvas transform that turns a drawing made for the top right corner into `corner`. */
export function turn(corner: Corner, rtl: boolean): { x: 1 | -1; y: 1 | -1 } {
  const right = corner.endsWith("end") !== rtl;
  return { x: right ? 1 : -1, y: corner.startsWith("top") ? 1 : -1 };
}

/** Draws the frost of `growth` on `canvas`, sized to the card. `clear` are the places of words and controls. */
export function drawFrost(
  canvas: HTMLCanvasElement,
  growth: Growth,
  theme: Theme,
  card: Card,
  clear: Box[],
  strength = 1,
) {
  const { w, h, r, dpr } = card;
  canvas.width = Math.max(1, Math.round(w * dpr));
  canvas.height = Math.max(1, Math.round(h * dpr));
  const q = canvas.getContext("2d");
  if (!q) return;
  const mark = (part: Growth["rim"]): Mark | null => {
    const found = part?.[theme];
    return found && found.strength > 0 ? { ...found, strength: Math.min(1, found.strength * strength) } : null;
  };
  const cracks = mark(growth.cracks);
  const crystals = mark(growth.crystals);
  const rim = mark(growth.rim);
  const sheen = mark(growth.sheen);
  const density = growth.density ?? 1;
  const reachX = Math.min(840 * (growth.extent ?? 0.5), w * (growth.extent ?? 0.5));
  const reachY = Math.min(190, h * 0.95);
  const corners = growth.corners ?? ["top-end", "bottom-start"];

  corners.forEach((corner, index) => {
    const random = seeded(card.seed + index * 7919);
    const { x: fx, y: fy } = turn(corner, card.rtl);
    const amp = index ? SECOND : 1;
    q.setTransform(dpr * fx, 0, 0, dpr * fy, fx < 0 ? canvas.width : 0, fy < 0 ? canvas.height : 0);
    q.save();
    q.beginPath();
    q.roundRect(0, 0, w, h, r);
    q.clip();
    if (cracks) drawCracks(q, w, r, reachX, reachY, cracks, amp, density, random);
    if (crystals) drawCrystals(q, w, reachX, reachY, crystals, amp, density, random);
    q.restore();
  });

  // words and controls keep the plain card behind them: no mark crosses them
  q.setTransform(dpr, 0, 0, dpr, 0, 0);
  for (const box of clear) q.clearRect(box.x - CLEAR, box.y - CLEAR, box.w + 2 * CLEAR, box.h + 2 * CLEAR);

  corners.forEach((corner, index) => {
    const { x: fx, y: fy } = turn(corner, card.rtl);
    q.setTransform(dpr * fx, 0, 0, dpr * fy, fx < 0 ? canvas.width : 0, fy < 0 ? canvas.height : 0);
    if (rim) drawRim(q, w, h, r, reachX, rim, index ? SECOND : 1);
  });

  if (sheen) {
    // under the marks: the soft light itself, computed per pixel
    const words = { freedom: freedomAround(clear, w, h), most: sheenBehindWords(sheen.colour, theme) };
    const random = seeded(card.seed + 31);
    const image = sheenPixels(Math.round(w), Math.round(h), corners, card.rtl, reachX, sheen, random, words);
    const layer = document.createElement("canvas");
    layer.width = image.width;
    layer.height = image.height;
    layer.getContext("2d")?.putImageData(image, 0, 0);
    q.setTransform(dpr, 0, 0, dpr, 0, 0);
    q.save();
    q.beginPath();
    q.roundRect(0, 0, w, h, r);
    q.clip();
    q.globalCompositeOperation = "destination-over";
    q.imageSmoothingEnabled = false;
    q.drawImage(layer, 0, 0, w, h);
    q.restore();
  }
}

/** How strong the sheen is at a share (0 to 1) of the way from the corner to where it ends: a smooth fall. */
export function falloff(share: number): number {
  if (share >= 1) return 0;
  const left = 1 - share;
  return left * left * (1 + share * 0.35);
}

function luminance(colour: readonly number[]): number {
  const [red, green, blue] = colour.map((value) => {
    const share = value / 255;
    return share <= 0.04045 ? share / 12.92 : ((share + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * red! + 0.7152 * green! + 0.0722 * blue!;
}

/** The strongest a sheen of `colour` may be behind words (0 to 1) for them to stay readable. */
export function sheenBehindWords(colour: string, theme: Theme): number {
  const { card, share } = PLAIN[theme];
  const over = channels(colour);
  const plain = luminance(card) + 0.05;
  for (let percent = 1; percent <= 100; percent++) {
    const mixed = luminance(card.map((value, i) => value + ((over[i]! - value) * percent) / 100)) + 0.05;
    if (Math.max(mixed / plain, plain / mixed) > share) return (percent - 1) / 100;
  }
  return 1;
}

/** How free of words each place of the card is: 0 behind them, rising smoothly to 1 at EASE pixels from them. */
export function freedomAround(words: Box[], w: number, h: number): (x: number, y: number) => number {
  const cols = Math.ceil(w / GRID) + 2;
  const rows = Math.ceil(h / GRID) + 2;
  const grid = new Float32Array(cols * rows);
  for (let row = 0, at = 0; row < rows; row++)
    for (let col = 0; col < cols; col++, at++) {
      let nearest = EASE;
      for (const box of words) {
        const dx = Math.max(box.x - CLEAR - col * GRID, 0, col * GRID - box.x - box.w - CLEAR);
        const dy = Math.max(box.y - CLEAR - row * GRID, 0, row * GRID - box.y - box.h - CLEAR);
        if (dx < nearest && dy < nearest) nearest = Math.min(nearest, Math.hypot(dx, dy));
      }
      const share = nearest / EASE;
      grid[at] = share * share * (3 - 2 * share);
    }
  return (x, y) => {
    const col = Math.floor(x / GRID);
    const row = Math.floor(y / GRID);
    const dx = x / GRID - col;
    const dy = y / GRID - row;
    const at = row * cols + col;
    const above = grid[at]! + (grid[at + 1]! - grid[at]!) * dx;
    const below = grid[at + cols]! + (grid[at + cols + 1]! - grid[at + cols]!) * dx;
    return above + (below - above) * dy;
  };
}

/** The sheen, pixel by pixel. The strength of so faint a light has only a few dozen steps, which show as rings in a
 *  plain gradient; a little noise before rounding hides the steps. */
export function sheenPixels(
  w: number,
  h: number,
  corners: Corner[],
  rtl: boolean,
  reach: number,
  sheen: Mark,
  random: Random,
  words?: { freedom: (x: number, y: number) => number; most: number },
): ImageData {
  const image = new ImageData(Math.max(1, w), Math.max(1, h));
  const [red, green, blue] = channels(sheen.colour);
  const places = corners.map((corner, index) => {
    const { x, y } = turn(corner, rtl);
    return { x: x > 0 ? w : 0, y: y > 0 ? 0 : h, amp: index ? SECOND : 1 };
  });
  const data = image.data;
  for (let y = 0, at = 0; y < image.height; y++)
    for (let x = 0; x < image.width; x++, at += 4) {
      let light = 0.1; // the whole card is a little cold
      for (const place of places) light += place.amp * falloff(Math.hypot(place.x - x, place.y - y) / reach);
      let strength = Math.min(1, light) * sheen.strength;
      if (words && strength > words.most) strength = words.most + (strength - words.most) * words.freedom(x, y);
      data[at] = red;
      data[at + 1] = green;
      data[at + 2] = blue;
      data[at + 3] = Math.floor(strength * 255 + random());
    }
  return image;
}

function grain(q: CanvasRenderingContext2D, x: number, y: number, r: number, alpha: number) {
  q.globalAlpha = Math.max(0, Math.min(0.95, alpha));
  q.beginPath();
  q.arc(x, y, r, 0, 7);
  q.fill();
}

/** Grainy lines that wander in from the top and the side and throw short barbs; longer and closer at the corner. */
function drawCracks(
  q: CanvasRenderingContext2D,
  w: number,
  r: number,
  reachX: number,
  reachY: number,
  mark: Mark,
  amp: number,
  density: number,
  random: Random,
) {
  q.fillStyle = mark.colour;
  const level = mark.strength * amp;
  const crack = (x: number, y: number, angle: number, length: number, alpha: number, barbs: number) => {
    for (let i = 0; i < length; i += 0.55) {
      angle += around(random) * 0.09;
      x += Math.cos(angle) * 0.55;
      y += Math.sin(angle) * 0.55;
      const left = 1 - i / length;
      grain(
        q,
        x + around(random) * 0.35,
        y + around(random) * 0.35,
        0.22 + 0.3 * left * random(),
        alpha * (0.35 + 0.65 * left) * (0.5 + random() * 0.6),
      );
      if (barbs && random() < 0.11)
        crack(
          x,
          y,
          angle + (random() < 0.5 ? -1 : 1) * (0.7 + random() * 0.5),
          length * 0.34 * left + 1.5,
          alpha * 0.75,
          barbs - 1,
        );
    }
  };
  const step = (low: number, more: number) => (low + random() * more) / density;
  for (let x = w - r * 0.6; x > w - reachX; x -= step(6, 11)) {
    const near = (x - (w - reachX)) / reachX;
    if (random() < near * 1.1 + 0.12)
      crack(
        x,
        0.5,
        Math.PI / 2 + around(random) * 0.42,
        (4 + 13 * near) * (0.55 + random() * 0.7),
        level * (0.33 + 0.83 * near),
        2,
      );
  }
  for (let y = r * 0.6; y < reachY; y += step(5, 9)) {
    const near = 1 - y / reachY;
    crack(
      w - 0.5,
      y,
      Math.PI + around(random) * 0.38,
      (4 + 15 * near) * (0.55 + random() * 0.7),
      level * (0.33 + 0.83 * near),
      2,
    );
  }
  // the thicket in the corner itself
  for (let i = 0; i < 34 * density; i++) {
    const along = Math.pow(random(), 1.4) * 74;
    const top = i % 2 === 1;
    const left = 1 - along / 90;
    crack(
      top ? w - r * 0.35 - along : w - 0.5,
      top ? 0.5 : r * 0.35 + along * 0.8,
      (top ? Math.PI * 0.62 : Math.PI * 0.88) + around(random) * 0.5,
      (9 + random() * 24) * left + 4,
      level * 0.83 * (0.5 + left * 0.5),
      2,
    );
  }
  q.globalAlpha = 1;
}

/** Fine crystals: many at the corner, few and faint further in, a little gathered. */
function drawCrystals(
  q: CanvasRenderingContext2D,
  w: number,
  reachX: number,
  reachY: number,
  mark: Mark,
  amp: number,
  density: number,
  random: Random,
) {
  q.fillStyle = mark.colour;
  const gathering = Array.from({ length: 60 }, () => [
    w - Math.pow(random(), 1.7) * reachX * 0.8,
    Math.pow(random(), 1.5) * reachY,
  ]);
  for (let i = 0; i < ((reachX * reachY) / 26) * density; i++) {
    let x: number;
    let y: number;
    if (random() < 0.45) {
      const place = gathering[Math.floor(random() * 60)]!;
      x = place[0]! + around(random) * 13;
      y = place[1]! + around(random) * 13;
    } else {
      x = w - Math.pow(random(), 1.5) * reachX;
      y = Math.pow(random(), 1.3) * reachY * 1.05;
    }
    const near = Math.exp(-Math.hypot((w - x) / (reachX * 0.3), y / (reachY * 0.42)));
    if (random() >= 0.1 + near * 1.25) continue;
    const big = random() < 0.07;
    grain(
      q,
      x,
      y,
      big ? 0.75 + random() * 0.35 : 0.25 + random() * 0.38,
      amp * (mark.strength * (0.1 + near * 0.7) * (0.45 + random() * 0.75) + (big ? 0.14 * mark.strength : 0)),
    );
  }
  q.globalAlpha = 1;
}

/** The card's edge catches the light at the corner and fades away from it. */
function drawRim(q: CanvasRenderingContext2D, w: number, h: number, r: number, reach: number, mark: Mark, amp: number) {
  const light = q.createRadialGradient(w, 0, r, w, 0, reach * 1.15);
  light.addColorStop(0, rgba(mark.colour, mark.strength * amp));
  light.addColorStop(0.45, rgba(mark.colour, mark.strength * amp * 0.5));
  light.addColorStop(1, rgba(mark.colour, 0));
  q.strokeStyle = light;
  q.lineWidth = 1.1;
  q.beginPath();
  q.roundRect(0.55, 0.55, w - 1.1, h - 1.1, r);
  q.stroke();
}
