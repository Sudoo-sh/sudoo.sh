import type { SearchHistorySettings } from "@/api/types";

export const SEARCH_HISTORY_KEY = "search_history";
export const HISTORY_LIMIT = 50;
export const HISTORY_SECONDS = 90 * 86400;
export type HistoryEntry = { id: string; at: number };
const EMPTY: HistoryEntry[] = [];

/** The panel's settings when the server does not send them (older panels): on, and on by default. */
export const PANEL_DEFAULTS: SearchHistorySettings = { enabled: true, default: true };

type History = {
  /** SEARCH_HISTORY_ENABLED: false hides the history and its switch for everyone */
  available: boolean;
  /** whether the history is kept for this person: their own choice, or the panel's default */
  enabled: boolean;
  /** the person's own choice from My account; null while they have not chosen */
  choice: boolean | null;
  entries: HistoryEntry[];
};
export const historyId = (id: string) => id.startsWith("page:") || /^project:[a-z0-9][a-z0-9-]{0,35}$/.test(id);

/** With nothing saved, or `enabled: null`, the panel's default applies (SEARCH_HISTORY_DEFAULT); a person's own
 *  true or false wins. Nothing is shown while the panel has the history switched off (SEARCH_HISTORY_ENABLED). */
export function readHistory(
  raw: unknown,
  panel: SearchHistorySettings = PANEL_DEFAULTS,
  now = Math.floor(Date.now() / 1000),
): History {
  const saved = raw && typeof raw === "object" && "enabled" in raw ? raw.enabled : undefined;
  const choice = typeof saved === "boolean" ? saved : null;
  const enabled = panel.enabled && (choice ?? panel.default);
  const base = { available: panel.enabled, enabled, choice };
  if (raw !== undefined && raw !== null && (typeof raw !== "object" || (saved !== null && choice === null))) {
    return { ...base, enabled: false, entries: EMPTY }; // not a value this web app knows: keep nothing
  }
  if (!enabled || !raw || !("entries" in raw) || !Array.isArray(raw.entries)) return { ...base, entries: EMPTY };
  const entries = (raw.entries as HistoryEntry[]).filter(
    (item) =>
      item &&
      typeof item.id === "string" &&
      historyId(item.id) &&
      Number.isInteger(item.at) &&
      item.at >= now - HISTORY_SECONDS &&
      item.at <= now,
  );
  return { ...base, entries: entries.slice(0, HISTORY_LIMIT) };
}

export function addDestination(entries: HistoryEntry[], id: string, at = Math.floor(Date.now() / 1000)) {
  if (!historyId(id)) return entries;
  return [{ id, at }, ...entries.filter((entry) => entry.id !== id && entry.at >= at - HISTORY_SECONDS)].slice(
    0,
    HISTORY_LIMIT,
  );
}
