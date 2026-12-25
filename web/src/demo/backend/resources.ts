// Resources of the demo's instances (as src/sudoo/instances/resources.py): no limits by default, the stage's weights
// under load, and each instance's own limits. The first production instance has a few limits set, as an
// administrator might.

import {
  RESOURCE_KNOBS,
  type Instance,
  type InstanceResources,
  type ResourceKnob,
  type ResourceLimits,
  type ResourcePlan,
  type RightSize,
  type Stage,
} from "@/api/types";
import { memoryBytes, memoryText } from "@/lib/memory";
import { runsOdoo } from "@/lib/runs";
import { memoryOf } from "./erpnext";
import { instances, profiles, setting } from "./state";
import { Problem } from "./util";
import { storageOf } from "./project-resources";

const GIB = 1024 ** 3;
const CORES = 8;
const MEMORY_TOTAL = 32 * GIB;
const USABLE = MEMORY_TOTAL - (1024 * 1024 ** 2 + MEMORY_TOTAL * 0.1) - 290 * 1024 ** 2;
const RANK: Record<Stage, 1 | 2 | 3> = { production: 1, staging: 2, development: 3 };
const ODOO_DEFAULTS = {
  odoo_cron_threads: 2,
  odoo_limit_memory_soft_mb: 2048,
  odoo_limit_memory_hard_mb: 2560,
  odoo_limit_time_cpu: 60,
  odoo_limit_time_real: 120,
  odoo_limit_time_real_cron: 120,
  db_max_connections: 100,
};
const INTEGER: Partial<Record<ResourceKnob, number>> = {
  odoo_workers: 256,
  odoo_cron_threads: 64,
  odoo_limit_request: 2147483647,
  odoo_limit_memory_soft_mb: 1048576,
  odoo_limit_memory_hard_mb: 1048576,
  odoo_limit_time_cpu: 86400,
  odoo_limit_time_real: 86400,
  odoo_limit_time_real_cron: 86400,
  db_max_connections: 10000,
};

const own = new Map<string, Partial<ResourceLimits>>();
const pending = new Set<string>();
const changed = new Set<string>(); // limits changed in this visit: measured with them since only now
let seeded = false;

function seed() {
  if (seeded) return;
  seeded = true;
  const first = [...instances.values()].find((i) => i.stage === "production");
  if (first) own.set(first.name, { odoo_memory_limit: "6g", odoo_limit_time_real: 300 });
  const staging = [...instances.values()].find((i) => i.stage === "staging" && i.status === "online");
  if (staging) own.set(staging.name, { odoo_memory_limit: "1280m" });
}

export { memoryBytes };

export const stageDefaults = (stage: Stage) =>
  Object.fromEntries(RESOURCE_KNOBS.map((k) => [k, setting(`${stage}_${k}`) ?? 0])) as ResourceLimits;
const priority = (stage: Stage) => ({
  rank: RANK[stage],
  cpu_weight: Number(setting(`priority_cpu_weight_${stage}`)),
  oom_score_adj: Number(setting(`priority_oom_score_${stage}`)),
  memory_reservation: String(setting(`priority_memory_reservation_${stage}`)),
  db_memory_reservation: String(setting(`priority_db_memory_reservation_${stage}`)),
});

export function reservations() {
  const by_stage: Record<Stage, number> = { production: 0, staging: 0, development: 0 };
  for (const i of instances.values()) {
    const p = priority(i.stage);
    by_stage[i.stage] += memoryBytes(p.memory_reservation) + memoryBytes(p.db_memory_reservation);
  }
  return { total_bytes: by_stage.production + by_stage.staging + by_stage.development, by_stage };
}

/** The memory one instance counts with (resources.reserved_bytes): for each container its limit, else its stage's
 *  reservation; staging and development count CAPACITY_OVERCOMMIT of it, production fully. */
function reservedBy(stage: Stage, limits: Partial<ResourceLimits>): number {
  const p = priority(stage);
  const odoo = memoryBytes(String(limits.odoo_memory_limit ?? "0")) || memoryBytes(p.memory_reservation);
  const db = memoryBytes(String(limits.db_memory_limit ?? "0")) || memoryBytes(p.db_memory_reservation);
  return stage === "production" ? odoo + db : Math.round((odoo + db) * Number(setting("capacity_overcommit") ?? 0.5));
}

