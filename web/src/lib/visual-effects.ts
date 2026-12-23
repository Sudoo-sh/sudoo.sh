// The visual effect of the panel (docs/PLUGINS.md section 10) as one person has it: which one shows, and their own
// choice of seeing it move, seeing it still, or not at all. The drawing itself is in visual-effects/ and loads only
// when it is needed. (The interface effects of PANEL_EFFECTS are another thing: lib/effects.ts.)

import { useSession } from "@/api/queries";
import { oneOf, usePreference, usePreferencesReady } from "./preferences";

export type EffectChoice = "on" | "paused" | "off";
const CHOICES = ["on", "paused", "off"] as const;

export function useVisualEffect() {
  const { data: session } = useSession();
  const panel = session?.visual_effects ?? null; // missing from older panels, null for clients
  const [choice, setChoice] = usePreference<EffectChoice>(
    "visual_effects",
    panel?.default === false ? "off" : "on",
    oneOf<EffectChoice>(CHOICES),
  );
  const ready = usePreferencesReady(); // nothing moves before the person's choice is known
  return { showing: panel?.showing ?? null, choice, setChoice, ready };
}
