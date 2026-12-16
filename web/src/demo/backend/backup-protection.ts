// Backups the demo keeps from deletion by hand (src/sudoo/instances/backup_protection.py): the newest backup of each
// instance and database, and those younger than BACKUP_DELETE_PROTECT_HOURS (0: no age protection). Deleting a
// production instance's backup asks for "confirm_production" and "Confirm it's you".

import type { BackupDeleteRefusal } from "@/api/types";
import { instances, setting } from "./state";

export interface Dated {
  file: string;
  instance: string;
  db: string;
  kind: string;
  /** seconds */
  created: number;
}

const RESTORABLE = new Set(["manual", "daily", "hourly", "deletion"]);

/** The files that are the newest of their instance and database: of any kind, and of the kinds a restore of the
 *  latest backup chooses from. */
export function newest(found: Dated[]): Set<string> {
  const kept = new Map<string, Dated>();
  for (const backup of found) {
    const keys = [`${backup.instance}\n${backup.db}\nany`];
    if (RESTORABLE.has(backup.kind)) keys.push(`${backup.instance}\n${backup.db}\nrestorable`);
    for (const key of keys) {
      const held = kept.get(key);
      if (!held || backup.created > held.created) kept.set(key, backup);
    }
  }
  return new Set([...kept.values()].map((b) => b.file));
}

const stamp = (seconds: number) => new Date(seconds * 1000).toISOString().replace(/\.\d+Z$/, "Z");

/** Why `backup` may not be deleted by hand, or null. */
export function refusal(backup: Dated, newestFiles: Set<string>, now = Date.now() / 1000): BackupDeleteRefusal | null {
  if (newestFiles.has(backup.file))
    return {
      code: "backup_newest",
      detail: `This is the newest backup of ${backup.instance}: it cannot be deleted by hand. It can be deleted once a newer backup exists.`,
    };
  const hours = Number(setting("backup_delete_protect_hours") ?? 24);
  const until = backup.created + hours * 3600;
  if (hours > 0 && now < until)
    return {
      code: "backup_too_new",
      detail: `This backup is younger than ${hours} hours: it can be deleted from ${stamp(until)
        .replace("T", " ")
        .replace(/:\d\dZ$/, " UTC")}.`,
      hours,
      deletable_at: stamp(until),
    };
  return null;
}

export const production = (instance: string) => instances.get(instance)?.stage === "production";