/** The memory all instances reserve, with `changes` ({name: limits}) in place of what applies to them now. */
function reservedAll(changes: Map<string, Partial<ResourceLimits>> = new Map()): number {
  seed();
  let total = 0;
  for (const i of instances.values())
    total += reservedBy(i.stage, changes.get(i.name) ?? { ...stageDefaults(i.stage), ...own.get(i.name) });
  return total;
}

const GB = (value: number) => (value / GIB).toFixed(1);

/** What a change of an instance's own limits does to the memory reserved on the server, and why it is refused
 *  (RESOURCES_RESERVATION_CHECK), as resources.plan. */
export function planFor(instance: Instance, limits: Partial<ResourceLimits>): ResourcePlan {
  const before = reservedAll();
  const after = reservedAll(new Map([[instance.name, { ...stageDefaults(instance.stage), ...limits }]]));
  const refusal =
    setting("resources_reservation_check") !== false && after > before && after > USABLE
      ? `This change would reserve ${GB(after)} GB of memory for instances, more than the ${GB(USABLE)} GB this server can spare for them. Lower the workers or memory limits, pause or delete instances, or give the server more memory.`
      : null;
  return { before_bytes: before, after_bytes: after, usable_bytes: USABLE, refusal };
}

/** Why a new instance of `stage` may not be created: its memory would take the total above what the server can
 *  spare for instances (resources.creation_refusal), or null. */
export function creationRefusal(stage: Stage): string | null {
  if (setting("resources_reservation_check") === false) return null;
  const before = reservedAll();
  const after = before + reservedBy(stage, stageDefaults(stage));
  return after > before && after > USABLE
    ? `A new ${stage} instance would bring the memory reserved for instances to ${GB(after)} GB, more than the ${GB(USABLE)} GB this server can spare for them. Pause or delete instances, lower the memory reservations or limits (Settings, Resources), or give the server more memory.`
    : null;
}

/** The Odoo container's memory limit in bytes, or the server's memory when there is none (what Docker reports). */
export function memoryLimit(instance: Instance): number {
  if (!runsOdoo(instance)) return memoryOf(instance.stage);
  seed();
  const value = own.get(instance.name)?.odoo_memory_limit ?? stageDefaults(instance.stage).odoo_memory_limit;
  return memoryBytes(value) || MEMORY_TOTAL;
}

/** The workers suggestion (src/sudoo/instances/worker_suggestion.py), for the demo's server: 1 GB + 10% and the panel's
 *  footprint kept back, the others' reservations and this instance's database taken off, 2 GB soft / 2.5 GB hard per
 *  worker, never more than twice the cores. */
export function suggestionOf(instance: Instance): NonNullable<InstanceResources["suggestion"]> {
  const MB = 1024 ** 2;
  const reserve = GIB + Math.floor(MEMORY_TOTAL / 10);
  const panel = 290 * MB;
  const p = priority(instance.stage);
  const own = memoryBytes(p.memory_reservation) + memoryBytes(p.db_memory_reservation);
  const others = Math.max(0, reservations().total_bytes - own);
  const fixed = memoryBytes(p.db_memory_reservation);
  const room = Math.max(0, MEMORY_TOTAL - reserve - panel - others - fixed);
  const inputs = {
    cores: CORES,
    total_bytes: MEMORY_TOTAL,
    reserve_bytes: reserve,
    panel_bytes: panel,
    others_reserved_bytes: others,
    fixed_bytes: fixed,
    room_bytes: room,
    measurement_age_seconds: 42,
    max_age_seconds: 900,
  };
  const roomMb = Math.floor(room / MB);
  const hard = Math.min(2560, roomMb);
  if (hard < 768) return { suggestion: null, reason: "room_too_small", inputs };
  const soft = hard === 2560 ? 2048 : Math.max(640, Math.floor((hard * 2048) / 2560));
  const workers = Math.max(1, Math.min(2 * CORES, Math.floor(roomMb / hard)));
  return {
    suggestion: {
      odoo_workers: workers,
      odoo_cron_threads: workers >= 4 ? 2 : 1,
      odoo_limit_memory_soft_mb: soft,
      odoo_limit_memory_hard_mb: hard,
      odoo_limit_time_cpu: 600,
      odoo_limit_time_real: 1200,
    },
    inputs,
  };
}

