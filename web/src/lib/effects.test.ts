// The extra interface effects (lib/effects.ts): the panel's switches (PANEL_EFFECTS, PANEL_CONFETTI), reduced motion,
// the digits a changing number rolls, and the confetti burst. Run with `npm test`.

// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyEffects, burstConfetti, confettiOn, confettiPieces, effectsOn, rollDigits } from "./effects";

function preferReducedMotion(reduce: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: reduce && query.includes("reduce"),
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => preferReducedMotion(false));
afterEach(() => {
  applyEffects(undefined);
  document.body.innerHTML = "";
});

describe("the panel's switches", () => {
  it("are on, confetti too, for a panel that says nothing (an older panel, or signed out)", () => {
    applyEffects(undefined);
    expect(effectsOn()).toBe(true);
    expect(confettiOn()).toBe(true);
    expect(document.documentElement.dataset.effects).toBeUndefined();
  });

  it("marks the page when the effects are off, so its styles leave them out, and the confetti goes with them", () => {
    applyEffects({ on: false, confetti: true });
    expect(effectsOn()).toBe(false);
    expect(confettiOn()).toBe(false);
    expect(document.documentElement.dataset.effects).toBe("off");
    applyEffects({ on: true, confetti: true });
    expect(document.documentElement.dataset.effects).toBeUndefined();
  });

  it("can turn the confetti off on its own", () => {
    applyEffects({ on: true, confetti: false });
    expect(effectsOn()).toBe(true);
    expect(confettiOn()).toBe(false);
  });

  it("are off for someone who asks their device for reduced motion, whatever the panel says", () => {
    preferReducedMotion(true);
    applyEffects({ on: true, confetti: true });
    expect(effectsOn()).toBe(false);
    expect(confettiOn()).toBe(false);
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

describe("confettiPieces", () => {
  it("throws a small burst upwards, each piece in a colour from the given ones", () => {
    const pieces = confettiPieces(24, ["a", "b"], () => 0.5);
    expect(pieces).toHaveLength(24);
    for (const piece of pieces) {
      expect(["a", "b"]).toContain(piece.color);
      expect(piece.y).toBeLessThan(0); // up, then falling back a little
      expect(piece.fall).toBeGreaterThan(piece.y);
      expect(Math.abs(piece.x)).toBeLessThanOrEqual(160);
    }
  });

  it("spreads the pieces to both sides", () => {
    const pieces = confettiPieces(10, ["a"], Math.random);
    expect(pieces.some((p) => p.x < 0)).toBe(true);
    expect(pieces.some((p) => p.x > 0)).toBe(true);
  });

  it("is never more than a small burst", () => {
    expect(confettiPieces(500, ["a"], Math.random)).toHaveLength(40);
    expect(confettiPieces(-3, ["a"], Math.random)).toHaveLength(0);
  });
});

describe("burstConfetti", () => {
  const origin = () => {
    const button = document.createElement("button");
    document.body.append(button);
    return button;
  };

  it("draws its pieces in one layer that removes itself", () => {
    const animate = vi.fn(() => ({ finished: Promise.resolve(), cancel() {} }));
    Element.prototype.animate = animate as unknown as Element["animate"];
    const layer = burstConfetti(origin());
    expect(layer).not.toBeNull();
    expect(layer!.getAttribute("aria-hidden")).toBe("true");
    expect(layer!.children.length).toBeGreaterThan(10);
    expect(animate).toHaveBeenCalled();
  });

  it("draws nothing while the confetti is off or the device asks for reduced motion", () => {
    applyEffects({ on: true, confetti: false });
    expect(burstConfetti(origin())).toBeNull();
    applyEffects(undefined);
    preferReducedMotion(true);
    expect(burstConfetti(origin())).toBeNull();
    expect(document.querySelector(".confetti")).toBeNull();
  });
});
