// The deploy queue in the demo (src/sudoo/instances/deploy_queue.py): a seamless update waits for room on the server
// for its second copy of Odoo. The demo opens with two waiting (a production instance short of memory, a staging one
// behind it); Get latest code on a seamless instance waits too while another seamless update runs or the instance is
// busy, and starts by itself once that ends. "Update now with a restart" and Cancel work as in the real panel.

import type { QueuedDeploy, Stage } from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { effective, projectById } from "./build-options";
import { setting } from "./state";
import { iso, MINUTE } from "./util";

const GB = 2 ** 30;
const RANK: Record<Stage, number> = { production: 0, staging: 1, development: 2 };

type Item = Omit<QueuedDeploy, "position" | "status" | "restart_at" | "when_full" | "when_full_source"> & {
  at: number;
};
const items: Item[] = [];
let seeded = false;

/** The instance's choice when the server is full: its branch's build option, else the server's for its stage. */
export function whenFullOf(instance: Instance): Pick<QueuedDeploy, "when_full" | "when_full_source"> {
  const project = instance.project ? projectById(instance.project.id) : undefined;
  const found = project && instance.git.branch ? effective(project, instance.git.branch) : null;
  const chosen = (found?.values.when_full as string | undefined) ?? "server";
  if (chosen !== "server")
    return {
      when_full: chosen as QueuedDeploy["when_full"],
      when_full_source: found?.sources.when_full === "branch" ? "branch" : "project",
    };
  const value = String(setting(`seamless_when_full_${instance.stage}`) ?? "wait");
  return { when_full: value as QueuedDeploy["when_full"], when_full_source: "server" };
}

const ordered = () =>
  [...items].sort((a, b) => RANK[a.stage] - RANK[b.stage] || a.at - b.at || a.id.localeCompare(b.id));

export function view(item: Item, instance: Instance | undefined): QueuedDeploy {
  const position = ordered().indexOf(item) + 1;
  const full = instance ? whenFullOf(instance) : { when_full: "wait" as const, when_full_source: "server" as const };
  const wait = Number(setting("seamless_queue_max_wait_minutes") ?? 60);
  const { at: _at, ...rest } = item;
  return {
    ...rest,
    ...full,
    position,
    restart_at: full.when_full === "wait_then_restart" ? iso(Date.parse(item.since) + wait * MINUTE) : null,
    settles_at: item.reason === "settling" ? iso(Date.now() + 12_000) : null,
    status:
      item.reason === "settling" ? "Waiting for more pushes" : `Waiting for room on the server (position ${position})`,
  };
}

/** The demo's opening queue: production waits for memory, a staging update (three pushes) waits behind it. */
export function seed(find: (name: string) => Instance | undefined) {
  if (seeded) return;
  seeded = true;
  const now = Date.now();
  const add = (name: string, extra: Partial<Item>, ago: number) => {
    const instance = find(name);
    if (!instance) return;
    items.push({
      id: `dq-${name}`,
      kind: "deploy",
      instance: name,
      stage: instance.stage,
      user: "system",
      created_at: Math.round((now - ago) / 1000),
      since: iso(now - ago)!,
      updated_at: null,
      reason: "room",
      needed_bytes: 2.4 * GB,
      free_bytes: 1.1 * GB,
      pushes: 1,
      restart_now: false,
      at: now - ago,
      ...extra,
    });
  };
  // two pushes a moment ago: one update of both starts unless a third arrives (it stays, to be looked at)
  add("acme-retail-pos-refunds", { reason: "settling", needed_bytes: null, free_bytes: null, pushes: 2 }, 8_000);
  add("zahra-clinic-appointments", { reason: "turn", needed_bytes: 1.6 * GB, pushes: 3 }, 4 * MINUTE);
}

export const all = () => ordered();
export const itemOf = (name: string) => items.find((i) => i.instance === name);

/** Get latest code that cannot start now: a new item, or a push added to the waiting one (one update of the newest). */
export function enqueue(instance: Instance, reason: QueuedDeploy["reason"], user: string): Item {
  const found = itemOf(instance.name);
  if (found) {
    Object.assign(found, { pushes: found.pushes + 1, reason, updated_at: iso(Date.now()) });
    return found;
  }
  const now = Date.now();
  const item: Item = {
    id: `dq-${instance.name}-${now.toString(36)}`,
    kind: "deploy",
    instance: instance.name,
    stage: instance.stage,
    user,
    created_at: Math.round(now / 1000),
    since: iso(now)!,
    updated_at: null,
    reason,
    needed_bytes: reason === "room" || reason === "parallel" ? 1.8 * GB : null,
    free_bytes: null,
    pushes: 1,
    restart_now: false,
    at: now,
  };
  items.push(item);
  return item;
}

export function take(name: string): Item | undefined {
  const found = itemOf(name);
  if (found) items.splice(items.indexOf(found), 1);
  return found;
}
