// The colours of a colour plugin (docs/PLUGINS.md section 11, src/sudoo/colour_plugins/): worked out here from the
// panel's accent and the few numbers of the plugin's description, never taken from it as text. Every colour that goes
// to the page is a #rrggbb this file made, and each step is taken back as far as text on it stays readable (READABLE;
// where the panel's own colours give less, no less than they do). styles/_colour-plugins.scss puts them to use.
//
// The panel owns the lightness of everything: k = 0 is the panel's own colour, k = 1 the full colouring, and a number
// of 0.6 in a description at 100 percent is k = 1.

export type Theme = "dark" | "light";
export type Part = "tint" | "glow" | "button" | "glass";
export const THEMES: readonly Theme[] = ["dark", "light"];

/** assets/colours.json, checked by the panel before it gets here. */
export interface Colours {
  format: number;
  name: { en: string; ar: string };
  description?: { en: string; ar: string };
  accent?: string;
  place?: "start" | "center" | "end";
  dark: Record<Part, number>;
  light: Record<Part, number>;
}
export interface ShowingColours {
  id: string;
  colours: Colours;
  /** how strong it is in each theme, in percent of what its author made */
  dark: number;
  light: number;
}

/** WCAG AA for text. */
export const READABLE = 4.5;
const FULL = 0.6;
/** How much of the light is left where the page's own text starts, right under the top bar. */
export const GLOW_AT_TEXT = 0.75;
const NAV_FILL = 0.24;

// ---------------------------------------------------------------- colour arithmetic

type Triple = readonly [number, number, number];
type Lch = { l: number; c: number; h: number };

const channels = (hex: string): Triple => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16)) as never;
const toLinear = (v: number) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4);
const toByte = (v: number) => Math.round(255 * (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055));
const hexOf = (rgb: Triple) =>
  "#" + rgb.map((v) => Math.min(255, Math.max(0, v)).toString(16).padStart(2, "0")).join("");

export function toOklch(hex: string): Lch {
  const [r, g, b] = channels(hex).map(toLinear) as unknown as Triple;
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
  return { l: 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, c: Math.hypot(a, bb), h: Math.atan2(bb, a) };
}

function linearOf({ l, c, h }: Lch): Triple {
  const a = c * Math.cos(h);
  const b = c * Math.sin(h);
  const x = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const y = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const z = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * x - 3.3077115913 * y + 0.2309699292 * z,
    -1.2684380046 * x + 2.6097574011 * y - 0.3413193965 * z,
    -0.0041960863 * x - 0.7034186147 * y + 1.707614701 * z,
  ];
}

/** The colour as #rrggbb; one the screen cannot show loses chroma, never lightness or hue. */
export function toHex(colour: Lch): string {
  const l = Math.min(1, Math.max(0, colour.l));
  const fits = (c: number) => linearOf({ ...colour, l, c }).every((v) => v >= -0.0005 && v <= 1.0005);
  let c = colour.c;
  if (!fits(c)) {
    let low = 0;
    for (let i = 0; i < 16; i++) {
      const middle = (low + c) / 2;
      if (fits(middle)) low = middle;
      else c = middle;
    }
    c = low;
  }
  return hexOf(linearOf({ ...colour, l, c }).map((v) => toByte(Math.min(1, Math.max(0, v)))) as unknown as Triple);
}

/** `amount` of `over` on top of `under`, as the browser blends them. */
export function mix(over: string, under: string, amount: number): string {
  const [a, b] = [channels(over), channels(under)];
  return hexOf(a.map((v, i) => Math.round(v * amount + b[i]! * (1 - amount))) as unknown as Triple);
}

