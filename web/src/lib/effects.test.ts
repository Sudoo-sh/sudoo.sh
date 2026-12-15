// The extra interface effects (lib/effects.ts): the panel's switches (PANEL_EFFECTS, PANEL_CONFETTI), reduced motion,
// the digits a changing number rolls, and the confetti burst. Run with `npm test`.

// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  applyEffects,
  burstConfetti,
  confettiOn,
  confettiPieces,
  effectsOn,
  rollDigits,
  useEffectsOn,
} from "./effects";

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
    act(() => applyEffects({ on: false, confetti: false }));
    expect(seen.at(-1)).toBe(false);
    act(() => applyEffects({ on: true, confetti: true }));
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

  it("fans out from the far left to the far right, every piece going up at least a little", () => {
    const pieces = confettiPieces(8, ["a"], () => 0.5);
    const xs = pieces.map((p) => p.x);
    expect(xs).toEqual([...xs].sort((a, b) => a - b));
    expect(xs[0]).toBeLessThan(-80);
    expect(xs.at(-1)).toBeGreaterThan(30);
    for (const piece of pieces) expect(piece.y).toBeLessThanOrEqual(-20);
  });

  it("throws a single piece straight up, between 70 and 150 px high, and lets it fall back 40 to 70 px", () => {
    const [low] = confettiPieces(1, ["a"], () => 0.5 - 1e-9);
    const [near] = confettiPieces(1, ["a"], () => 0);
    const [far] = confettiPieces(1, ["a"], () => 0.999999);
    expect(Math.abs(low!.x)).toBeLessThan(1);
    expect(near!.y).toBeGreaterThan(-75);
    expect(far!.y).toBeLessThan(-140);
    expect(near!.fall - near!.y).toBeCloseTo(40);
    expect(far!.fall - far!.y).toBeCloseTo(70, 0);
  });

  it("spins each piece at most a turn either way and starts it within 60 ms", () => {
    const [still] = confettiPieces(1, ["a"], () => 0.5);
    const [late] = confettiPieces(1, ["a"], () => 0.999999);
    const [early] = confettiPieces(1, ["a"], () => 0);
    expect(still!.spin).toBe(0);
    expect(late!.spin).toBeCloseTo(360, 0);
    expect(early!.spin).toBe(-360);
    expect(late!.delay).toBe(60);
    expect(early!.delay).toBe(0);
  });

  it("takes the colours in turn", () => {
    expect(confettiPieces(4, ["a", "b", "c"], () => 0.5).map((p) => p.color)).toEqual(["a", "b", "c", "a"]);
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

  it("bursts from the middle of the element, in the panel's own colours, and goes once every piece has landed", async () => {
    let land!: () => void;
    const landed = new Promise<void>((resolve) => (land = resolve));
    const animate = vi.fn(() => ({ finished: landed, cancel() {} }));
    Element.prototype.animate = animate as unknown as Element["animate"];
    document.documentElement.style.setProperty("--brand", "rgb(1, 2, 3)");
    const button = origin();
    button.getBoundingClientRect = () => ({ left: 100, top: 40, width: 60, height: 20 }) as DOMRect;
    const layer = burstConfetti(button, 6)!;
    expect(layer.className).toBe("confetti");
    expect(layer.style.left).toBe("130px");
    expect(layer.style.top).toBe("50px");
    expect(layer.children).toHaveLength(6);
    const pieces = [...layer.children] as HTMLElement[];
    expect(pieces.map((p) => p.style.background)).toContain("rgb(1, 2, 3)");
    expect(pieces.map((p) => p.style.borderRadius)).toEqual(["50%", "", "", "50%", "", ""]);
    const [frames, timing] = animate.mock.calls[0] as unknown as [Keyframe[], KeyframeAnimationOptions];
    expect(frames.map((f) => f.opacity)).toEqual([1, 1, 0]);
    expect(frames.every((f) => Object.keys(f).every((k) => k === "transform" || k === "opacity"))).toBe(true);
    expect(timing.duration).toBe(900);
    expect(document.body.contains(layer)).toBe(true);
    land();
    await landed;
    await new Promise((resolve) => setTimeout(resolve));
    expect(document.body.contains(layer)).toBe(false);
    document.documentElement.style.removeProperty("--brand");
  });

  it("falls back to the brand's colours when the page has none, and draws nothing without an element", () => {
    Element.prototype.animate = (() => ({ finished: Promise.resolve(), cancel() {} })) as unknown as Element["animate"];
    const layer = burstConfetti(origin(), 3)!;
    expect(([...layer.children] as HTMLElement[]).map((p) => p.style.background)).toEqual([
      "rgb(113, 75, 103)",
      "rgb(46, 158, 107)",
      "rgb(217, 164, 0)",
    ]);
    expect(burstConfetti(null)).toBeNull();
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
