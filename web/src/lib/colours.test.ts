// @vitest-environment jsdom
// A colour plugin's colours: text stays readable (WCAG 4.5:1) whatever a description, a strength or BRAND_COLOR gives,
// and nothing but colours made here reaches the page.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import evening from "@/demo/backend/colours/evening-glow.json";
import {
  applyColours,
  contrast,
  GLOW_AT_TEXT,
  mix,
  OWN,
  palette,
  panelAccent,
  READABLE,
  THEMES,
  toHex,
  toOklch,
  type Colours,
  type Theme,
} from "./colours";

const EVENING = evening as Colours;
const ACCENTS = [
  undefined, // the panel's own plum
  "#c79bbd",
  "#ff0000",
  "#00ff00",
  "#0000ff",
  "#ffff00",
  "#00ffff",
  "#ff00ff",
  "#0f766e",
  "#1d4ed8",
  "#f59e0b",
  "#808080",
  "#000000",
  "#ffffff",
];
const each = (value: number) => ({ tint: value, glow: value, button: value, glass: value });
const with_ = (value: number, accent?: string): Colours => ({
  ...EVENING,
  ...(accent && { accent }),
  dark: each(value),
  light: each(value),
});

/** Every pair of a text and what it can stand on, with the ratio it must have. */
function* pairs(theme: Theme, colours: Colours, strength: number, brand?: string) {
  const own = OWN[theme];
  const { colours: found } = palette(theme, colours, strength, brand);
  const ground = {
    bg: found.bg ?? own.bg,
    surface: found.surface ?? own.surface,
    raised: found.raised ?? own.raised,
  };
  const texts = ["text", "text-2", "text-3"] as const;
  const grey = Object.fromEntries(texts.map((name) => [name, found[name] ?? own[name]]));
  const accent = found.brand ?? panelAccent(theme, brand);
  const accents = { accent, "brand-ink": found["brand-ink"] ?? own.inks["brand-ink"] };
  for (const [under, colour] of Object.entries(ground)) {
    for (const [name, ink] of Object.entries(grey)) yield [`${name} on ${under}`, ink, colour, READABLE] as const;
    for (const [name, ink] of Object.entries({ ...own.inks, ...accents })) {
      const usual = contrast(ink, own[under as keyof typeof ground]);
      yield [`${name} on ${under}`, ink, colour, Math.min(READABLE, usual)] as const;
    }
  }
  if (found.glow) {
    const lit = mix(found.glow, ground.bg, GLOW_AT_TEXT);
    for (const [name, ink] of Object.entries(grey)) yield [`${name} in the light`, ink, lit, READABLE] as const;
    for (const [name, ink] of Object.entries(accents))
      yield [`${name} in the light`, ink, lit, Math.min(READABLE, contrast(ink, own.bg))] as const;
  }
  if (found.fill) {
    yield ["the main button", "#ffffff", found.fill, READABLE] as const;
    yield ["the main button, hovered", "#ffffff", found["fill-hover"]!, READABLE] as const;
    for (const [name, ink] of Object.entries(grey))
      yield [`${name} on the open page`, ink, found.nav!, READABLE] as const;
  }
}

describe("text stays readable", () => {
  for (const accent of ACCENTS)
    it(`with the accent ${accent ?? "of the panel"}`, () => {
      const low: string[] = [];
      for (const theme of THEMES)
        for (const strength of [1, 10, 60, 100, 150])
          for (const [what, colours, brand] of [
            ["the first pack", EVENING, accent],
            ["the most a description can ask, BRAND_COLOR", with_(1), accent],
            ["the most, its own accent", with_(1, accent), undefined],
            ["a little, its own accent", with_(0.05, accent), "#f59e0b"],
          ] as const)
            for (const [pair, ink, under, least] of pairs(theme, colours, strength, brand))
              if (contrast(ink, under) < least - 0.001)
                low.push(`${theme} ${strength}% ${what}: ${pair} ${contrast(ink, under).toFixed(2)}`);
      expect(low).toEqual([]);
    });

  it("in every mixture of the four numbers", () => {
    for (const theme of THEMES)
      for (let bits = 0; bits < 16; bits++) {
        const parts = { tint: bits & 1, glow: (bits >> 1) & 1, button: (bits >> 2) & 1, glass: (bits >> 3) & 1 };
        for (const [pair, ink, under, least] of pairs(theme, { ...EVENING, [theme]: parts }, 100))
          expect(contrast(ink, under), `${theme} ${bits} ${pair}`).toBeGreaterThanOrEqual(least - 0.001);
      }
  });
});

