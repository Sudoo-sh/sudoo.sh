// What a plugin's card offers and says, as plain rules: the action for its state, the work under way on it, why an
// effect that is on may not be seen, and which suggestions are worth a place of their own.

import type { CatalogPlugin, InstalledPlugin, Job, Recommendation, VisualEffectItem } from "@/api/types";
import type { EffectChoice } from "./visual-effects";

export type Verb = "installed" | "updated" | "uninstalled" | "turned_on";
export type Stage = "running" | "restarting" | "done" | "failed";

export interface Work {
  verb: Verb;
  /** null for the moment between the press and the panel's answer */
  job: string | null;
  /** whether the panel restarts afterwards (a visual effect is only data: it does not) */
  restarts: boolean;
  stage: Stage;
}
export type Works = Readonly<Record<string, Work>>;

/** GET /plugins/work: a plugin job that waits or runs now, whoever started it. */
export interface WorkItem {
  plugin: string;
  restarts: boolean;
  job: Job;
}

const VERB_OF: Record<string, Verb> = { "plugin-uninstall": "uninstalled" };

/** The work known here together with what the panel reports: a page loaded again, or opened by someone else, shows
 *  the same. What this page started itself stays as it is. */
export function adopted(works: Works, reported: WorkItem[], installed: InstalledPlugin[]): Works {
  const fresh = reported.filter(({ plugin, job }) => {
    const known = works[plugin];
    return !known || (known.stage === "failed" && known.job !== job.id);
  });
  if (!fresh.length) return works;
  const found = fresh.map(({ plugin, restarts, job }): [string, Work] => [
    plugin,
    {
      verb: VERB_OF[job.kind] ?? (installed.some((p) => p.id === plugin) ? "updated" : "installed"),
      job: job.id,
      restarts,
      stage: "running",
    },
  ]);
  return { ...works, ...Object.fromEntries(found) };
}

export const underWay = (work: Work | undefined) => work?.stage === "running" || work?.stage === "restarting";

/** The panel restarts once, after the last plugin job: wait for it only when none runs any more. */
export const readyToRestart = (works: Works) =>
  Object.values(works).some((work) => work.stage === "restarting") &&
  !Object.values(works).some((work) => work.stage === "running");

export type CardState =
  | "working"
  | "restarting"
  | "done"
  | "failed"
  | "install"
  | "repair"
  | "update"
  | "turn_on"
  | "turn_off"
  | "buy"
  | "renew"
  | "installed"
  | "incompatible"
  | "coming_soon";

/** What a card's button is: one answer for the marketplace, the suggestions and the plugin's own window. */
export function cardState(
  plugin: Pick<CatalogPlugin, "action" | "type" | "installed_version">,
  installed: InstalledPlugin | undefined,
  work: Work | undefined,
): CardState {
  if (work) return work.stage === "running" ? "working" : work.stage;
  if (installed?.restart_pending) return "restarting";
  if (plugin.action === "coming_soon") return "coming_soon";
  if (installed?.status === "modified") return "repair";
  if (plugin.action === "update" || plugin.action === "renew") return plugin.action;
  if (installed) return plugin.type === "effect" ? (installed.enabled ? "turn_off" : "turn_on") : "installed";
  if (plugin.installed_version) return "installed"; // the list of installed plugins is still loading
  if (plugin.action === "buy" || plugin.action === "incompatible") return plugin.action;
  return plugin.type === "effect" ? "turn_on" : "install";
}

export type EffectNote = "not_allowed" | "out_of_season" | "behind" | "off_for_you" | "paused" | "reduced";

/** Why an effect that is on is not seen (or not moving) here; null when it shows, or is off. */
export function effectNote(
  item: Pick<VisualEffectItem, "on" | "status"> | undefined,
  choice: EffectChoice,
  reduced: boolean,
): EffectNote | null {
  if (!item?.on) return null;
  if (item.status === "not_allowed" || item.status === "out_of_season" || item.status === "behind") return item.status;
  if (item.status !== "showing") return null;
  if (choice === "off") return "off_for_you";
  if (choice === "paused") return "paused";
  return reduced ? "reduced" : null;
}

/** With so few plugins in the store, the suggestions would only repeat the list right below them. */
export const FEW_PLUGINS = 6;

/** The suggestions worth showing above the list: none until the list is known, never an installed plugin, and in a
 *  small store none that the list shows anyway. */
export function worthSuggesting(
  picks: Recommendation[] | undefined,
  listed: CatalogPlugin[] | undefined,
  installed: InstalledPlugin[],
): Recommendation[] {
  if (!picks || !listed) return [];
  const have = new Set(installed.map((plugin) => plugin.id));
  const shown = new Set(listed.length <= FEW_PLUGINS ? listed.map((plugin) => plugin.id) : []);
  return picks.filter(({ plugin }) => !have.has(plugin.id) && !shown.has(plugin.id));
}

/** A suggestion as a card and the plugin's window need it: the store's entry when it is listed, else built from the
 *  suggestion. */
export function suggested(pick: Recommendation, listed: CatalogPlugin[] | undefined): CatalogPlugin {
  return (
    listed?.find((plugin) => plugin.id === pick.plugin.id) ?? {
      ...pick.plugin,
      plans: [],
      latest_version: null,
      compatible_version: null,
      installed_version: null,
      license: null,
      action: pick.plugin.tier === "free" ? "install" : "buy",
    }
  );
}
