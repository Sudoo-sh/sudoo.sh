// Brushing: the pointer passes through the snow, pushes it ahead and throws some of it up.

import { drop, STEP } from "./ledge";
import { placeAt, put, stir, type DeepLedge } from "./deep";
import type { Grains } from "./grains";
import type { Random } from "./random";

const REACH = 3; // places to each side of the pointer

export interface Point {
  x: number;
  y: number;
}

/** The pointer went from `from` to `to` in `seconds`. */
export function brush(
  ledges: readonly DeepLedge[],
  grains: Grains,
  from: Point,
  to: Point,
  seconds: number,
  random: Random = Math.random,
): boolean {
  let moved = false;
  const across = to.x - from.x;
  const way = Math.hypot(across, to.y - from.y);
  if (!(way >= 0.6) || !(seconds > 0)) return moved;
  const speed = Math.abs(across) / seconds;
  const side = Math.sign(across) || 1;
  const push = Math.max(0.05, Math.min(0.9, speed / 900));
  const steps = Math.min(24, Math.ceil(way / 5));
  const low = Math.min(from.y, to.y);
  const high = Math.max(from.y, to.y);
  for (const ledge of ledges) {
    if (high < ledge.y - 60 || low > ledge.y + ledge.r + 6) continue;
    for (let n = 1; n <= steps; n++) {
      const at = from.x + (across * n) / steps - ledge.x;
      if (at < -6 || at > ledge.w + 6) continue;
      const y = from.y + ((to.y - from.y) * n) / steps;
      const edge = ledge.y + drop(ledge, Math.max(0, Math.min(ledge.w, at)));
      if (y > edge + 5 || y < edge - ledge.heights[placeAt(ledge, at)]! - 4) continue;
      pushSnow(ledge, grains, placeAt(ledge, at), edge, side, push, speed, random);
      moved = true;
    }
  }
  return moved;
}

function pushSnow(
  ledge: DeepLedge,
  grains: Grains,
  middle: number,
  edge: number,
  side: number,
  push: number,
  speed: number,
  random: Random,
) {
  const { heights } = ledge;
  for (let k = -REACH; k <= REACH; k++) {
    const i = middle + k;
    if (i < 0 || i >= heights.length || heights[i]! < 0.4) continue;
    const taken = heights[i]! * 0.5 * (1 - Math.abs(k) / (REACH + 1)) * push;
    heights[i] = heights[i]! - taken;
    const to = i + side * (4 + Math.floor(push * 5));
    if (to < 0 || to >= heights.length) {
      const end = side > 0 ? ledge.x + ledge.w : ledge.x;
      grains.spray(end, edge - 2, side, Math.min(260, speed * 0.3), 1 + Math.floor(taken), 2);
    } else {
      const flies = taken * (0.18 + 0.5 * push);
      // what finds no room ahead stays where it was
      heights[i] = heights[i]! + put(ledge, to, taken - flies);
      if (random() < flies * 0.9)
        grains.spray(
          ledge.x + i * STEP,
          edge - heights[i]!,
          side,
          Math.min(420, speed * 0.42),
          1 + Math.floor(flies * 1.4),
          1.9,
        );
    }
  }
  stir(ledge);
}
