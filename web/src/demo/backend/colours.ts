// Colour plugins in the demo (src/sudoo/colour_plugins/): Evening glow in the marketplace, installed and turned on as
// on a real panel. The panel keeps its own colours until the visitor turns it on.

import type { ColoursItem, InstalledPlugin } from "@/api/types";
import type { Colours, ShowingColours } from "@/lib/colours";
import evening from "./colours/evening-glow.json";
import { plugins } from "./state";

export const COLOURS: Record<string, Colours> = { "com.sudoo.colours-evening-glow": evening as Colours };

interface Choice {
  dark?: number;
  light?: number;
  turnedOnAt: number;
}
const choices = new Map<string, Choice>();
const choice = (id: string): Choice => choices.get(id) ?? { turnedOnAt: 0 };

/** The demo opened with ?colours=evening-glow starts with these colours installed and on, to show or photograph them. */
export function startWithColours(search: string) {
  const id = `com.sudoo.colours-${new URLSearchParams(search).get("colours")}`;
  const colours = COLOURS[id];
  if (!colours || plugins.some((plugin) => plugin.id === id)) return;
  plugins.push({
    id,
    name: colours.name.en,
    version: "1.0.0",
    type: "colours",
    tier: "free",
    description: colours.description?.en ?? "",
    publisher: { name: "Sudoo.sh", slug: "sudoo", verified: true, official: true },
    permissions: [],
    enabled: true,
    status: "active",
    loaded: true,
    restart_pending: false,
    licence: null,
    latest_version: "1.0.0",
    update_available: false,
    installed_at: new Date().toISOString(),
    installed_by: "sara",
  });
  coloursTurnedOn(id);
}

type Read = (key: string) => unknown;
const strengths = (id: string, read: Read) => ({
  dark: choice(id).dark ?? Number(read("colour_plugins_dark") ?? 100),
  light: choice(id).light ?? Number(read("colour_plugins_light") ?? 100),
});

export function coloursTurnedOn(id: string) {
  if (COLOURS[id]) choices.set(id, { ...choice(id), turnedOnAt: Date.now() });
}

function shown(read: Read): InstalledPlugin | null {
  if (read("colour_plugins") === false) return null;
  const on = plugins.filter((plugin) => COLOURS[plugin.id] && plugin.enabled);
  return on.sort((a, b) => choice(b.id).turnedOnAt - choice(a.id).turnedOnAt)[0] ?? null;
}

export function coloursSummary(read: Read): { showing: ShowingColours | null; default: boolean } {
  const id = shown(read)?.id;
  return {
    showing: id ? { id, colours: COLOURS[id]!, ...strengths(id, read) } : null,
    default: read("colour_plugins_default") !== false,
  };
}

export function colourItems(read: Read): ColoursItem[] {
  const showing = shown(read)?.id;
  return Object.entries(COLOURS).map(([id, colours]) => {
    const plugin = plugins.find((p) => p.id === id);
    const on = read("colour_plugins") === false ? "not_allowed" : showing === id ? "showing" : "behind";
    return {
      id,
      name: colours.name,
      version: plugin?.version ?? "1.0.0",
      publisher: { name: "Sudoo.sh", slug: "sudoo", verified: true, official: true },
      tier: "free",
      installed: !!plugin,
      on: !!plugin?.enabled,
      status: !plugin ? "available" : plugin.enabled ? on : "off",
      ...strengths(id, read),
      colours,
    };
  });
}

export function configureColours(id: string, body: Record<string, unknown>, read: Read): ColoursItem | null {
  if (!plugins.some((plugin) => plugin.id === id && COLOURS[id])) return null;
  const next = { ...choice(id) };
  if (typeof body.dark === "number") next.dark = body.dark;
  if (typeof body.light === "number") next.light = body.light;
  choices.set(id, next);
  return colourItems(read).find((item) => item.id === id) ?? null;
}
