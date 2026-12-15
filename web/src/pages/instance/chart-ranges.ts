// The ranges of the instance chart (Overview.tsx): up to an hour from the figures in memory, which follow the live
// samples; longer ranges from the figures the panel keeps on disk (GET /instances/<name>/metrics/history), each
// greyed out with the reason while it is longer than METRICS_HISTORY_DAYS (GET /metrics/ranges).

import type { MetricRange, RangeCode } from "@/api/types";

/** Every range, in minutes (the value kept in the account's preferences). */
export const RANGES = [15, 30, 60, 360, 1440, 2880, 10080, 43200] as const;
/** The ranges read from the disk, by their minutes. */
const KEPT: Partial<Record<number, RangeCode>> = { 360: "6h", 1440: "24h", 2880: "2d", 10080: "7d", 43200: "30d" };
const LIVE = 60;

export interface RangeChoice {
  minutes: number;
  /** the range asked of the panel; null for the live ranges */
  code: RangeCode | null;
  available: boolean;
  reason: string | null;
}

/** The ranges to offer: the live ones always, the others as the panel lists them (`because(days)` says why one is
 *  not kept, in the reader's language). Until the list arrives every range is offered. */
export function rangeChoices(listed: MetricRange[] | undefined, because: (days: number) => string): RangeChoice[] {
  return RANGES.map((minutes) => {
    const code = KEPT[minutes] ?? null;
    const found = code ? listed?.find((r) => r.range === code) : undefined;
    const available = !found || found.available;
    return { minutes, code, available, reason: available || !found ? null : because(found.kept_days) };
  });
}

/** The range the chart shows: the chosen one, or the hour while the chosen one is not kept. */
export function shownRange(chosen: number, choices: RangeChoice[]): number {
  return choices.find((c) => c.minutes === chosen)?.available === false ? LIVE : chosen;
}
