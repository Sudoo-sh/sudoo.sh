// Which cards an effect may use. A card offers itself with useEffectSurface, spread on its element:
//
//   <section className="card" {...useEffectSurface("frost")}>
//
// "ledge": things may settle on its top edge; "frost": its corners may grow frost too. Nothing is added to the page
// while no effect shows, so a page without an effect is exactly the page it was. Only a few large, calm cards offer
// themselves: never dialogs, menus, logs, terminals or tables of figures.

import { useSyncExternalStore } from "react";

export type SurfaceKind = "ledge" | "frost";
export const SURFACE = "data-effect-surface";

let showing = false;
const listeners = new Set<() => void>();

/** Said by the running effect (VisualEffect.tsx) when it starts and when it is gone. */
export function setEffectShowing(value: boolean) {
  if (showing === value) return;
  showing = value;
  for (const listener of listeners) listener();
}

const follow = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export function useEffectSurface(kind: SurfaceKind): { [SURFACE]?: SurfaceKind } {
  const on = useSyncExternalStore(
    follow,
    () => showing,
    () => false,
  );
  return on ? { [SURFACE]: kind } : {};
}