/** The right-size advice (src/sudoo/instances/right_size.py) for Odoo's memory, as the panel would give it after three
 *  weeks with the same limits. */
export function rightSizeOf(instance: Instance): RightSize | null {
  seed();
  if (setting("right_size_advice") === false) return null;
  const production = instance.stage === "production";
  const margin = Number(setting(`right_size_margin_percent${production ? "_production" : ""}`) ?? 25);
  const needed = Number(setting(`right_size_min_days${production ? "_production" : ""}`) ?? 7);
  const none = (reason: RightSize["reason"], days: number): RightSize => ({
    advice: [],
    reason,
    days,
    needed_days: needed,
    advice_from: reason === "collecting" ? Math.floor(Date.now() / 1000) + (needed - days) * 86400 : null,
    margin_percent: margin,
    refusal: null,
  });
  const limits = { ...stageDefaults(instance.stage), ...own.get(instance.name) };
  const limit = memoryBytes(limits.odoo_memory_limit);
  if (!runsOdoo(instance)) return none("not_adjustable", 0);
  if (instance.status !== "online") return none("not_running", 0);
  if (pending.has(instance.name)) return none("pending", 0);
  if (!limit) return none("no_limit", 0);
  const days = changed.has(instance.name) ? 0 : 21;
  if (days < needed) return none("collecting", days);
  const step = 256 * 1024 ** 2;
  const share = (key: string, usual: number) => Number(setting(key) ?? usual) / 100;
  const peak = Math.min(limit, Math.round((profiles.get(instance.name)?.memory ?? 0) * 1.1));
  const full = peak >= limit * share("right_size_nearly_full_percent", 90);
  const value = Math.ceil(((full ? limit : peak) * (1 + margin / 100)) / step) * step;
  if (!full && value > limit * (1 - share("right_size_saving_percent", 30))) return none("no_change", days);
  return {
    ...none(null, days),
    advice: [
      {
        knob: "odoo_memory_limit",
        direction: full ? "raise" : "lower",
        limit,
        peak,
        value: `${value / 1024 ** 2}m`,
      },
    ],
  };
}

export function resourcesOf(instance: Instance): InstanceResources {
  seed();
  const defaults = stageDefaults(instance.stage);
  const mine = own.get(instance.name) ?? {};
  const limits = { ...defaults, ...mine };
  return {
    stage: instance.stage,
    priority: priority(instance.stage),
    limits,
    own: mine,
    stage_defaults: defaults,
    maxima: Object.fromEntries(RESOURCE_KNOBS.map((k) => [k, setting(`resources_max_${k}`) ?? 0])) as ResourceLimits,
    odoo_defaults: ODOO_DEFAULTS,
    unlimited:
      !memoryBytes(limits.odoo_memory_limit) &&
      !memoryBytes(limits.db_memory_limit) &&
      !Number(limits.odoo_cpu_limit) &&
      !Number(limits.db_cpu_limit),
    pending: pending.has(instance.name),
    storage: storageOf(instance),
    warnings: warningsOf(limits),
    suggestion: suggestionOf(instance),
    sizes: [
      { name: "Small", cpu: 1, memory: "1g" },
      { name: "Medium", cpu: 2, memory: "2g" },
      { name: "Large", cpu: 4, memory: "4g" },
    ],
    server: {
      cores: CORES,
      memory_bytes: MEMORY_TOTAL,
      usable_bytes: USABLE,
      reserved_bytes: reservations().total_bytes,
    },
  };
}

