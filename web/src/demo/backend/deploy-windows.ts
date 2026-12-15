// The demo's deploy windows (src/sudoo/projects/deploy_windows.py, deploy_policy.py): the policies of each project,
// stage and branch (a lower level wins unless a level above locked its policy), what a policy means now, the updates
// waiting, the schedules and the log of what was applied. The demo looks for the next opening in five-minute steps
// over two weeks, enough to show it; the panel works it out exactly.

import type {
  DeployKind,
  DeployLevel,
  DeployLogEntry,
  DeployPolicy,
  DeployState,
  DeployWaiting,
  Stage,
} from "@/api/types";
import { policyProblem } from "@/lib/deploy-windows";
import { setting } from "./state";
import { iso, MINUTE, Problem } from "./util";

interface Level {
  policy: DeployPolicy | null;
  locked?: boolean;
  changed_by?: string;
  changed_at?: number;
}

const levels = new Map<string, Level>(); // "<project>", "<project>\n@<stage>", "<project>\n<branch>"
const waiting = new Map<string, DeployWaiting & { branch: string; project: string }>(); // by instance
const logs = new Map<string, DeployLogEntry[]>(); // by project
const STAGES: Stage[] = ["production", "staging", "development"];
const EMPTY: DeployPolicy = { timezone: null, windows: [], freezes: [] };

export function seedDeployWindows() {
  levels.clear();
  waiting.clear();
  logs.clear();
}

const keyOf = (project: string, stage?: Stage, branch?: string) =>
  branch ? `${project}\n${branch}` : stage ? `${project}\n@${stage}` : project;
const own = (key: string): Level => levels.get(key) ?? { policy: null };
export const enabled = () => setting("deploy_windows_enabled") !== false;
const serverZone = () => String(setting("deploy_window_timezone") || setting("timezone") || "UTC");

/** The policy of a level with the levels above it, and where it comes from. */
export function resolve(project: string, stage?: Stage, branch?: string) {
  const chain: [DeployLevel, Level][] = [["project", own(keyOf(project))]];
  if (stage) chain.push(["stage", own(keyOf(project, stage))]);
  if (stage && branch) chain.push(["branch", own(keyOf(project, undefined, branch))]);
  let policy = EMPTY;
  let source: DeployLevel = "server";
  let lockedBy: DeployLevel | null = null;
  const ignored: DeployLevel[] = [];
  for (const [name, level] of chain) {
    if (level.policy) {
      if (lockedBy) ignored.push(name);
      else [policy, source] = [level.policy, name];
    }
    if (level.locked && !lockedBy) lockedBy = name;
  }
  return { policy, source, locked_by: lockedBy, ignored };
}

