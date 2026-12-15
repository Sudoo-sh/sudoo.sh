// Backup schedules and backup storage as the web app shows them (src/sudoo/instances/backup_schedule.py,
// src/sudoo/backup_storage/): which schedules a level may choose, the parts of the Backups tab's sentence, and why a
// destination failed.

import type { BackupSchedule, BackupScheduleValue } from "@/api/types";

/** From the least to the most often, as the server orders them. */
export const SCHEDULES: BackupScheduleValue[] = ["daily", "12h", "8h", "6h", "4h", "3h", "2h", "1h"];

/** Whether a level bounded by `floor` may choose `value`: the same or more often. */
export function schedulePermitted(value: BackupScheduleValue, floor: BackupScheduleValue | null): boolean {
  return floor == null || SCHEDULES.indexOf(value) >= SCHEDULES.indexOf(floor);
}

export type ScheduleParts =
  | { kind: "off" }
  | { kind: "daily"; time: string; zone: string; always: boolean; from: "project" | "branch" | null }
  | { kind: "hours"; hours: number; time: string; zone: string; keep: number; from: "project" | "branch" | null };

/** What the Backups tab says: automatic backups off, daily at a time (production: used or not), or every N hours. */
export function scheduleParts(found: BackupSchedule): ScheduleParts {
  if (!found.automatic) return { kind: "off" };
  const from = found.source === "server" ? null : found.source;
  if (found.every_hours == null)
    return { kind: "daily", time: found.daily_time, zone: found.timezone, always: found.production, from };
  return {
    kind: "hours",
    hours: found.every_hours,
    time: found.daily_time,
    zone: found.timezone,
    keep: found.keep_hourly,
    from,
  };
}

/** Why a test, a check or the last copy failed: "full", "unreachable", "error"; null when it worked. */
export function storageProblem(
  found: { ok: boolean; error: string | null; reason: string | null } | null,
): "full" | "unreachable" | "error" | null {
  if (!found || found.ok) return null;
  return found.reason === "full" || found.reason === "unreachable" ? found.reason : "error";
}