/** What may not work well with these limits (resources.warnings); nothing here refuses anything. */
export function warningsOf(limits: ResourceLimits): InstanceResources["warnings"] {
  const warnings: InstanceResources["warnings"] = [];
  const reserved = reservations().total_bytes;
  if (reserved > USABLE)
    warnings.push({
      code: "reserved_over_usable",
      text: "The memory reserved for instances is more than this server can spare for them.",
      values: { reserved_bytes: reserved, usable_bytes: USABLE },
    });
  const workers = Number(limits.odoo_workers);
  if (workers > 2 * CORES + 1)
    warnings.push({
      code: "workers_over_cores",
      text: `${workers} workers on ${CORES} cores.`,
      values: { workers, cores: CORES, suggested: 2 * CORES + 1 },
    });
  const container = memoryBytes(limits.odoo_memory_limit);
  const cron = Number(limits.odoo_cron_threads) === -1 ? 0 : Number(limits.odoo_cron_threads) || 2;
  const soft = (Number(limits.odoo_limit_memory_soft_mb) || 2048) * 1024 ** 2;
  if (container && workers && container < ((workers + cron) * soft) / 2)
    warnings.push({
      code: "workers_memory",
      text: "The workers may need more memory than the limit.",
      values: { workers, cron, limit_bytes: container },
    });
  return warnings;
}

/** The instance's own limits from a request, checked as the backend checks them (resources.clean): the workers are
 *  bound by RESOURCES_MAX_ODOO_WORKERS unless `bounded` (a project's or a branch's values, checked against every
 *  maximum by the caller); memory reads in any unit of lib/memory and is kept in Docker units. */
export function cleanLimits(data: unknown, bounded = false): Partial<ResourceLimits> {
  if (!data || typeof data !== "object")
    throw new Problem(400, 'Send the limits to set: {"limits": {"odoo_workers": 2}}.');
  const found: Partial<ResourceLimits> = {};
  for (const [knob, value] of Object.entries(data as Record<string, unknown>)) {
    if (!RESOURCE_KNOBS.includes(knob as ResourceKnob)) throw new Problem(400, `Unknown limits: ${knob}.`);
    if (value == null || value === "") continue;
    const k = knob as ResourceKnob;
    const text = String(value).trim().toLowerCase();
    if (k === "odoo_cron_threads" && (text === "off" || text === "-1")) {
      found[k] = -1;
    } else if (k in INTEGER) {
      if (!/^\d+$/.test(text)) throw new Problem(400, `${k}: a whole number from 0 is expected.`);
      if (Number(text) > INTEGER[k]!) throw new Problem(400, `${k}: at most ${INTEGER[k]}.`);
      found[k] = Number(text);
    } else if (k.endsWith("cpu_limit")) {
      const cores = Number(text);
      if (!Number.isFinite(cores) || cores < 0)
        throw new Problem(400, `${k}: a number of processor cores from 0 is expected.`);
      if (cores > CORES) throw new Problem(400, `${k}: this server has ${CORES} cores; no more can be given.`);
      found[k] = Math.round(cores * 100) / 100;
    } else {
      const normal = memoryText(text);
      if (normal == null) throw new Problem(400, `${k}: a quantity of memory is expected (512m, 2g, 2GB), or 0.`);
      if (normal !== "0" && memoryBytes(normal) < 128 * 1024 ** 2)
        throw new Problem(400, `${k}: at least 128m, or 0 for no limit.`);
      found[k] = normal;
    }
  }
  const soft = Number(found.odoo_limit_memory_soft_mb ?? 0);
  const hard = Number(found.odoo_limit_memory_hard_mb ?? 0);
  if (soft && hard && soft > hard)
    throw new Problem(400, "The soft memory limit per worker is above the hard one: Odoo would stop requests first.");
  const most = Number(setting("resources_max_odoo_workers") ?? 0);
  if (!bounded && most && Number(found.odoo_workers ?? 0) > most)
    throw new Problem(
      400,
      `odoo_workers: at most ${most}, the administrator's maximum (Settings, Resources: RESOURCES_MAX_ODOO_WORKERS).`,
    );
  return found;
}

export function setOwn(instance: Instance, limits: Partial<ResourceLimits>) {
  seed();
  own.set(instance.name, limits);
  changed.add(instance.name);
}

/** After a change of stage: the containers keep the old weights until the instance restarts. */
export const markPending = (name: string) => pending.add(name);
export const applied = (name: string) => pending.delete(name);
