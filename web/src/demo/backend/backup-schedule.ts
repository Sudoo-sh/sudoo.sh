// The demo's backup schedule (src/sudoo/instances/backup_schedule.py) and backup storage (src/sudoo/backup_storage/):
// daily or every N hours per stage (its settings), layered per project and branch (more often only); the
// destinations BACKUP_STORAGE names, holding copies of the demo's backups.

import type {
  Backup,
  BackupSchedule,
  BackupScheduleSettings,
  BackupScheduleValue,
  BackupStorageOverview,
  Stage,
  StorageCheck,
  StorageCopy,
} from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { schedulePermitted, SCHEDULES } from "@/lib/backup-schedule";
import * as protection from "./backup-protection";
import { backups, setting } from "./state";
import { iso, Problem } from "./util";

interface Own {
  schedule?: BackupScheduleValue;
  changed_by?: string;
  changed_at?: number;
}

const own = new Map<string, Own>(); // "<project>" or "<project>\n<branch>"
const keyOf = (project: string, branch?: string) => (branch ? `${project}\n${branch}` : project);
const STAGES: Stage[] = ["production", "staging", "development"];

export function seedBackupSchedule() {
  own.clear();
  deleted.clear();
}

const server = (stage: Stage) =>
  (String(setting(`backup_schedule_${stage}`) ?? "daily") || "daily") as BackupScheduleValue;
const dailyTime = (stage: Stage) => String(setting(`backup_time_${stage}`) || setting("daily_backup_time") || "00:00");

/** layered.resolve with every level locked: a lower level only applies when it backs up at least as often. */
function effective(stage: Stage, project?: string, branch?: string) {
  let value = server(stage);
  let source: "server" | "project" | "branch" = "server";
  const ignored: string[] = [];
  const levels: ["project" | "branch", BackupScheduleValue | undefined][] = [];
  if (project) {
    levels.push(["project", own.get(keyOf(project))?.schedule]);
    if (branch) levels.push(["branch", own.get(keyOf(project, branch))?.schedule]);
  }
  for (const [level, found] of levels) {
    if (!found) continue;
    if (schedulePermitted(found, value)) [value, source] = [found, level];
    else ignored.push(level);
  }
  return { value, source, ignored };
}

const hours = (value: BackupScheduleValue) => (value === "daily" ? null : Number(value.replace("h", "")));

export function describe(instance: Instance): BackupSchedule {
  const found = effective(instance.stage, instance.project?.id, instance.git.branch ?? undefined);
  const automatic =
    instance.stage === "production" ||
    (Boolean(setting("daily_backups")) && (instance.stage !== "staging" || Boolean(setting("staging_daily_backups"))));
  return {
    schedule: found.value,
    every_hours: hours(found.value),
    daily_time: dailyTime(instance.stage),
    timezone: String(setting("timezone") ?? "UTC"),
    source: found.source,
    automatic,
    production: instance.stage === "production",
    keep_hourly: Number(setting("backup_keep_hourly") ?? 24),
  };
}

const projectFloor = () => STAGES.map(server).reduce((a, b) => (SCHEDULES.indexOf(a) <= SCHEDULES.indexOf(b) ? a : b));

export function view(project: string, branch: string | undefined, stage: Stage | undefined, canChange: boolean) {
  const mine = own.get(keyOf(project, branch)) ?? {};
  const found: BackupScheduleSettings = {
    project,
    server: { production: server("production"), staging: server("staging"), development: server("development") },
    own: mine.schedule ?? null,
    order: [...SCHEDULES],
    can_change: canChange,
    changed_by: mine.changed_by ?? null,
    changed_at: iso(mine.changed_at) ?? null,
    floor: projectFloor(),
    effective: {},
  };
  if (branch && stage) {
    const applies = effective(stage, project, branch);
    found.branch = branch;
    found.stage = stage;
    found.effective = { value: applies.value, source: applies.source };
    found.ignored = applies.ignored;
    found.floor = effective(stage, project).value;
    found.daily_time = dailyTime(stage);
  } else {
    found.effective = Object.fromEntries(STAGES.map((s) => [s, effective(s, project)]));
  }
  return found;
}

