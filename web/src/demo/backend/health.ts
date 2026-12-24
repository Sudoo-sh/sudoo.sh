// The demo's project health score (projects/health.py): each production instance's signals from its demo facts, the
// same points, weights and colours as the panel, the three things to fix first and a month of history.

import type { HealthColour, HealthFix, HealthSignal, HealthSignalKey, ProjectHealth } from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { DAY, hash, iso, OPENED } from "./util";

export const SIGNALS: HealthSignalKey[] = [
  "backups",
  "restore_test",
  "code_checks",
  "errors",
  "response_time",
  "growth",
  "certificate",
  "odoo_version",
  "updates",
  "scheduled_actions",
];
/** The signals an instance can have, by what its project runs (Framework.health_signals); any other has all of them. */
const SIGNALS_OF: Record<string, HealthSignalKey[]> = {
  frappe: ["backups", "restore_test", "errors", "response_time", "growth", "certificate", "updates"],
};
const DEFAULT_WEIGHTS: Record<HealthSignalKey, number> = {
  backups: 20,
  restore_test: 10,
  code_checks: 10,
  errors: 15,
  response_time: 10,
  growth: 5,
  certificate: 10,
  odoo_version: 10,
  updates: 5,
  scheduled_actions: 5,
};

type Setting = (key: string) => unknown;

export function weights(setting: Setting): Record<HealthSignalKey, number> {
  return Object.fromEntries(
    SIGNALS.map((key) => [key, Number(setting(`health_weight_${key}`) ?? DEFAULT_WEIGHTS[key])]),
  ) as Record<HealthSignalKey, number>;
}

export function colour(score: number | null, setting: Setting): HealthColour {
  if (score == null) return "grey";
  if (score >= Number(setting("health_green") ?? 80)) return "green";
  return score >= Number(setting("health_amber") ?? 50) ? "amber" : "red";
}

/** The demo's points of each signal of a production instance: steady, and a little different per instance. */
function points(instance: Instance): Record<HealthSignalKey, number | null> {
  const h = hash(instance.name);
  return {
    backups: instance.update_failure ? 40 : 100,
    restore_test: h % 3 === 0 ? 0 : 100,
    code_checks: instance.update_failure ? 0 : 100,
    errors: 100 - (h % 4) * 10,
    response_time: 100 - (h % 5) * 8,
    growth: h % 7 === 0 ? 50 : 100,
    certificate: null,
    odoo_version: instance.odoo.version.startsWith("17") ? 60 : 100,
    updates: h % 2 ? 70 : 100,
    scheduled_actions: h % 6 === 0 ? 75 : 100,
  };
}

function score(signals: HealthSignal[]): number | null {
  const measured = signals.filter((s) => s.score != null && s.weight > 0);
  const total = measured.reduce((sum, s) => sum + s.weight, 0);
  return total ? Math.round(measured.reduce((sum, s) => sum + s.weight * s.score!, 0) / total) : null;
}

export function projectHealth(production: Instance[], setting: Setting, framework = "odoo"): ProjectHealth {
  const having = SIGNALS_OF[framework] ?? SIGNALS;
  const w = weights(setting);
  const branches = production.map((instance) => {
    const found = points(instance);
    const signals: HealthSignal[] = having.map((key) => ({
      key,
      score: found[key],
      value: null,
      weight: w[key],
      action: key,
    }));
    const value = score(signals);
    const total = signals.reduce((sum, s) => sum + s.weight, 0);
    const measured = signals.filter((s) => s.score != null).reduce((sum, s) => sum + s.weight, 0);
    return {
      branch: instance.git.branch ?? instance.name,
      instance: instance.name,
      score: value,
      colour: colour(value, setting),
      coverage: total ? Math.round((100 * measured) / total) : 0,
      signals,
    };
  });
  branches.sort((a, b) => (a.score ?? 101) - (b.score ?? 101));
  const scored = branches.map((b) => b.score).filter((s): s is number => s != null);
  const value = scored.length ? Math.min(...scored) : null;
  const fixes: HealthFix[] = branches
    .flatMap((b) =>
      b.signals
        .filter((s) => s.score != null && s.score < 100 && s.weight > 0)
        .map((s) => ({ ...s, branch: b.branch, instance: b.instance, lost: s.weight * (100 - s.score!) })),
    )
    .sort((a, b) => b.lost - a.lost)
    .slice(0, 3)
    .map(({ lost: _lost, ...fix }) => fix);
  const days = Math.min(30, Number(setting("health_history_days") ?? 90));
  const history: ProjectHealth["history"] =
    value == null
      ? []
      : Array.from({ length: days }, (_, i) => ({
          at: iso(OPENED - (days - 1 - i) * DAY) ?? "",
          score: Math.max(0, Math.min(100, value + ((hash(`${production[0]?.name}${i}`) % 9) - 4))),
        }));
  if (history.length) history[history.length - 1]!.score = value;
  return {
    score: value,
    colour: colour(value, setting),
    coverage: branches.length ? Math.min(...branches.map((b) => b.coverage)) : 0,
    branches,
    fixes,
    history,
    weights: Object.fromEntries(having.map((key) => [key, w[key]])),
    thresholds: { green: Number(setting("health_green") ?? 80), amber: Number(setting("health_amber") ?? 50) },
  };
}
