// The extra interface effects (docs/DESIGN.md, Motion, "Extra effects"): small touches on top of the motion system
// (lib/motion.ts), each one where it answers something real. The panel's settings turn them off (PANEL_EFFECTS) and
// the confetti on its own (PANEL_CONFETTI); the session says which (components/Session.tsx calls applyEffects).
// Someone who asks their device for reduced motion never gets them. Off, the page carries data-effects="off" so the
// styles (styles/_effects.scss) leave them out, and the components here draw the plain version.

import { useSyncExternalStore } from "react";
import { reducedMotion } from "./motion";

type Switches = { on: boolean; confetti: boolean };

let switches: Switches = { on: true, confetti: true };
const listeners = new Set<() => void>();
const REDUCE = "(prefers-reduced-motion: reduce)";

/** The panel's switches from the session (missing: an older panel or no session yet, so both on). */
export function applyEffects(effects: Switches | undefined) {
  switches = { on: effects?.on !== false, confetti: effects?.on !== false && effects?.confetti !== false };
  if (typeof document !== "undefined") {
    if (switches.on) delete document.documentElement.dataset.effects;
    else document.documentElement.dataset.effects = "off";
  }
  for (const listener of listeners) listener();
}

/** Whether the extra effects play now: the panel has them on and the device does not ask for reduced motion. */
export function effectsOn(): boolean {
  return switches.on && !reducedMotion();
}

/** Whether a success may throw confetti (PANEL_CONFETTI, only with the effects on). */
export function confettiOn(): boolean {
  return switches.confetti && effectsOn();
}

/** effectsOn, kept up to date (the panel's setting or the device's reduced motion changing). */
export function useEffectsOn(): boolean {
  return useSyncExternalStore(
    (change) => {
      listeners.add(change);
      const list = typeof window !== "undefined" ? window.matchMedia?.(REDUCE) : undefined;
      list?.addEventListener("change", change);
      return () => {
        listeners.delete(change);
        list?.removeEventListener("change", change);
      };
    },
    effectsOn,
    () => switches.on,
  );
}

// ---------------------------------------------------------------- a number rolling to its new value

export type RolledDigit = { char: string; was: string; roll: "up" | "down" | null };

const DIGIT = /\p{Nd}/u;

/** The characters of a number's new text, each with the one that stood in its place before (the two texts lined up
 *  from the right, where the units are) and whether it rolls: only digits that changed, up when the number grew
 *  (`direction` 1) and down when it shrank (-1). Separators and units change in place. */
export function rollDigits(before: string, after: string, direction: number): RolledDigit[] {
  const old = [...before];
  const next = [...after];
  const offset = old.length - next.length;
  return next.map((char, i) => {
    const was = old[i + offset] ?? "";
    const changed = was !== char && DIGIT.test(char);
    return { char, was, roll: changed && direction !== 0 ? (direction > 0 ? "up" : "down") : null };
  });
}

// ---------------------------------------------------------------- confetti

export type ConfettiPiece = { x: number; y: number; fall: number; spin: number; color: string; delay: number };

const MAX_PIECES = 40;

/** Where each piece of a burst flies: up and out to both sides (at most 160 px), then a little back down. */
export function confettiPieces(count: number, colors: string[], random: () => number): ConfettiPiece[] {
  const total = Math.max(0, Math.min(MAX_PIECES, Math.floor(count)));
  return Array.from({ length: total }, (_, i) => {
    // spread evenly over a fan of 140 degrees pointing up, with a little chance in each
    const share = total > 1 ? i / (total - 1) : 0.5;
    const angle = (-160 + share * 140 + (random() - 0.5) * 12) * (Math.PI / 180);
    const reach = 70 + random() * 80;
    const x = Math.max(-160, Math.min(160, Math.cos(angle) * reach));
    const y = Math.min(-20, Math.sin(angle) * reach);
    return {
      x,
      y,
      fall: y + 40 + random() * 30,
      spin: (random() - 0.5) * 720,
      color: colors[i % colors.length]!,
      delay: Math.round(random() * 60),
    };
  });
}

const COLOR_TOKENS = ["--brand", "--positive", "--caution", "--brand-soft"];

/** A small burst of confetti out of `from` (a real success: the first instance ready). Only transform and opacity,
 *  in one fixed layer above the page that removes itself; nothing at all while the confetti is off or the device
 *  asks for reduced motion. */
export function burstConfetti(from: Element | null | undefined, count = 28): HTMLElement | null {
  if (!from || !confettiOn() || typeof document === "undefined") return null;
  const box = from.getBoundingClientRect();
  const style = getComputedStyle(document.documentElement);
  const colors = COLOR_TOKENS.map((name) => style.getPropertyValue(name).trim()).filter(Boolean);
  const layer = document.createElement("div");
  layer.className = "confetti";
  layer.setAttribute("aria-hidden", "true");
  layer.style.left = `${box.left + box.width / 2}px`;
  layer.style.top = `${box.top + box.height / 2}px`;
  const pieces = confettiPieces(count, colors.length ? colors : ["#714b67", "#2e9e6b", "#d9a400"], Math.random);
  const flights = pieces.map((piece, i) => {
    const node = document.createElement("i");
    node.style.background = piece.color;
    if (i % 3 === 0) node.style.borderRadius = "50%";
    layer.append(node);
    return node.animate(
      [
        { transform: "translate(0, 0) rotate(0deg) scale(0.6)", opacity: 1 },
        { transform: `translate(${piece.x}px, ${piece.y}px) rotate(${piece.spin / 2}deg) scale(1)`, opacity: 1 },
        { transform: `translate(${piece.x * 1.1}px, ${piece.fall}px) rotate(${piece.spin}deg) scale(0.9)`, opacity: 0 },
      ],
      { duration: 900, delay: piece.delay, easing: "cubic-bezier(0.23, 1, 0.32, 1)", fill: "both" },
    );
  });
  document.body.append(layer);
  void Promise.allSettled(flights.map((flight) => flight.finished)).then(() => layer.remove());
  return layer;
}
