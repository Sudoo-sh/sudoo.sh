// Seamless updates in the demo (src/sudoo/instances/seamless.py): Get latest code on an instance whose mode is
// seamless (its branch's build option update_mode, else the project's, else SEAMLESS_UPDATES_<STAGE>) runs the five
// phases "Preparing new version -> Checking -> Switching -> Finishing -> Done" instead of a restart, and the job and
// its build carry `switch` as the real panel's do. Nothing really restarts: the demo has no Odoo.

import type { InstanceDeploy, Job, SwitchPhase, SwitchRecord } from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { SWITCH_PHASES } from "@/api/types";
import { effective, projectById } from "./build-options";
import { publish } from "./bus";
import { setting } from "./state";

/** The job's steps, as the real relay writes them (the first one checks GitHub, before the phases start). */
export const SEAMLESS_STEPS = [
  "Checking for new code",
  "Preparing the new version beside the running one",
  "Checking the new version",
  "Switching visitors to the new version",
  "Finishing: the instance's own Odoo takes over",
];
/** the phase each step enters */
const PHASE_OF: (SwitchPhase | null)[] = [null, "preparing", "checking", "switching", "finishing"];
/** the checks take longest, the switch is quick */
export const SEAMLESS_SECONDS = [1.5, 3, 4.5, 2.5, 3.5];

/** The instance's mode and where it comes from, as GET /instances/<name>/deploy answers. */
export function modeOf(instance: Instance): Pick<InstanceDeploy, "mode" | "mode_source"> {
  const project = instance.project ? projectById(instance.project.id) : undefined;
  const found = project && instance.git.branch ? effective(project, instance.git.branch) : null;
  const chosen = found?.values.update_mode ?? "server";
  if (chosen !== "server")
    return { mode: chosen, mode_source: found?.sources.update_mode === "branch" ? "branch" : "project" };
  const value = setting(`seamless_updates_${instance.stage}`);
  return { mode: value === "seamless" ? "seamless" : "restart", mode_source: "server" };
}

/** Whether Get latest code on this instance runs as a seamless update: its mode, and Odoo running. */
export const seamlessFor = (instance: Instance) => modeOf(instance).mode === "seamless" && instance.status === "online";

const record = (): SwitchRecord => ({
  mode: "seamless",
  phase: null,
  phases: SWITCH_PHASES.map((id) => ({ id, status: "pending", started_at: null, finished_at: null })),
  downtime_seconds: null,
  fallback_reason: null,
});

function enter(job: Job, phase: SwitchPhase) {
  const found = (job.switch ??= record());
  const now = new Date().toISOString();
  for (const entry of found.phases) {
    if (entry.status === "running") Object.assign(entry, { status: "done", finished_at: now });
    if (entry.id === phase) Object.assign(entry, { status: phase === "done" ? "done" : "running", started_at: now });
    if (entry.id === phase && phase === "done") entry.finished_at = now;
  }
  found.phase = phase;
  if (phase === "done") found.downtime_seconds = 0;
  publish("deploy", job.instance, { instance: job.instance, job: job.id, ...found });
}

/** startJob's hooks: each step enters its phase; the end is Done with no downtime. */
export const seamlessHooks = {
  onStep: (job: Job, index: number) => {
    const phase = PHASE_OF[index];
    if (phase) enter(job, phase);
  },
  onFinish: (job: Job) => enter(job, "done"),
};

/** A restart that would have been seamless says why, as the real panel's note does. */
export function restartReason(instance: Instance): SwitchRecord | null {
  if (modeOf(instance).mode !== "seamless" || instance.status === "online") return null;
  return {
    mode: "restart",
    phase: null,
    phases: [],
    downtime_seconds: null,
    fallback_reason: "Odoo is not running, so there is nothing to keep serving: it starts with the new code.",
  };
}

/** GET /instances/<name>/deploy */
export function deployStatus(instance: Instance, running: Job | undefined): InstanceDeploy {
  const live = running?.switch?.mode === "seamless" && running.status === "running" ? running.switch : null;
  return {
    ...modeOf(instance),
    engine_supports: true,
    deploy: live
      ? {
          phase: live.phase,
          serving: live.phase === "finishing" ? "candidate" : "normal",
          target: null,
          previous: instance.git.commit?.sha ?? null,
          started_at: running?.started_at ? Date.parse(running.started_at) / 1000 : null,
          job: running?.id ?? null,
          switch: live,
        }
      : null,
    previous_code: null,
  };
}
