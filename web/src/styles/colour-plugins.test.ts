// The style sheet of colour plugins: nothing of it applies without data-colours on <html>, every colour it reads is one
// lib/colours.ts makes, and the colours with a meaning of their own are not touched.
import { resolve } from "node:path";
import { compile } from "sass";
import { describe, expect, it } from "vitest";
import evening from "@/demo/backend/colours/evening-glow.json";
import { palette, THEMES, type Colours } from "@/lib/colours";

const css = compile(resolve(__dirname, "_colour-plugins.scss")).css;
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map(([, selector, body]) => ({ selector: selector!.trim(), body: body! }))
  .filter(({ selector }) => !selector.startsWith("@"));

describe("the style sheet", () => {
  it("applies only while colours are on, except for the pictures on the Plugins page", () => {
    const loose = rules.flatMap(({ selector }) => selector.split(",\n")).filter((one) => !one.includes("data-colours"));
    expect(loose.length).toBeGreaterThan(0);
    for (const one of loose) expect(one.trim()).toMatch(/^\.colour-/);
  });

  it("reads only what lib/colours.ts sets", () => {
    const made = new Set(["--cp-x"]);
    for (const theme of THEMES)
      for (const name of Object.keys(palette(theme, { ...(evening as Colours), accent: "#1d4ed8" }, 100).colours))
        made.add(`--cp-${theme}-${name}`);
    const read = new Set([...css.matchAll(/var\((--cp-[a-z0-9-]+)/g)].map(([, name]) => name!));
    expect([...read].filter((name) => !made.has(name))).toEqual([]);
    expect([...made].filter((name) => !read.has(name))).toEqual([]);
  });

  it("leaves logs, the shell, the flame graph, states and charts alone", () => {
    const set = [...css.matchAll(/^\s*(--[a-z0-9-]+):/gm)].map(([, name]) => name!);
    expect(set.length).toBeGreaterThan(5);
    for (const name of set)
      expect(name).not.toMatch(/^--(log|shell|flame|series|positive|negative|caution|working|idle)/);
  });
});