export function change(
  project: string,
  branch: string | undefined,
  stage: Stage | undefined,
  body: Record<string, unknown>,
  by: string,
) {
  const keys = Object.keys(body);
  if (keys.length !== 1 || keys[0] !== "schedule")
    throw new Problem(400, `Send {"schedule": one of ${SCHEDULES.join(", ")}, or null to inherit}.`);
  const value = body.schedule;
  if (value !== null && value !== "" && !SCHEDULES.includes(value as BackupScheduleValue))
    throw new Problem(400, `schedule: one of ${SCHEDULES.join(", ")}, or null to inherit.`);
  const chosen = (value || undefined) as BackupScheduleValue | undefined;
  const floor = branch && stage ? effective(stage, project).value : projectFloor();
  if (chosen && !schedulePermitted(chosen, floor))
    throw new Problem(400, `schedule: the level above backs up ${floor}; choose that or more often.`);
  const before = own.get(keyOf(project, branch))?.schedule ?? null;
  own.set(keyOf(project, branch), { schedule: chosen, changed_by: by, changed_at: Date.now() });
  return `${before}->${chosen ?? null}`;
}

// ---------------------------------------------------------------- backup storage

const deleted = new Set<string>(); // "<destination>/<file>" deleted in this demo
const destinations = () =>
  String(setting("backup_storage") ?? "")
    .split(",")
    .map((d) => d.trim())
    .filter(Boolean);
const LABELS: Record<string, string> = { local: "A mounted folder (NAS)" };
const copied = (b: Backup) =>
  String(setting("backup_storage_kinds") ?? "manual,daily,hourly,deletion")
    .split(",")
    .includes(b.kind);

export function storageOverview(entitled: boolean): BackupStorageOverview {
  return {
    entitled,
    encrypt: Boolean(setting("backup_storage_encrypt") ?? true),
    bandwidth_kbps: Number(setting("backup_storage_bandwidth_kbps") ?? 0),
    kinds: String(setting("backup_storage_kinds") ?? "")
      .split(",")
      .filter(Boolean),
    keep_days: Number(setting("backup_storage_keep_days") ?? 0),
    destinations: destinations().map((name) => {
      const newest = backups.find((b) => copied(b) && !deleted.has(`${name}/${b.file}`));
      return {
        name,
        label: LABELS[name] ?? name,
        last: newest
          ? {
              ok: true,
              file: newest.file,
              instance: newest.instance,
              error: null,
              reason: null,
              at: iso(newest.created * 1000) ?? null,
            }
          : null,
      };
    }),
    available: ["local"],
  };
}

export function destinationOf(name: string): string {
  if (!destinations().includes(name))
    throw new Problem(404, "That backup storage destination is not set up (BACKUP_STORAGE).");
  return name;
}

export function copiesOf(name: string, instance?: string): StorageCopy[] {
  const held = backups.filter((b) => copied(b) && !deleted.has(`${name}/${b.file}`));
  const newest = protection.newest(held);
  return held
    .filter((b) => !instance || b.instance === instance)
    .map((b) => ({
      file: b.file,
      instance: b.instance,
      database: b.db,
      kind: b.kind,
      size_bytes: b.size,
      created_at: iso(b.created * 1000)!,
      encrypted: Boolean(setting("backup_storage_encrypt") ?? true),
      destination: name,
      production: protection.production(b.instance),
      delete_refusal: protection.refusal(b, newest),
    }));
}

/** A copy as the deletion rules read it (backup-protection.ts). */
export const dated = (copy: StorageCopy): protection.Dated => ({
  file: copy.file,
  instance: copy.instance,
  db: copy.database,
  kind: copy.kind,
  created: Date.parse(copy.created_at) / 1000,
});

export function testDestination(name: string): StorageCheck {
  if (name === "local" && !setting("backup_storage_local_path"))
    return {
      ok: false,
      steps: [],
      error: "No folder is set for the local destination (BACKUP_STORAGE_LOCAL_PATH).",
      reason: "unreachable",
    };
  return { ok: true, steps: ["write", "list", "read", "delete"], error: null, reason: null };
}

export function verifyCopy(name: string, file: string): StorageCheck {
  const copy = copiesOf(name).find((c) => c.file === file);
  if (!copy) throw new Problem(404, "There is no such copy.");
  return { ok: true, sha256: "9f2c".padEnd(64, "0"), size: copy.size_bytes, error: null, reason: null };
}

export function deleteCopy(name: string, file: string) {
  if (!copiesOf(name).some((c) => c.file === file)) throw new Problem(404, "There is no such copy.");
  deleted.add(`${name}/${file}`);
}