/** The lock above a level (null: it may have its own policy). */
export function bound(project: string, level: "stage" | "branch", stage?: Stage): DeployLevel | null {
  if (own(keyOf(project)).locked) return "project";
  if (level === "branch" && stage && own(keyOf(project, stage)).locked) return "stage";
  return null;
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const formats = new Map<string, Intl.DateTimeFormat>();
function formatIn(zone: string) {
  let found = formats.get(zone);
  if (!found) {
    found = new Intl.DateTimeFormat("en", {
      timeZone: zone,
      weekday: "short",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    });
    formats.set(zone, found);
  }
  return found;
}
function local(ms: number, zone: string) {
  const parts = formatIn(zone).formatToParts(new Date(ms));
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return {
    weekday: WEEKDAYS.indexOf(part("weekday")),
    minute: Number(part("hour")) * 60 + Number(part("minute")),
    day: `${part("year")}-${part("month")}-${part("day")}`,
  };
}
const minutes = (text: string) => Number(text.slice(0, 2)) * 60 + Number(text.slice(3, 5));

function stateAt(policy: DeployPolicy, zone: string, ms: number) {
  const at = local(ms, zone);
  const freeze = policy.freezes.find((f) => f.start <= at.day && at.day <= f.end) ?? null;
  if (freeze) return { open: false, freeze };
  if (policy.windows.length === 0) return { open: true, freeze: null };
  const open = policy.windows.some((w) => {
    const [start, end] = [minutes(w.start), minutes(w.end)];
    if (start < end) return w.days.includes(at.weekday) && at.minute >= start && at.minute < end;
    return (
      (w.days.includes(at.weekday) && at.minute >= start) || (w.days.includes((at.weekday + 6) % 7) && at.minute < end)
    );
  });
  return { open, freeze: null };
}

export function describe(policy: DeployPolicy, now = Date.now()): DeployState {
  const zone = policy.timezone || serverZone();
  const restricted = policy.windows.length > 0 || policy.freezes.length > 0;
  const current = stateAt(policy, zone, now);
  let next: number | null = current.open ? now : null;
  if (!current.open) {
    const start = Math.ceil(now / (5 * MINUTE)) * 5 * MINUTE;
    for (let at = start; at < now + 14 * 24 * 60 * MINUTE; at += 5 * MINUTE)
      if (stateAt(policy, zone, at).open) {
        next = at;
        break;
      }
  }
  const status = !enabled() || current.open ? "open" : current.freeze ? "frozen" : next ? "waiting" : "no_opening";
  return {
    restricted,
    open: !enabled() || current.open,
    status,
    freeze: enabled() ? current.freeze : null,
    next_opening: iso(next),
    timezone: zone,
    utc_offset: offset(zone, now),
    enabled: enabled(),
  };
}

function offset(zone: string, ms: number) {
  const name =
    new Intl.DateTimeFormat("en", { timeZone: zone, timeZoneName: "longOffset" })
      .formatToParts(new Date(ms))
      .find((p) => p.type === "timeZoneName")?.value ?? "GMT";
  const found = name.replace("GMT", "");
  return found === "" ? "+00:00" : found;
}

export function checkPolicy(raw: unknown): DeployPolicy | null {
  if (raw == null) return null;
  const policy = raw as DeployPolicy;
  if (!Array.isArray(policy.windows) || !Array.isArray(policy.freezes))
    throw new Problem(400, 'policy: {"timezone", "windows", "freezes"}.');
  const problem = policyProblem(policy);
  if (problem) throw new Problem(400, `policy: ${problem}.`);
  return {
    timezone: policy.timezone || null,
    windows: policy.windows.map((w) => ({ ...w, days: [...new Set(w.days)].sort() })),
    freezes: policy.freezes.map((f) => ({ ...f, reason: f.reason.trim() })),
  };
}

export function change(
  project: string,
  values: { policy?: unknown; locked?: unknown },
  by: string,
  stage?: Stage,
  branch?: string,
) {
  const key = keyOf(project, stage, branch);
  const before = own(key);
  levels.set(key, {
    policy: "policy" in values ? checkPolicy(values.policy) : before.policy,
    locked: "locked" in values ? values.locked === true : before.locked,
    changed_by: by,
    changed_at: Date.now(),
  });
}

export const ownOf = (project: string, stage?: Stage, branch?: string) => own(keyOf(project, stage, branch));

export function waitingOf(instances: string[]) {
  for (const name of instances) {
    const found = waiting.get(name);
    if (found) return found;
  }
  return null;
}
export const waitingIn = (project: string) => [...waiting.values()].filter((w) => w.project === project);

export function schedule(
  project: string,
  branch: string,
  instances: string[],
  at: string,
  by: string,
  reason: string,
  forced: boolean,
) {
  for (const name of instances) {
    const found = waiting.get(name) ?? {
      instance: name,
      project,
      branch,
      since: iso(Date.now()),
      head: null,
      pushes: 0,
      count: 0,
      commits: [],
      scheduled: null,
    };
    waiting.set(name, { ...found, scheduled: { at, by, reason, forced } });
  }
}
export function cancel(instances: string[]) {
  for (const name of instances) {
    const found = waiting.get(name);
    if (!found) continue;
    if (found.pushes) waiting.set(name, { ...found, scheduled: null });
    else waiting.delete(name);
  }
}
export function applied(
  project: string,
  branch: string,
  instance: string,
  kind: DeployKind,
  by: string,
  reason: string,
  job: string,
) {
  const found = waiting.get(instance);
  waiting.delete(instance);
  logs.set(
    project,
    [
      {
        at: iso(Date.now()),
        branch,
        instance,
        kind,
        by,
        reason,
        commits: found?.count ?? 0,
        head: found?.head ?? null,
        job,
      },
      ...(logs.get(project) ?? []),
    ].slice(0, 50),
  );
}
export const logOf = (project: string, branch?: string) =>
  (logs.get(project) ?? []).filter((e) => branch == null || e.branch === branch).slice(0, 20);
export { STAGES };
