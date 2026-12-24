// Deep snow on the top edge of a card (settle.deep in a description): it lies thin at first, gets deeper with the
// time it has snowed, makes soft hills, slides down where it is too steep and off the ends of the card. It works on
// the heights of ledge.ts and knows nothing of the page: how much is free above the edge is told (`clear`).

import { drop, STEP, type Ledge } from "./ledge";
import { between, type Random } from "./random";

/** The steepest the snow stands: pixels of height from one place to the next, STEP pixels further. */
export const STEEPEST = 2.5;
/** After it was touched the snow is looked at in every frame for this many seconds, else a few times a second. */
const STIRRED_SECONDS = 2.5;

export interface Deep {
  /** free pixels above each place: up to words, controls or the card above */
  clear: Float32Array;
  /** the highest a heap may be at each place, so that it is never steeper than STEEPEST next to a blocked place */
  most: Float32Array;
  /** how far the snow hangs over the edge, 0 to 1: less where words are just below it */
  hang: Float32Array;
  /** makes each card's hills its own */
  seed: number;
  /** the page around it is known, so there may be snow */
  known: boolean;
  /** seconds for which it is still looked at in every frame */
  stirred: number;
}

export type DeepLedge = Ledge & { deep: Deep };
export const isDeep = (ledge: Ledge): ledge is DeepLedge => ledge.deep !== undefined;

export function deepen(ledge: Ledge, seed: number): DeepLedge {
  const count = ledge.heights.length;
  ledge.deep = {
    clear: new Float32Array(count),
    most: new Float32Array(count),
    hang: new Float32Array(count).fill(1),
    seed,
    known: false,
    stirred: 0,
  };
  return ledge as DeepLedge;
}

export const stir = (ledge: DeepLedge) => void (ledge.deep.stirred = STIRRED_SECONDS);

/** The nearest place of the layer to `x` pixels from the card's side. */
export const placeAt = (ledge: Ledge, x: number) =>
  Math.max(0, Math.min(ledge.heights.length - 1, Math.round(x / STEP)));

/** The snow's surface at `x`, in the window. */
export const surfaceAt = (ledge: Ledge, x: number) => ledge.y + drop(ledge, x) - ledge.heights[placeAt(ledge, x)]!;

/** How deep the snow lies after it has snowed for `seconds`. */
export function depthAfter(seconds: number, first: number, last: number, minutes: number): number {
  const done = Math.max(0, Math.min(1, seconds / Math.max(1, minutes * 60)));
  return first + (Math.max(first, last) - first) * done;
}

/** Works out `most` from `clear` and the deepest allowed; snow with no room left there is gone. */
export function limitDeep(ledge: DeepLedge, deepest: number) {
  const { most, clear } = ledge.deep;
  const last = most.length - 1;
  for (let i = 0; i <= last; i++) most[i] = Math.max(0, Math.min(deepest, clear[i]!));
  for (let i = 1; i <= last; i++) most[i] = Math.min(most[i]!, most[i - 1]! + STEEPEST);
  for (let i = last - 1; i >= 0; i--) most[i] = Math.min(most[i]!, most[i + 1]! + STEEPEST);
  for (let i = 0; i <= last; i++) ledge.heights[i] = Math.min(ledge.heights[i]!, most[i]!);
}

/** Works out `room`, how high falling snow gathers now: soft hills around `depth`, less towards the corners. */
export function rise(ledge: DeepLedge, depth: number) {
  const { room, w, r } = ledge;
  const { most, seed } = ledge.deep;
  for (let i = 0; i < room.length; i++) {
    const x = Math.min(i * STEP, w);
    const side = Math.max(0, Math.min(1, (Math.min(x, w - x) - 2) / Math.max(6, r * 2.4))) ** 0.75;
    const hills =
      0.72 + 0.2 * Math.sin(x * 0.013 + seed) + 0.13 * Math.sin(x * 0.041 + seed * 2) + 0.06 * Math.sin(x * 0.12);
    room[i] = Math.min(most[i]!, depth * side * hills);
  }
}

