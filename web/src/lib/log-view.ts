// The live view of an instance's odoo.log (components/LogsPanel.tsx): how often it shows the lines that arrived, how
// many recent lines it keeps while it follows the log (LOG_VIEW_LINES), and which lines its level filter keeps.

import type { Level, LogEntry } from "./logs";

/** How often the live view may show new lines, in seconds, when the panel does not say (LOG_VIEW_REFRESH_SECONDS,
 *  an older panel): its default. The first is the default choice. */
export const REFRESH_SECONDS_DEFAULT = [5, 30, 60];
export const REFRESH_KEY = "sudoo.logs.refresh";

/** The intervals the panel offers (meta.refresh_seconds of GET .../logs/files), or the default ones. */
export function refreshChoices(fromServer: unknown): number[] {
  const found = Array.isArray(fromServer)
    ? fromServer.filter((n): n is number => typeof n === "number" && Number.isInteger(n) && n >= 1 && n <= 3600)
    : [];
  return found.length ? found : REFRESH_SECONDS_DEFAULT;
}

/** An interval as words take it: whole minutes as minutes, else seconds. */
export function intervalParts(seconds: number): { unit: "s" | "min"; n: number } {
  return seconds >= 60 && seconds % 60 === 0 ? { unit: "min", n: seconds / 60 } : { unit: "s", n: seconds };
}

/** LOG_VIEW_LINES when the panel does not say (an older panel): its default. */
export const VIEW_LINES_DEFAULT = 500;
export const VIEW_LINES_MIN = 100;
export const VIEW_LINES_MAX = 5000;

/** The refresh interval this browser chose when the panel still offers it, else the first one offered (storage may
 *  be missing or refuse: a private window). */
export function readRefresh(storage: Pick<Storage, "getItem"> | undefined, choices: number[]): number {
  try {
    const saved = Number(storage?.getItem(REFRESH_KEY));
    return choices.includes(saved) ? saved : choices[0]!;
  } catch {
    return choices[0]!;
  }
}

/** Remember the interval in this browser; a storage that refuses keeps it for this page only. */
export function saveRefresh(storage: Pick<Storage, "setItem"> | undefined, seconds: number): void {
  try {
    storage?.setItem(REFRESH_KEY, String(seconds));
  } catch {
    // a private window or full storage: the choice lasts for this page only
  }
}

/** The number of recent lines the view keeps: the panel's LOG_VIEW_LINES, kept within its bounds. */
export function viewLines(fromServer: unknown): number {
  const n = typeof fromServer === "number" && Number.isFinite(fromServer) ? Math.round(fromServer) : NaN;
  return Number.isNaN(n) ? VIEW_LINES_DEFAULT : Math.min(VIEW_LINES_MAX, Math.max(VIEW_LINES_MIN, n));
}

const lines = (entry: LogEntry) => 1 + entry.more.length;

/** The most recent entries that hold at most `max` lines (an entry's traceback counts); the newest entry stays even
 *  when it alone is longer. */
export function recent(entries: LogEntry[], max: number): LogEntry[] {
  let total = 0;
  let start = entries.length;
  while (start > 0) {
    const next = total + lines(entries[start - 1]!);
    if (next > max && start < entries.length) break;
    total = next;
    start--;
  }
  return start === 0 ? entries : entries.slice(start);
}

/** The level filter of the live view: every line, or only warnings and errors (Odoo's level in each line). */
export type LevelView = "all" | "problems";
export const PROBLEM_LEVELS: Level[] = ["WARNING", "ERROR", "CRITICAL"];

/** The levels the server is asked for: none (every line, those without a level too), or the problem levels. */
export function levelsFor(view: LevelView): Level[] {
  return view === "problems" ? PROBLEM_LEVELS : [];
}

/** Which of the two the current levels are, or null for another choice (one level, errors only, tracebacks...). */
export function levelViewOf(levels: Level[], tracebacks: boolean): LevelView | null {
  if (tracebacks) return null;
  if (!levels.length) return "all";
  const same = levels.length === PROBLEM_LEVELS.length && PROBLEM_LEVELS.every((l) => levels.includes(l));
  return same ? "problems" : null;
}

/** The status the chip shows: Not running while Odoo is not running (the last lines it wrote, nothing to follow),
 *  else Live while the view follows the log, Paused otherwise. */
export function liveStatus(following: boolean, running = true): "live" | "paused" | "stopped" {
  if (!running) return "stopped";
  return following ? "live" : "paused";
}
