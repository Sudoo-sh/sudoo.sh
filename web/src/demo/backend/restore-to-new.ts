// Restore to a new instance in the demo (web/v1/restore_copy.py, instances/restore_copy.py): the suggested name
// (RESTORE_TO_NEW_NAME, RESTORE_TO_NEW_DATE_FORMAT), the branches a backup may go to (the instance's own, then the
// project's branches of the stages RESTORE_TO_NEW_STAGES names, each with whether its Odoo series fits), and the keep
// policy the Backups pages show (GET /backups/keep-policy).

import type { KeepPolicy, RestoreTargets, Stage } from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { branchNames, projects, stageOf } from "./projects";
import { instances, setting } from "./state";

const NAME_MAX = 28;

const series = (version: string) => /^(?:saas~)?(\d+)\.(\d+)/.exec(version)?.slice(1, 3).join(".") ?? version;

/** naming.shorten: cut to `limit` without leaving a piece of a word at the end. */
function shorten(base: string, limit: number): string {
  if (base.length <= limit) return base.replace(/^-+|-+$/g, "");
  let cut = base.slice(0, limit);
  if (base[limit] !== "-") {
    const at = cut.lastIndexOf("-");
    if (at >= Math.floor(limit / 2)) cut = cut.slice(0, at);
  }
  return cut.replace(/^-+|-+$/g, "");
}

function dateText(format: string, at: Date): string {
  const two = (n: number) => String(n).padStart(2, "0");
  const parts: Record<string, string> = {
    Y: String(at.getFullYear()),
    y: two(at.getFullYear() % 100),
    m: two(at.getMonth() + 1),
    d: two(at.getDate()),
    H: two(at.getHours()),
    M: two(at.getMinutes()),
  };
  return format.replace(/%([YymdHM])/g, (_, key: string) => parts[key]!);
}

/** The name a restored copy of `source` gets: RESTORE_TO_NEW_NAME, made unique with -2, -3... */
export function suggestedName(source: string, now = new Date()): string {
  const pattern = String(setting("restore_to_new_name") ?? "{instance}-restored-{date}");
  const date = dateText(String(setting("restore_to_new_date_format") ?? "%y%m%d"), now);
  let name = "odoo";
  for (let counter = 1; counter < 100; counter++) {
    const unique = counter > 1 ? `-${counter}` : "";
    const rest = pattern.replace("{instance}", "").replace("{date}", date).length + unique.length;
    const part = shorten(source, Math.max(0, NAME_MAX - rest));
    name = (pattern.replace("{instance}", part).replace("{date}", date) + unique)
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .slice(0, NAME_MAX)
      .replace(/^-+|-+$/g, "");
    if (!instances.has(name)) return name || "odoo";
  }
  return name;
}

/** RESTORE_TO_NEW_STAGES: the stages of the project's other branches a copy may go to. */
export const targetStages = (): Stage[] =>
  String(setting("restore_to_new_stages") ?? "development,staging")
    .split(",")
    .filter(Boolean) as Stage[];

export function targets(instance: Instance): RestoreTargets {
  const base = { name: suggestedName(instance.name), branch: instance.git.branch ?? "", branches: [] };
  if (setting("restore_to_new_instance") === false)
    return {
      ...base,
      available: false,
      reason: "Restore to a new instance is switched off on this panel (RESTORE_TO_NEW_INSTANCE).",
    };
  const project = instance.project ? projects.get(instance.project.id) : undefined;
  if (!project)
    return { ...base, available: false, reason: "Only an instance of a project can be restored to a new instance." };
  const own = instance.git.branch ?? "";
  const allowed = targetStages();
  const branches: RestoreTargets["branches"] = [{ name: own, stage: instance.stage, problem: null }];
  if (!project.plain)
    for (const name of branchNames(project)
      .filter((b) => b !== own)
      .sort()) {
      const stage = stageOf(project, name);
      if (!allowed.includes(stage)) continue;
      const version = project.versions?.[name] ?? project.version;
      branches.push({
        name,
        stage,
        problem:
          series(version) === series(instance.odoo.version)
            ? null
            : `${name} runs Odoo ${version}; this backup is of Odoo ${series(instance.odoo.version)}.`,
      });
    }
  return { ...base, available: true, reason: null, branches };
}

/** GET /backups/keep-policy, from the demo's settings. */
export function keepPolicy(): KeepPolicy {
  const n = (key: string, fallback: number) => Number(setting(key) ?? fallback);
  const counts = {
    daily: n("backup_keep_daily", 7),
    weekly: n("backup_keep_weekly", 4),
    monthly: n("backup_keep_monthly", 3),
  };
  return {
    retention: setting("backup_retention") === true,
    production: counts,
    other: counts,
    manual_days: n("backup_keep_manual_days", 30),
    safety_days: { production: n("backup_keep_days_production", 14), other: n("backup_keep_days_other", 7) },
    before_upgrade_days: n("backup_keep_before_upgrade_days", 0),
    week_start: String(setting("backup_keep_week_start") ?? "monday"),
  };
}
