// The top edge of a card, where what falls comes to rest: a thin, soft, uneven layer (snow), or the fallen pieces
// themselves (leaves). Lengths are in pixels of the page.

import { between, rgba, type Random } from "./random";
import type { Deep } from "./deep";
import type { Sprite } from "./sprites";
import type { Settle, Theme } from "./types";

/** The layer is kept as heights this far apart. */
export const STEP = 3;
/** One resting piece for so many pixels of edge. */
const PIECE_ROOM = 64;
/** A piece at rest leaves after this many seconds, so new ones find room; it fades at the end. */
const PIECE_SECONDS = 90;
const FADE_SECONDS = 2;

export interface Piece {
  x: number;
  size: number;
  turn: number;
  sprite: number;
  age: number;
}

export interface Ledge {
  el: HTMLElement;
  x: number;
  y: number;
  w: number;
  h: number;
  /** corner radius */
  r: number;
  /** heights of the layer, one every STEP pixels */
  heights: Float32Array;
  /** how high each may get: uneven, nothing at the corners, and nothing where words are just above the edge */
  room: Float32Array;
  pieces: Piece[];
  /** only for deep snow (deep.ts) */
  deep?: Deep;
}

export function makeLedge(el: HTMLElement, x: number, y: number, w: number, h: number, r: number): Ledge {
  const count = Math.ceil(w / STEP) + 1;
  return { el, x, y, w, h, r, heights: new Float32Array(count), room: new Float32Array(count), pieces: [] };
}

/** How far the card's edge is below its top at `x`, because of its round corners. */
export function drop(ledge: Pick<Ledge, "w" | "r">, x: number): number {
  const side = Math.min(x, ledge.w - x);
  const { r } = ledge;
  return side < r ? r - Math.sqrt(Math.max(0, r * r - (r - side) ** 2)) : 0;
}

/** Works out `room`: gentle waves up to `height`, tapering towards the corners. `free` says whether the page has
 *  nothing to read just above a place of the edge. */
export function findRoom(ledge: Ledge, height: number, free: (x: number) => boolean) {
  const { w, r, room, heights } = ledge;
  const open = Array.from(room, (_, i) => (free(Math.min(i * STEP, w)) ? 1 : 0));
  for (let i = 0; i < room.length; i++) {
    const x = Math.min(i * STEP, w);
    const taper = Math.min(1, Math.min(x, w - x) / Math.max(1, r * 1.4));
    const waves =
      0.46 + 0.24 * Math.sin(x * 0.031 + w) + 0.16 * Math.sin(x * 0.09 + w * 0.7) + 0.1 * Math.sin(x * 0.27);
    // next to a blocked place the layer slopes down instead of ending in a step
    let near = 1;
    for (let k = -4; k <= 4; k++) if (open[i + k] === 0) near = Math.min(near, Math.abs(k) / 5);
    room[i] = Math.max(0, waves * height * taper * near);
    heights[i] = Math.min(heights[i]!, room[i]!);
  }
}

/** Something of radius `r` comes to rest at `x`. */
export function settle(ledge: Ledge, x: number, r: number) {
  const at = Math.floor(x / STEP);
  for (let k = -3; k <= 3; k++) {
    const i = at + k;
    if (i < 0 || i >= ledge.heights.length) continue;
    const most = ledge.room[i]!;
    if (ledge.heights[i]! < most)
      ledge.heights[i] = Math.min(most, ledge.heights[i]! + r * 0.95 * (1 - Math.abs(k) / 4));
  }
}

/** The layer as it is after a while: nearly full, and uneven. */
export function fill(ledge: Ledge, random: Random = Math.random) {
  for (let i = 0; i < ledge.w * 1.1; i++) settle(ledge, between(2, ledge.w - 2, random), 1.1);
  smooth(ledge, 1);
}

/** The layer slowly evens itself out, without spreading to where it has no room. */
export function smooth(ledge: Ledge, amount: number) {
  const { heights, room } = ledge;
  for (let i = 1; i < heights.length - 1; i++) {
    const middle = (heights[i - 1]! + heights[i + 1]!) / 2;
    heights[i] = Math.min(room[i]!, heights[i]! + (middle - heights[i]!) * Math.min(1, amount));
  }
}

export const mostPieces = (ledge: Ledge) => Math.floor(ledge.w / PIECE_ROOM);

/** A fallen piece lies down on the edge, unless there is no room (words above, a round corner, enough pieces). */
export function lieDown(ledge: Ledge, x: number, size: number, sprite: number, height: number, age = 0): boolean {
  if (ledge.pieces.length >= mostPieces(ledge) || x < ledge.r + size / 2 || x > ledge.w - ledge.r - size / 2)
    return false;
  if (!ledge.room[Math.floor(x / STEP)]) return false;
  if (ledge.pieces.some((piece) => Math.abs(piece.x - x) < (piece.size + size) * 0.45)) return false;
  ledge.pieces.push({ x, size: Math.min(size, height * 2.2), turn: between(1.1, 2), sprite, age });
  return true;
}

export function agePieces(ledge: Ledge, seconds: number) {
  for (const piece of ledge.pieces) piece.age += seconds;
  if (ledge.pieces.some((piece) => piece.age > PIECE_SECONDS))
    ledge.pieces = ledge.pieces.filter((piece) => piece.age <= PIECE_SECONDS);
}

/** Draws what lies on the edge. `q` works in pixels of the page, moved to the canvas's corner. */
export function drawLedge(
  q: CanvasRenderingContext2D,
  ledge: Ledge,
  look: Settle,
  theme: Theme,
  sprites: readonly Sprite[],
  dpr: number,
) {
  if (look.look === "pieces") {
    for (const piece of ledge.pieces) {
      const sprite = sprites[piece.sprite % Math.max(1, sprites.length)];
      if (!sprite) continue;
      q.save();
      q.globalAlpha = 0.95 * Math.max(0, Math.min(1, (PIECE_SECONDS - piece.age) / FADE_SECONDS));
      q.translate(ledge.x + piece.x, ledge.y + drop(ledge, piece.x) - piece.size * 0.22);
      q.scale(1, 0.5); // it lies flat
      q.rotate(piece.turn);
      q.drawImage(sprite, -piece.size / 2, -piece.size / 2, piece.size, piece.size);
      q.restore();
    }
    return;
  }
  const { heights, w } = ledge;
  let highest = 0;
  for (const height of heights) if (height > highest) highest = height;
  const colours = look.colours?.[theme];
  if (highest < 0.3 || !colours?.length) return;
  q.beginPath();
  for (let i = 0; i < heights.length; i++) {
    const x = Math.min(i * STEP, w);
    q.lineTo(ledge.x + x, ledge.y + drop(ledge, x) - heights[i]!);
  }
  for (let i = heights.length - 1; i >= 0; i--) {
    const x = Math.min(i * STEP, w);
    q.lineTo(ledge.x + x, ledge.y + drop(ledge, x) + Math.min(1.6, heights[i]! * 0.35));
  }
  q.closePath();
  const light = q.createLinearGradient(0, ledge.y - Math.max(10, highest), 0, ledge.y + 3);
  colours.forEach((colour, i) => light.addColorStop(colours.length > 1 ? i / (colours.length - 1) : 0, colour));
  q.fillStyle = light;
  const shadow = look.shadow?.[theme];
  if (shadow && shadow.strength > 0) {
    q.save();
    q.shadowColor = rgba(shadow.colour, shadow.strength);
    q.shadowBlur = 4 * dpr;
    q.shadowOffsetY = 1.5 * dpr;
    q.fill();
    q.restore();
  } else q.fill();
}
