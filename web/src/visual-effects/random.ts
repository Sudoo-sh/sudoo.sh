// Small random numbers for the drawing. Frost is drawn again when its card changes size or its text moves: the same
// seed gives the same frost each time.

export type Random = () => number;

/** A repeatable stream of numbers from 0 to 1 (mulberry32). */
export function seeded(seed: number): Random {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Around 0, mostly near it, never beyond 1 either way. */
export const around = (random: Random) => (random() + random() + random() - 1.5) / 1.5;

export const between = (low: number, high: number, random: Random = Math.random) => low + random() * (high - low);

/** "#a1b2c3" as its three numbers. */
export function channels(hex: string): [number, number, number] {
  const value = parseInt(hex.slice(1), 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

export const rgba = (hex: string, alpha: number) =>
  `rgba(${channels(hex).join(",")},${Math.max(0, Math.min(1, alpha))})`;
