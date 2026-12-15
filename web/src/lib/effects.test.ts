// The extra interface effects (lib/effects.ts): the panel's switch (PANEL_EFFECTS), reduced motion and the digits a
// changing number rolls. Run with `npm test`.

// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { applyEffects, effectsOn, rollDigits, useEffectsOn } from "./effects";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

/** The device's reduced-motion answer; `change()` tells whoever listens that it changed. */
let reduceNow = false;
const mediaListeners = new Set<() => void>();
function preferReducedMotion(reduce: boolean) {
  reduceNow = reduce;
  window.matchMedia = ((query: string) => ({
    get matches() {
      return reduceNow && query.includes("reduce");
    },
    addEventListener: (_: string, listener: () => void) => mediaListeners.add(listener),
    removeEventListener: (_: string, listener: () => void) => mediaListeners.delete(listener),
  })) as unknown as typeof window.matchMedia;
}
function deviceChanges(reduce: boolean) {
  reduceNow = reduce;
  for (const listener of mediaListeners) listener();
}

beforeEach(() => preferReducedMotion(false));
afterEach(() => {
  applyEffects(undefined);
  document.body.innerHTML = "";
});

describe("the panel's switches", () => {
  it("are on for a panel that says nothing (an older panel, or signed out)", () => {
    applyEffects(undefined);
    expect(effectsOn()).toBe(true);
    expect(document.documentElement.dataset.effects).toBeUndefined();
  });

  it("marks the page when the effects are off, so its styles leave them out", () => {
    applyEffects({ on: false });
    expect(effectsOn()).toBe(false);
    expect(document.documentElement.dataset.effects).toBe("off");
    applyEffects({ on: true });
    expect(document.documentElement.dataset.effects).toBeUndefined();
  });

  it("are off for someone who asks their device for reduced motion, whatever the panel says", () => {
    preferReducedMotion(true);
    applyEffects({ on: true });
    expect(effectsOn()).toBe(false);
  });
});

describe("useEffectsOn", () => {
  function mount() {
    const seen: boolean[] = [];
    function Probe() {
      seen.push(useEffectsOn());
      return null;
    }
    const root = createRoot(document.createElement("div"));
    act(() => root.render(createElement(Probe)));
    return { seen, unmount: () => act(() => root.unmount()) };
  }

  it("follows the panel's switch while the page is open", () => {
    const { seen, unmount } = mount();
    expect(seen.at(-1)).toBe(true);
    act(() => applyEffects({ on: false }));
    expect(seen.at(-1)).toBe(false);
    act(() => applyEffects({ on: true }));
    expect(seen.at(-1)).toBe(true);
    unmount();
  });

  it("follows the device asking for reduced motion, and stops listening once gone", () => {
    const { seen, unmount } = mount();
    act(() => deviceChanges(true));
    expect(seen.at(-1)).toBe(false);
    act(() => deviceChanges(false));
    expect(seen.at(-1)).toBe(true);
    unmount();
    expect(mediaListeners.size).toBe(0);
  });
});

describe("rollDigits", () => {
  it("rolls only the digits that changed, up when the number grew", () => {
    expect(rollDigits("128", "131", 1)).toEqual([
      { char: "1", was: "1", roll: null },
      { char: "3", was: "2", roll: "up" },
      { char: "1", was: "8", roll: "up" },
    ]);
  });

  it("rolls down when the number shrank", () => {
    expect(rollDigits("42%", "40%", -1).map((d) => d.roll)).toEqual([null, "down", null]);
  });

  it("lines the two numbers up from the right, so a new digit arrives on the left", () => {
    expect(rollDigits("99", "100", 1)).toEqual([
      { char: "1", was: "", roll: "up" },
      { char: "0", was: "9", roll: "up" },
      { char: "0", was: "9", roll: "up" },
    ]);
  });

  it("never rolls separators and units, only digits", () => {
    expect(rollDigits("1.5", "2,5", 1).map((d) => d.roll)).toEqual(["up", null, null]);
  });

  it("rolls nothing on a number that did not change, or with no direction", () => {
    expect(rollDigits("7", "7", 0)).toEqual([{ char: "7", was: "7", roll: null }]);
    expect(rollDigits("7", "8", 0)).toEqual([{ char: "8", was: "7", roll: null }]);
  });

  it("rolls digits of other scripts too (Arabic-Indic figures)", () => {
    expect(rollDigits("٣", "٤", 1)[0]!.roll).toBe("up");
  });
});
