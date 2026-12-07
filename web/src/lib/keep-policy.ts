// The keep policy of local backups (GET /backups/keep-policy, instances/backup_retention.py) in words: the Backups
// pages say how many daily, weekly and monthly backups are kept, and what the other kinds follow.

import type { KeepPolicy } from "@/api/types";

export type Counts = KeepPolicy["production"];
export type Period = "daily" | "weekly" | "monthly";

/** The periods that keep something, in order, with how many: a period set to 0 keeps none and is not named. */
export function keptParts(counts: Counts): [Period, number][] {
  return (["daily", "weekly", "monthly"] as const)
    .map((period): [Period, number] => [period, counts[period]])
    .filter(([, n]) => n > 0);
}

/** Whether production keeps the same as staging and development (then one sentence says it for every instance). */
export function sameForAll(policy: KeepPolicy): boolean {
  return (["daily", "weekly", "monthly"] as const).every((p) => policy.production[p] === policy.other[p]);
}