/** The snow as it is when a card is first seen: what has come down until now. */
export function lay(ledge: DeepLedge, random: Random = Math.random) {
  const { heights, room } = ledge;
  for (let i = 0; i < heights.length; i++) heights[i] = room[i]! * between(0.8, 1, random);
  for (let turn = 0; turn < 3; turn++) even(ledge, 0.5);
}

/** `much` square pixels of snow come down around `x`, spread over `wide` places to each side. Gives back what found no
 *  room. */
export function heap(ledge: DeepLedge, x: number, much: number, wide = 5): number {
  const middle = placeAt(ledge, x);
  const share = (k: number) => 1 - Math.abs(k) / (wide + 1);
  let all = 0;
  for (let k = -wide; k <= wide; k++) all += share(k);
  let left = 0;
  for (let k = -wide; k <= wide; k++) left += put(ledge, middle + k, (much / STEP) * (share(k) / all));
  return left * STEP;
}

/** Adds to the height of one place, as far as there is room; gives back the rest. */
export function put(ledge: DeepLedge, i: number, height: number): number {
  if (i < 0 || i >= ledge.heights.length) return height;
  const fits = Math.max(0, Math.min(height, ledge.deep.most[i]! - ledge.heights[i]!));
  ledge.heights[i] = ledge.heights[i]! + fits;
  return height - fits;
}

function even(ledge: DeepLedge, amount: number) {
  const { heights } = ledge;
  const { most } = ledge.deep;
  for (let i = 1; i < heights.length - 1; i++) {
    const middle = (heights[i - 1]! + heights[i + 1]!) / 2;
    heights[i] = Math.min(most[i]!, heights[i]! + (middle - heights[i]!) * amount);
  }
}

/** Snow falls quietly everywhere: a little, up to the room there is; `pace`: pixels a second it must keep up with. */
export function gatherFalling(ledge: DeepLedge, seconds: number, pace: number, random: Random = Math.random) {
  const { heights, room } = ledge;
  for (let i = 0; i < heights.length; i++) {
    const most = room[i]!;
    if (heights[i]! >= most) continue;
    const speed = Math.max(pace, 0.016 * (1 + most * 0.12)) * between(0.2, 1.8, random);
    heights[i] = Math.min(most, heights[i]! + seconds * speed);
  }
  even(ledge, Math.min(0.5, seconds * 0.35));
}

/** Snow that stands too steep slides down its own slope, and off the ends: `off` is told how much (square pixels)
 *  left on which side. */
export function slump(ledge: DeepLedge, off?: (side: -1 | 1, much: number) => void) {
  const { heights } = ledge;
  for (let i = 0; i < heights.length - 1; i++) {
    const slope = heights[i]! - heights[i + 1]!;
    if (Math.abs(slope) <= STEEPEST) continue;
    const [from, to] = slope > 0 ? [i, i + 1] : [i + 1, i];
    const moves = (Math.abs(slope) - STEEPEST) * 0.32;
    heights[from] = heights[from]! - moves + put(ledge, to, moves);
  }
  for (const side of [-1, 1] as const) {
    const end = side < 0 ? 0 : heights.length - 1;
    const high = heights[end]!;
    if (high <= 1.5) continue;
    heights[end] = high * 0.75;
    off?.(side, high * 0.25 * STEP);
  }
}

/** A card changed its size: its snow goes with it. */
export function carry(from: DeepLedge, to: DeepLedge) {
  const last = from.heights.length - 1;
  const steps = Math.max(1, to.heights.length - 1);
  for (let i = 0; i < to.heights.length; i++) to.heights[i] = from.heights[Math.round((i / steps) * last)]!;
  to.deep.seed = from.deep.seed;
  to.deep.known = from.deep.known;
  // until the page is looked at again, nothing gets higher than it is
  to.deep.most.set(to.heights);
}

/** All the snow on a card, in square pixels. */
export const snowOn = (ledge: Ledge) => ledge.heights.reduce((sum, height) => sum + height, 0) * STEP;
