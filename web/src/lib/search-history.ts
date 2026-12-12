export const SEARCH_HISTORY_KEY = "search_history";
export const HISTORY_LIMIT = 50;
export const HISTORY_SECONDS = 90 * 86400;
export type HistoryEntry = { id: string; at: number };
const EMPTY: HistoryEntry[] = [];

type History = { enabled: boolean; entries: HistoryEntry[] };
export const historyId = (id: string) => id.startsWith("page:") || /^project:[a-z0-9][a-z0-9-]{0,35}$/.test(id);

/** On by default: with nothing saved the history is on and empty; only an explicit `enabled: false` turns it off. */
export function readHistory(raw: unknown, now = Math.floor(Date.now() / 1000)): History {
  if (raw === undefined || raw === null) return { enabled: true, entries: EMPTY };
  if (
    !raw ||
    typeof raw !== "object" ||
    !("enabled" in raw) ||
    raw.enabled !== true ||
    !("entries" in raw) ||
    !Array.isArray(raw.entries)
  ) {
    return { enabled: false, entries: EMPTY };
  }
  const entries = (raw.entries as HistoryEntry[]).filter(
    (item) =>
      item &&
      typeof item.id === "string" &&
      historyId(item.id) &&
      Number.isInteger(item.at) &&
      item.at >= now - HISTORY_SECONDS &&
      item.at <= now,
  );
  return { enabled: true, entries: entries.slice(0, HISTORY_LIMIT) };
}

export function addDestination(entries: HistoryEntry[], id: string, at = Math.floor(Date.now() / 1000)) {
  if (!historyId(id)) return entries;
  return [{ id, at }, ...entries.filter((entry) => entry.id !== id && entry.at >= at - HISTORY_SECONDS)].slice(
    0,
    HISTORY_LIMIT,
  );
}
