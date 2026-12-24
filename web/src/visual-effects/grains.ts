// Loose snow: what a brush, a landing or a burst throws up. It flies, falls and lies down on the next card below.

import { drop } from "./ledge";
import { heap, stir, surfaceAt, type DeepLedge } from "./deep";
import { between, type Random } from "./random";

const FALL = 630; // pixels a second, each second
const LONGEST_SECONDS = 4;

export interface Grain {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  alpha: number;
  age: number;
}

export interface Grains {
  readonly all: Grain[];
  /** the most at once; fewer when frames are slow */
  limit: number;
  /** thrown to one side (-1 or 1) with `force` pixels a second */
  spray(x: number, y: number, side: number, force: number, count: number, size?: number): void;
  /** in all directions, from something of radius `r` */
  puff(x: number, y: number, r: number, vx?: number): void;
  step(seconds: number, ledges: readonly DeepLedge[], bottom: number): void;
  clear(): void;
}

export function createGrains(limit: number, random: Random = Math.random): Grains {
  const all: Grain[] = [];
  const add = (x: number, y: number, vx: number, vy: number, r: number, alpha: number) =>
    void all.push({ x, y, vx, vy, r, alpha, age: 0 });
  const some = (low: number, high: number) => between(low, high, random);
  const grains: Grains = {
    all,
    limit,
    spray(x, y, side, force, count, size = 1.6) {
      for (let i = 0; i < count && all.length < grains.limit; i++)
        add(
          x + some(-3, 3),
          y + some(-3, 2),
          side * force * some(0.2, 1) + some(-26, 26),
          -some(0.15, 0.7) * (40 + Math.abs(force) * 0.55),
          some(0.35, size * 0.8),
          some(0.45, 1),
        );
    },
    puff(x, y, r, vx = 0) {
      const count = Math.min(90, 10 + r * 3.2);
      for (let i = 0; i < count && all.length < grains.limit; i++) {
        const way = some(-Math.PI, 0);
        const speed = some(20, 90 + r * 8);
        add(
          x + Math.cos(way) * r * some(0, 0.8),
          y + Math.sin(way) * r * some(0, 0.8),
          Math.cos(way) * speed + vx * 0.22,
          Math.sin(way) * speed * 0.9,
          some(0.6, 1.1 + r * 0.09),
          some(0.6, 1),
        );
      }
    },
    step(seconds, ledges, bottom) {
      for (let i = all.length; i--;) {
        const grain = all[i]!;
        const before = grain.y;
        grain.age += seconds;
        grain.vy += FALL * seconds;
        grain.vx *= 1 - Math.min(1, 1.4 * seconds);
        grain.x += grain.vx * seconds;
        grain.y += grain.vy * seconds;
        if (grain.y > bottom + 8 || grain.age > LONGEST_SECONDS || lands(grain, before, ledges)) {
          all[i] = all[all.length - 1]!;
          all.pop();
        }
      }
    },
    clear: () => void (all.length = 0),
  };
  return grains;
}

function lands(grain: Grain, before: number, ledges: readonly DeepLedge[]): boolean {
  if (grain.vy <= 0) return false;
  for (const ledge of ledges) {
    const x = grain.x - ledge.x;
    if (x <= 1 || x >= ledge.w - 1 || before > ledge.y + drop(ledge, x) + 3) continue;
    const top = surfaceAt(ledge, x);
    if (before > top + 3 || grain.y < top) continue;
    heap(ledge, x, grain.r * grain.r * 2.6, 2);
    stir(ledge);
    return true;
  }
  return false;
}
