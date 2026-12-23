// Upgrades with a hold in the demo (src/sudoo/instances/seamless_upgrade.py): Get latest code on a production
// instance whose upgrade mode is rehearse_then_hold stands for an update that upgrades modules. The upgrade is
// rehearsed on a copy, and as the rehearsal took longer than SEAMLESS_LONG_UPGRADE_MINUTES, an instance whose long
// upgrades ask waits as "Ready to apply (~N min)"; Apply now (POST /instances/<name>/deploy/apply) then holds visitors,
// takes the fast snapshot, upgrades and starts the new code. Other stages keep the phase 1 behaviour. Nothing really
// runs: the demo has no Odoo.

import type { InstanceDeploy, Job, PendingUpgrade, SwitchPhase, SwitchRecord } from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { UPGRADE_PHASES } from "@/api/types";
import { effective, projectById } from "./build-options";
import { publish } from "./bus";
import { setting } from "./state";

type Source = "branch" | "project" | "server";

/** The rehearsal: the job's steps, as the real panel writes them, and how long each takes */
export const REHEARSAL_STEPS = [
  "Checking for new code",
  "Preparing the new version beside the running one",
  "Rehearsing the upgrade on a copy of the database",
];
export const REHEARSAL_SECONDS = [1.5, 2.5, 5];
const REHEARSAL_PHASES: (SwitchPhase | null)[] = [null, "preparing", "rehearsing"];
/** Apply now: hold, snapshot, upgrade, start */
export const APPLY_STEPS = [
  "Holding visitors while the upgrade is applied",
  "Taking a fast snapshot of the database and its files",
  "Upgrading modules: sale_extra, stock_extra",
  "Starting Odoo",
];
export const APPLY_SECONDS = [2, 2, 5, 3];
const APPLY_PHASES: (SwitchPhase | null)[] = ["holding", "upgrading", null, null];
/** what the demo's rehearsal "measured": seven minutes, above the default limit of five */
const ESTIMATE_SECONDS = 420;
const MODULES = ["sale_extra", "stock_extra"];

/** rehearsed upgrades waiting for approval, by instance */
const waiting = new Map<string, PendingUpgrade>();

function chosen<T extends string>(instance: Instance, key: "upgrade_mode" | "long_upgrade_action", server: T) {
  const project = instance.project ? projectById(instance.project.id) : undefined;
  const found = project && instance.git.branch ? effective(project, instance.git.branch) : null;
  const value = found?.values[key] ?? "server";
  if (value !== "server")
    return { value: value as T, source: (found?.sources[key] === "branch" ? "branch" : "project") as Source };
  return { value: server, source: "server" as Source };
}

/** The upgrade part of GET /instances/<name>/deploy */
export function upgradeStatus(
  instance: Instance,
): Pick<
  InstanceDeploy,
  "upgrade_mode" | "upgrade_mode_source" | "long_upgrade_action" | "long_upgrade_action_source" | "pending_upgrade"
> {
  const mode = chosen(
    instance,
    "upgrade_mode",
    setting(`seamless_upgrade_mode_${instance.stage}`) === "restart" ? "restart" : "rehearse_then_hold",
  );
  const action = chosen(
    instance,
    "long_upgrade_action",
    setting(`seamless_long_upgrade_action_${instance.stage}`) === "proceed" ? "proceed" : "ask",
  );
  return {
    upgrade_mode: mode.value as "rehearse_then_hold" | "restart",
    upgrade_mode_source: mode.source,
    long_upgrade_action: action.value as "ask" | "proceed",
    long_upgrade_action_source: action.source,
    pending_upgrade: waiting.get(instance.name) ?? null,
  };
}

/** Whether Get latest code on this instance rehearses an upgrade: production, the mode, and Odoo running. */
export const upgradeFor = (instance: Instance) =>
  instance.stage === "production" &&
  instance.status === "online" &&
  upgradeStatus(instance).upgrade_mode === "rehearse_then_hold";

/** Whether the rehearsal ends waiting for approval (a long upgrade whose stage asks) */
const asks = (instance: Instance) =>
  upgradeStatus(instance).long_upgrade_action === "ask" &&
  ESTIMATE_SECONDS > Number(setting("seamless_long_upgrade_minutes") ?? 5) * 60;

export const pendingOf = (name: string) => waiting.get(name) ?? null;
export const forget = (name: string) => waiting.delete(name);

function record(): SwitchRecord {
  return {
    mode: "rehearse_then_hold",
    phase: null,
    phases: UPGRADE_PHASES.map((id) => ({ id, status: "pending", started_at: null, finished_at: null })),
    downtime_seconds: null,
    fallback_reason: null,
    estimate_seconds: null,
  };
}

function enter(job: Job, phase: SwitchPhase, status: "running" | "done" | "waiting" | "skipped" = "running") {
  const found = (job.switch ??= record());
  const now = new Date().toISOString();
  for (const entry of found.phases) {
    if (entry.status === "running" && entry.id !== phase) Object.assign(entry, { status: "done", finished_at: now });
    if (entry.id === phase)
      Object.assign(entry, {
        status,
        started_at: entry.started_at ?? now,
        finished_at: status === "running" || status === "waiting" ? null : now,
      });
  }
  if (status === "running" || status === "waiting") found.phase = phase;
  publish("deploy", job.instance, { instance: job.instance, job: job.id, ...found });
}

/** The rehearsal's hooks; at its end, a long upgrade that asks waits, one that proceeds is applied at once. */
export function rehearsalHooks(instance: Instance, apply: () => void) {
  return {
    onStep: (job: Job, index: number) => {
      const phase = REHEARSAL_PHASES[index];
      if (phase) enter(job, phase);
    },
    onFinish: (job: Job) => {
      job.switch!.estimate_seconds = ESTIMATE_SECONDS;
      enter(job, "rehearsing", "done");
      if (asks(instance)) {
        enter(job, "approval", "waiting");
        waiting.set(instance.name, {
          target: "f3c9a17",
          previous: instance.git.commit?.sha ?? "",
          modules: MODULES,
          estimate_seconds: ESTIMATE_SECONDS,
          estimate_minutes: Math.ceil(ESTIMATE_SECONDS / 60),
          rehearsed_at: Date.now() / 1000,
          apply_at: null,
          scheduled_by: null,
          job: job.id,
        });
        job.notes.push({
          level: "info",
          text: `Ready to apply (~${Math.ceil(ESTIMATE_SECONDS / 60)} min): the upgrade was rehearsed and waits for Apply now or Apply at.`,
        });
      } else {
        enter(job, "approval", "skipped");
      }
    },
    onDone: () => {
      if (!waiting.has(instance.name)) apply();
    },
  };
}

/** Apply now's hooks: the phases of the hold and the upgrade, then Done with how long visitors were held. */
export function applyHooks(rehearsal: Job | undefined) {
  return {
    onStep: (job: Job, index: number) => {
      if (index === 0) {
        job.switch = rehearsal?.switch ? structuredClone(rehearsal.switch) : record();
        enter(job, "approval", "done");
      }
      const phase = APPLY_PHASES[index];
      if (phase) enter(job, phase);
    },
    onFinish: (job: Job) => {
      enter(job, "upgrading", "done");
      enter(job, "done", "done");
      job.switch!.downtime_seconds = APPLY_SECONDS.slice(1).reduce((a, b) => a + b, 0);
    },
  };
}

/** Apply at: stores the time (null cancels) */
export function schedule(name: string, at: number | null, by: string) {
  const found = waiting.get(name);
  if (found) Object.assign(found, { apply_at: at, scheduled_by: at ? by : null });
}