describe("the colouring", () => {
  it("starts from the panel's own colours, as the style sheet has them", () => {
    const tokens = readFileSync(resolve(__dirname, "../styles/_tokens.scss"), "utf8");
    const [light, dark] = [tokens.slice(0, tokens.indexOf("@mixin dark")), tokens.slice(tokens.indexOf("@mixin dark"))];
    for (const [theme, source] of [
      ["light", light],
      ["dark", dark],
    ] as const) {
      const { inks, ...rest } = OWN[theme];
      for (const [name, value] of Object.entries({ ...rest, ...inks })) {
        const given = new RegExp(`--${name}: ([^;]+);`).exec(source!)?.[1];
        expect([theme, name, given]).toEqual([theme, name, given === "var(--positive)" ? given : value]);
      }
    }
  });

  it("follows the accent, and is weaker in light mode", () => {
    const hue = (hex: string) => Math.round((toOklch(hex).h * 180) / Math.PI);
    const blue = palette("dark", EVENING, 100, "#1d4ed8").colours;
    expect(Math.abs(hue(blue.fill!) - hue("#1d4ed8"))).toBeLessThan(4);
    const [dark, light] = THEMES.map((theme) => palette(theme, EVENING, 100).colours);
    expect(toOklch(dark!.glow!).c).toBeGreaterThan(0.06);
    expect(toOklch(light!.glow!).c).toBeLessThan(0.025);
    expect(toOklch(light!.bg!).c).toBeLessThan(0.006);
  });

  it("stays grey for a grey accent", () => {
    for (const [name, value] of Object.entries(palette("dark", with_(1), 100, "#808080").colours))
      expect(toOklch(value).c, name).toBeLessThan(0.002);
  });

  it("changes nothing for a part at 0", () => {
    expect(palette("dark", with_(0), 100)).toEqual({ parts: [], colours: {} });
  });

  it("goes there and back without changing a colour", () => {
    for (const hex of ["#714b67", "#c79bbd", "#141415", "#fafafa", "#00ff00"]) expect(toHex(toOklch(hex))).toBe(hex);
  });
});

describe("on the page", () => {
  const root = document.documentElement;
  afterEach(() => applyColours(null));
  const names = () => [...root.style].filter((name) => name.startsWith("--cp-"));

  it("sets nothing but colours made here", () => {
    applyColours({ id: "x", colours: { ...EVENING, place: "end" }, dark: 100, light: 100 });
    expect(root.dataset.colours!.split(" ").sort()).toEqual(
      ["at-end", ...THEMES.flatMap((theme) => ["button", "glass", "glow", "tint"].map((p) => `${theme}-${p}`))].sort(),
    );
    expect(names().length).toBeGreaterThan(20);
    for (const name of names()) expect(root.style.getPropertyValue(name)).toMatch(/^#[0-9a-f]{6}([0-9a-f]{2})?$/);
    expect(root.style.getPropertyValue("--primary")).toBe("");
  });

  it("leaves a theme alone at strength 0, and takes everything off again", () => {
    applyColours({ id: "x", colours: EVENING, dark: 100, light: 0 });
    expect(names().some((name) => name.startsWith("--cp-light-"))).toBe(false);
    expect(root.dataset.colours).not.toContain("light");
    applyColours(null);
    expect(names()).toEqual([]);
    expect(root.dataset.colours).toBeUndefined();
  });

  it("brings its own accent only when the description names one", () => {
    applyColours({ id: "x", colours: { ...EVENING, accent: "#1d4ed8" }, dark: 100, light: 100 });
    expect(root.dataset.colours).toContain("dark-accent");
    expect(root.style.getPropertyValue("--cp-light-brand")).toMatch(/^#/);
  });
});
