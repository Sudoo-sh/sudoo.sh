// The frost of a visual effect lies behind the content of a card (styles/_visual-effects.scss). A solid colour inside
// the card hides it, so the colours that answer a hand must let it through while the card carries an effect.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { compile } from "sass";
import { describe, expect, it } from "vitest";

const styles = (file: string) => resolve(__dirname, file);
const css = compile(styles("main.scss")).css;
const globals = readFileSync(styles("globals.css"), "utf8");

/** What the cards that carry an effect are made of: the Overview's, a project's and a build's. */
const INSIDE = /\.(ov|pl|bh|chart)-/;
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(([, selector, body]) => ({
  selector: selector!.trim(),
  body: body!,
}));
const surface = rules.find(({ selector }) => selector === "[data-effect-surface] > *")?.body ?? "";
const valueOf = (body: string, name: string) => new RegExp(`(?:^|[;\\s])${name}:\\s*([^;]+)`).exec(body)?.[1]?.trim();
const seeThrough = (value: string) => /^(none|transparent|inherit)$|transparent\)$|\/ 0?\.\d+\)$/.test(value);

/** --raised, and every name that only stands for it. */
const tints = ["--raised", ...[...globals.matchAll(/(--[a-z-]+): var\(--raised\);/g)].map(([, name]) => name!)];

describe("a card that carries an effect", () => {
  it("gives its parts a tint for --raised and for every name of it", () => {
    expect(tints.length).toBeGreaterThan(1);
    expect(seeThrough(valueOf(surface, "--raised") ?? "")).toBe(true);
    for (const name of tints.slice(1)) expect([name, valueOf(surface, name)]).toEqual([name, "var(--raised)"]);
  });

  it("has no hover colour that hides the frost", () => {
    const hovered = rules
      .filter(({ selector }) => INSIDE.test(selector) && selector.includes(":hover"))
      .map(({ selector, body }) => ({ selector, value: valueOf(body, "background(?:-color)?") }))
      .filter(({ value }) => value);
    expect(hovered.map(({ selector }) => selector)).toContain(".ov-tile.link:hover");
    const solid = hovered.filter(
      ({ value }) =>
        !seeThrough(value!) && !tints.includes(value!.replace(/^var\((.*)\)$/, "$1")) && value !== "var(--hairline)",
    );
    expect(solid).toEqual([]);
  });
});
