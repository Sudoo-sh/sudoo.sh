// Jobs as the panel runs them: queued, then one step after another (an image download with its progress), then
// done. Each change goes out as the live events the real server sends ("job", "instance"); the technical log stays
// on the "server" (never sent, as on a real panel), and the instance
// changes when the job ends (a new commit, paused, restored...).

import type { Instance, InstanceBackup, Job, JobRef } from "@/api/types";
import { runsOdoo } from "@/lib/runs";
import { publish } from "./bus";
import { stepLines, type LogContext } from "./logs";
import { listed, shown } from "./metrics";
import { addJob, backups, contextOf, instances, jobs, logs, profiles, record, session } from "./state";
import { hex, iso, pause, SECOND } from "./util";
import { hasNewer, instanceUpdates } from "./odoo-updates";
import { describe as backupSchedule } from "./backup-schedule";

export const reference = (job: Job): JobRef & { links: { self: string } } => ({
  id: job.id,
  action: job.action,
  status: job.status,
  progress_percent: job.progress_percent,
  expected_steps: job.expected_steps ?? null,
  links: { self: `/api/v1/jobs/${job.id}` },
});

/** An instance as GET /instances/<name> answers: with its backups, recent commits and jobs. */
export function full(instance: Instance): Instance {
  const own: InstanceBackup[] = backups
    .filter((b) => b.instance === instance.name)
    .map((b) => ({
      file: b.file,
      kind: b.kind,
      database: b.db,
      size_bytes: b.size,
      created_at: iso(b.created * 1000)!,
      revision: b.revision ?? null,
      comment: b.comment ?? null,
    }));
  const restorable = own.find((b) => ["manual", "daily", "hourly", "deletion"].includes(b.kind));
  const newer = runsOdoo(instance) && hasNewer(instance, instances.values());
  return {
    ...shown(instance),
    newer_odoo_image: newer,
    odoo_updates: runsOdoo(instance) ? instanceUpdates(instance, newer) : null,
    backups: own,
    restorable_backup: restorable?.file ?? null,
    backup_schedule: backupSchedule(instance),
    recent_jobs: jobs
      .filter((j) => j.instance === instance.name)
      .slice(0, 15)
      .map(reference),
  };
}

export const announce = (instance: Instance) => publish("instance", instance.name, listed(instance));

export interface Plan {
  instance: string;
  action: string;
  kind: string;
  steps: string[];
  /** how long each step takes, in seconds */
  seconds?: number | number[];
  context?: LogContext;
  /** while it runs */
  status?: Instance["status"];
  notes?: Job["notes"];
  onStart?: () => void;
  /** as step `index` starts (a seamless update enters its phases) */
  onStep?: (job: Job, index: number) => void;
  /** after the last step, before the job ends */
  onFinish?: (job: Job) => void;
  onDone?: (job: Job) => void;
  /** how the new code was switched in, from the start (a restart that would have been seamless says why) */
  switch?: Job["switch"];
  /** it stays queued while this is true (the plugin jobs run one after the other) */
  waits?: () => boolean;
  /** the plugin jobs have no instance */
  panel?: boolean;
}

const progress = (job: Job, expected: number) => {
  const done = job.steps.filter((s) => s.status === "done").length;
  return Math.min(99, Math.round((100 * done) / Math.max(expected, job.steps.length)));
};

export function startJob(plan: Plan): Job {
  const job: Job = {
    id: hex(12),
    instance: plan.instance,
    action: plan.action,
    kind: plan.kind,
    status: "queued",
    progress_percent: 0,
    expected_steps: plan.steps.length,
    requested_by: session.user,
    started_at: iso(Date.now()),
    finished_at: null,
    steps: [],
    notes: [],
    error: null,
    switch: plan.switch ?? null,
  };
  addJob(job, "");
  const instance = plan.panel ? null : instances.get(plan.instance);
  const context =
    plan.context ??
    (instance
      ? contextOf(instance)
      : { name: plan.instance, database: "", version: "", edition: "community" as const });

  const sync = () => {
    publish("job", job.id, job);
    if (instance && instances.has(instance.name)) {
      instance.current_job =
        job.status === "success" || job.status === "failed"
          ? null
          : {
              ...reference(job),
              steps: job.steps.map((s) => ({ ...s })),
              switch: job.switch ? structuredClone(job.switch) : null,
            };
      announce(instance);
    }
  };
  const write = (text: string) => {
    logs.set(job.id, (logs.get(job.id) ?? "") + text); // the "server's log": never sent
  };

  if (instance) {
    record(session.user, `instance action: ${plan.action}`, { instance: instance.name });
    const profile = profiles.get(instance.name);
    if (profile) {
      profile.boostFrom = Date.now();
      profile.boostUntil = Date.now() + 40 * SECOND;
    }
  }
  sync();

  void (async () => {
    await pause(500);
    while (plan.waits?.()) await pause(300);
    job.status = "running";
    if (instance && plan.status) instance.status = plan.status;
    plan.onStart?.();
    sync();
    for (const [i, title] of plan.steps.entries()) {
      for (const step of job.steps) if (step.status === "running") step.status = "done";
      job.steps.push({ title, status: "running", started_at: iso(Date.now()), progress: null, progress_percent: null });
      job.progress_percent = progress(job, plan.steps.length);
      plan.onStep?.(job, i);
      write(`\n== ${title}\n`);
      sync();
      const output = stepLines(title, context);
      const seconds = Array.isArray(plan.seconds) ? (plan.seconds[i] ?? 2) : (plan.seconds ?? 2.2);
      const each = (seconds * SECOND) / (output.length + 1);
      const download = /^Downloading (Odoo \S+)/.exec(title);
      const step = job.steps[job.steps.length - 1]!;
      for (const [k, line] of output.entries()) {
        await pause(each * (0.6 + Math.random() * 0.8));
        write(`${line}\n`);
        if (download) {
          // the progress a real download shows on its step (instances/integrity.py pull_progress)
          step.progress = `Downloading ${download[1]}: ${k + 1} of ${output.length} parts`;
          step.progress_percent = Math.round((100 * (k + 1)) / output.length);
          sync();
        }
      }
      await pause(each);
    }
    for (const step of job.steps) step.status = "done";
    plan.onFinish?.(job);
    for (const note of plan.notes ?? []) {
      job.notes.push(note);
      write(`[${note.level}] ${note.text}\n`);
    }
    job.status = "success";
    job.progress_percent = 100;
    job.finished_at = iso(Date.now());
    if (!instance || instances.has(instance.name)) plan.onDone?.(job);
    sync();
  })();
  return job;
}