export function contrast(one: string, other: string): number {
  const [a, b] = [one, other].map((hex) => {
    const [r, g, bl] = channels(hex).map(toLinear) as unknown as Triple;
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  }) as [number, number];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

// ---------------------------------------------------------------- the panel's own colours (styles/_tokens.scss)

/** What a colour plugin starts from, and the texts it never changes but has to keep readable. A test compares them with
 *  the tokens. */
export const OWN = {
  dark: {
    primary: "#c79bbd",
    bg: "#141415",
    surface: "#19191b",
    raised: "#232325",
    text: "#ededed",
    "text-2": "#a1a1a6",
    "text-3": "#8e8e94",
    inks: {
      "brand-ink": "#d9b6d0",
      "positive-ink": "#4cc38a",
      negative: "#e5484d",
      caution: "#e0a33d",
      working: "#6c9ef5",
    },
  },
  light: {
    primary: "#714b67",
    bg: "#fafafa",
    surface: "#ffffff",
    raised: "#f4f4f5",
    text: "#171717",
    "text-2": "#525252",
    "text-3": "#6b6b6b",
    inks: {
      "brand-ink": "#5f3d56",
      "positive-ink": "#15803d",
      negative: "#dc2626",
      caution: "#b45309",
      working: "#2563eb",
    },
  },
} as const;

/** Lightness and chroma of the full colouring. */
const TARGET: Record<Theme, Record<"bg" | "surface" | "raised" | "glow" | "text" | "text-2" | "text-3", Triple>> = {
  dark: {
    bg: [0.145, 0.012, 0],
    surface: [0.2, 0.018, 0],
    raised: [0.265, 0.026, 0],
    glow: [0.38, 0.12, 0],
    text: [0.98, 0.006, 0],
    "text-2": [0.77, 0.025, 0],
    "text-3": [0.7, 0.025, 0],
  },
  light: {
    bg: [0.975, 0.008, 0],
    surface: [1, 0, 0],
    raised: [0.945, 0.014, 0],
    glow: [0.91, 0.038, 0],
    text: [0.2, 0.035, 0],
    "text-2": [0.42, 0.035, 0],
    "text-3": [0.5, 0.03, 0],
  },
};
const FILL = { dark: { l: 0.5, more: 0.75 }, light: { l: 0.47, more: 0.45 } } as const;

type Surface = "bg" | "surface" | "raised";
type Text = "text" | "text-2" | "text-3";
const TEXTS: readonly Text[] = ["text", "text-2", "text-3"];

/** The accent the panel has now, as lib/theme.ts puts it on the page. */
export function panelAccent(theme: Theme, brand?: string): string {
  const own = brand && /^#[0-9a-f]{6}$/i.test(brand) && brand.toLowerCase() !== "#714b67";
  return own ? brand.toLowerCase() : OWN[theme].primary;
}

/** The largest step, at most `k`, that `good` accepts; 0, the panel's own colour, always is. */
function reach(k: number, good: (k: number) => boolean): number {
  for (let step = 20; step > 0; step--) if (good((k * step) / 20)) return (k * step) / 20;
  return 0;
}

export interface Palette {
  parts: Part[];
  /** custom property (without its theme) -> #rrggbb or #rrggbbaa */
  colours: Record<string, string>;
}

/** Every colour one theme needs. Pure: the same accent, numbers and strength give the same colours. */
export function palette(theme: Theme, colours: Colours, strength: number, brand?: string): Palette {
  const own = OWN[theme];
  const dark = theme === "dark";
  const panel = panelAccent(theme, brand);
  const accent = toOklch(colours.accent ?? panel);
  // a grey accent has no hue worth using: everything stays grey
  const hue = accent.c < 0.004 ? 0 : accent.h;
  const colourful = accent.c < 0.004 ? 0 : Math.min(1, accent.c / 0.06);
  const amount = (part: Part) => Math.min(1, Math.max(0, (colours[theme][part] * strength) / 100)) / FULL;
  const found: Record<string, string> = {};
  const parts: Part[] = [];

  const towards = (name: keyof (typeof TARGET)["dark"], from: string, k: number) => {
    const start = toOklch(from);
    const [l, c] = TARGET[theme][name];
    const near = Math.min(1, k); // past the full colouring only the colour grows, not the lightness
    return toHex({ l: start.l + (l - start.l) * near, c: c * k * colourful, h: hue });
  };

  // the accent of the texts: the panel's, or the plugin's own made readable on this theme
  let brandText = panel;
  const inks: Record<string, string> = { ...own.inks };
  if (colours.accent) {
    const readable = (l: number, least: number) => {
      const step = dark ? 0.01 : -0.01;
      let at = l;
      const seen = () => toHex({ l: at, c: accent.c, h: hue });
      while (at > 0.1 && at < 0.97 && contrast(seen(), dark ? "#2b2b2e" : "#ececee") < least) at += step;
      return seen();
    };
    brandText = readable(dark ? Math.max(accent.l, 0.72) : Math.min(accent.l, 0.5), READABLE);
    inks["brand-ink"] = readable(toOklch(brandText).l + (dark ? 0.06 : -0.06), READABLE);
    found.brand = brandText;
    found["brand-ink"] = inks["brand-ink"]!;
    found["on-brand"] = contrast("#ffffff", brandText) >= contrast("#141415", brandText) ? "#ffffff" : "#141415";
  }

  const text: Record<Text, string> = { text: own.text, "text-2": own["text-2"], "text-3": own["text-3"] };
  const ground: Record<Surface, string> = { bg: own.bg, surface: own.surface, raised: own.raised };
  /** Whether everything written on `under` reads there, or at least as well as in the panel's own colours. */
  const reads = (under: string, usual: string) =>
    TEXTS.every((name) => contrast(text[name], under) >= READABLE) &&
    [...Object.values(inks), brandText].every(
      (ink) => contrast(ink, under) >= Math.min(READABLE, contrast(ink, usual)),
    );

  const tint = amount("tint");
  if (tint > 0) {
    parts.push("tint");
    for (const name of TEXTS) {
      const k = reach(tint, (step) => {
        const seen = towards(name, own[name], step);
        return [own.bg, own.surface, own.raised].every((under) => contrast(seen, under) >= READABLE);
      });
      text[name] = towards(name, own[name], k);
    }
    for (const name of ["bg", "surface", "raised"] as const) {
      // first a little darker (lighter in light mode) with all its colour, only then with less of it
      reach(tint, (step) =>
        [0, 0.005, 0.01, 0.015, 0.02, 0.025, 0.03].some((less) => {
          const full = toOklch(towards(name, own[name], step));
          const seen = toHex({ ...full, l: full.l + (dark ? -less : less) });
          if (!reads(seen, own[name])) return false;
          ground[name] = seen;
          return true;
        }),
      );
    }
    Object.assign(found, text, ground);
    const line = dark ? "#ffffff" : toHex({ l: 0.35, c: 0.08 * Math.min(1, tint) * colourful, h: hue });
    found.hairline = line + alpha(dark ? 0.08 : 0.11);
    found["hairline-strong"] = line + alpha(dark ? 0.15 : 0.19);
    found.material = mix(dark ? ground.surface : ground.bg, ground.bg, 0.8) + alpha(0.74);
  }

  const glow = amount("glow");
  if (glow > 0) {
    const [l, c] = TARGET[theme].glow;
    const from = toOklch(ground.bg).l;
    const at = (k: number) => toHex({ l: from + (l - from) * k, c: c * k * colourful, h: hue });
    // the coloured texts of a state have a ground of their own at the top of a page; what stands on the bare page is
    // grey, or the accent
    const k = reach(glow, (step) => {
      const under = mix(at(step), ground.bg, GLOW_AT_TEXT);
      return (
        TEXTS.every((name) => contrast(text[name], under) >= READABLE) &&
        [brandText, inks["brand-ink"]!].every(
          (ink) => contrast(ink, under) >= Math.min(READABLE, contrast(ink, own.bg)),
        )
      );
    });
    if (k > 0) {
      parts.push("glow");
      found.glow = at(k);
    }
  }

  const button = amount("button");
  if (button > 0) {
    parts.push("button");
    const { l, more } = FILL[theme];
    let at: number = l;
    const seen = () => toHex({ l: at, c: accent.c * (1 + more * button), h: hue });
    while (contrast("#ffffff", seen()) < READABLE) at -= 0.01;
    found.fill = seen();
    found["fill-hover"] = mix("#000000", found.fill, 0.12);
    const share = reach(1, (step) => {
      const under = mix(found.fill!, ground.surface, NAV_FILL * step);
      return TEXTS.every((name) => contrast(text[name], under) >= READABLE);
    });
    found.nav = mix(found.fill, ground.surface, NAV_FILL * share);
  }

  const glass = amount("glass");
  if (glass > 0) {
    parts.push("glass");
    found.bar = ground.bg + alpha(Math.max(0.4, 1 - 0.55 * glass));
    found.side = ground.bg + alpha(Math.max(0.55, 1 - 0.38 * glass));
  }
  return { parts, colours: found };
}

const alpha = (share: number) =>
  Math.round(share * 255)
    .toString(16)
    .padStart(2, "0");

// ---------------------------------------------------------------- on the page

const PREFIX = "--cp-";

/** Put the colours on the page, or take them off (null): custom properties for both themes, and data-colours on <html>
 *  naming the parts that are on, so that the style sheet follows the theme by itself. */
export function applyColours(showing: ShowingColours | null, brand?: string) {
  const root = document.documentElement;
  for (const name of [...root.style]) if (name.startsWith(PREFIX)) root.style.removeProperty(name);
  if (!showing) {
    delete root.dataset.colours;
    return;
  }
  const words: string[] = [`at-${showing.colours.place ?? "center"}`];
  for (const theme of THEMES) {
    const strength = showing[theme];
    if (strength <= 0) continue;
    const { parts, colours } = palette(theme, showing.colours, strength, brand);
    words.push(...parts.map((part) => `${theme}-${part}`));
    if (colours.brand) words.push(`${theme}-accent`);
    for (const [name, value] of Object.entries(colours)) root.style.setProperty(`${PREFIX}${theme}-${name}`, value);
  }
  root.dataset.colours = words.join(" ");
}
