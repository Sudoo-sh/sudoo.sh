// A visual effect's description as the panel sends it: already checked, field by field, by the panel
// (src/sudoo/visual_effects/format.py; the format is in docs/PLUGINS.md section 10). It holds numbers, names and
// colours only.

export type Theme = "light" | "dark";
export type Themed<T> = Record<Theme, T>;
export type Range = [number, number];
export type Shape = "dot" | "flake" | "leaf" | "petal" | "streak" | "star" | "image";
export type Corner = "top-start" | "top-end" | "bottom-start" | "bottom-end";

export interface Layer {
  shape: Shape;
  image?: string;
  /** pixels across, from the smallest and furthest to the largest and nearest */
  size: Range;
  /** pixels a second, downwards */
  speed: Range;
  /** particles per million square pixels */
  density: number;
  colours?: Themed<string[]>;
  opacity?: Range;
  sway?: number;
  wind?: Range;
  spin?: Range;
}

export interface Mark {
  colour: string;
  strength: number;
}

export interface Settle {
  on: boolean;
  look?: "layer" | "pieces";
  height?: number;
  colours?: Themed<string[]>;
  shadow?: Themed<Mark>;
}

export interface Growth {
  on: boolean;
  corners?: Corner[];
  extent?: number;
  density?: number;
  sheen?: Themed<Mark>;
  rim?: Themed<Mark>;
  cracks?: Themed<Mark>;
  crystals?: Themed<Mark>;
}

export interface Effect {
  format: number;
  name: { en: string; ar: string };
  description?: { en: string; ar: string };
  dates?: { from: string; to: string };
  particles: Layer[];
  settle?: Settle;
  growth?: Growth;
}

export interface Limits {
  particles: number;
  frame_ms: number;
}

/** GET /visual-effects/current */
export interface CurrentEffect {
  id: string;
  revision: string;
  effect: Effect;
  images: Record<string, string>;
  strength: number;
  limits: Limits;
}

/** "on": it moves. "held": it stops where it is. "still": settled snow and frost, nothing falling (paused, or the
 *  device asks for less motion). */
export type Mode = "on" | "held" | "still";
