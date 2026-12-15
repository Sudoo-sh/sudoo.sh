// The extra interface effects (docs/DESIGN.md, Motion, "Extra effects"): small touches on top of the motion system
// (lib/motion.ts), each one where it answers something real. The panel's setting turns them off (PANEL_EFFECTS);
// the session says which (components/Session.tsx calls applyEffects).
// Someone who asks their device for reduced motion never gets them. Off, the page carries data-effects="off" so the
// styles (styles/_effects.scss) leave them out, and the components here draw the plain version.

import { useSyncExternalStore } from "react";
import { reducedMotion } from "./motion";

type Switches = { on: boolean };

let switches: Switches = { on: true };
const listeners = new Set<() => void>();
const REDUCE = "(prefers-reduced-motion: reduce)";

/** The panel's switch from the session (missing: an older panel or no session yet, so on). */
export function applyEffects(effects: Switches | undefined) {
  switches = { on: effects?.on !== false };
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
