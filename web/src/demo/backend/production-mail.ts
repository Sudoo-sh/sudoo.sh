// The demo's production outgoing mail switch, as src/sudoo/mailcatcher/production.py answers: made-up figures for each
// production instance (its outgoing mail servers, the e-mails waiting and failed), Blocked remembering which servers
// it switched off, Allowed turning back on only those (and discarding stale waiting e-mails when chosen), and "Send the
// queue now" refused while blocked or while the cron workers are off. Nothing is sent anywhere.

import type { ProductionMailResult, ProductionMailState } from "@/api/production-mail";
import type { OdooInstance as Instance } from "@/lib/runs";
import { resourcesOf } from "./resources";
import { setting } from "./state";
import { hash, HOUR, Problem, seeded } from "./util";

interface Mailbox {
  servers: Map<number, boolean>;
  /** hours old of each waiting e-mail */
  waiting: number[];
  failed: number;
  block: { at: number; by: string; reason: string; servers: number[] } | null;
}

const boxes = new Map<string, Mailbox>();

function box(name: string): Mailbox {
  let found = boxes.get(name);
  if (!found) {
    const random = seeded(hash(`mail:${name}`));
    const count = 1 + Math.floor(random() * 2);
    found = {
      servers: new Map(Array.from({ length: count }, (_, i) => [i + 1, true] as [number, boolean])),
      waiting: Array.from({ length: 2 + Math.floor(random() * 5) }, () => Math.round(random() * 40 * 10) / 10),
      failed: Math.floor(random() * 3),
      block: null,
    };
    boxes.set(name, found);
  }
  return found;
}

const staleHours = () => Number(setting("production_mail_stale_hours") ?? 24);
const alertHours = () => Number(setting("production_mail_block_alert_hours") ?? 4);

export function cronOff(instance: Instance) {
  return Number(resourcesOf(instance).limits.odoo_cron_threads) === -1;
}

export function mailState(instance: Instance, canChange: boolean): ProductionMailState {
  if (setting("production_mail_switch") === false) return { available: false };
  if (instance.stage !== "production") return { available: true, production: false };
  const found = box(instance.name);
  const now = Date.now();
  const oldest = found.waiting.length ? Math.max(...found.waiting) : null;
  const hours = alertHours();
  return {
    available: true,
    production: true,
    blocked: !!found.block,
    blocked_at: found.block ? found.block.at / 1000 : null,
    blocked_by: found.block?.by ?? null,
    reason: found.block?.reason ?? null,
    alert: !!found.block && hours > 0 && now - found.block.at >= hours * HOUR,
    readable: true,
    active_servers: [...found.servers.values()].filter(Boolean).length,
    waiting: found.waiting.length,
    failed_24h: found.failed,
    oldest_waiting: oldest === null ? null : (now - oldest * HOUR) / 1000,
    stale_waiting: found.waiting.filter((age) => age > staleHours()).length,
    stale_hours: staleHours(),
    alert_hours: hours,
    cron_off: cronOff(instance),
    can_change: canChange,
    failed_path: "/odoo/action-mail.action_view_mail_mail",
  };
}

/** The checks every press shares: the switch is offered, production, the typed name and a reason. */
export function checkPress(instance: Instance, body: Record<string, unknown>) {
  if (setting("production_mail_switch") === false)
    throw new Problem(404, "The production outgoing mail switch is not shown on this panel (PRODUCTION_MAIL_SWITCH).");
  if (instance.stage !== "production") throw new Problem(409, "The outgoing mail switch is for production instances.");
  if (String(body.confirm_name ?? "").trim() !== instance.name)
    throw new Problem(400, `Type the instance's name, "${instance.name}", to confirm.`);
  if (!String(body.reason ?? "").trim()) throw new Problem(400, "Say why (the reason is kept in the activity log).");
}

export function block(instance: Instance, by: string, reason: string): ProductionMailResult {
  const found = box(instance.name);
  if (found.block) throw new Problem(409, "Outgoing mail is blocked already.");
  const active = [...found.servers].filter(([, on]) => on).map(([id]) => id);
  if (!active.length)
    throw new Problem(409, "The instance has no active outgoing mail server: there is nothing to block.");
  for (const id of active) found.servers.set(id, false);
  found.block = { at: Date.now(), by, reason, servers: active };
  return { switched_off: { [instance.name.replace(/-/g, "_")]: active } };
}

export function allow(instance: Instance, discard: boolean): ProductionMailResult {
  const found = box(instance.name);
  if (!found.block) throw new Problem(409, "Outgoing mail is not blocked.");
  let discarded = 0;
  if (discard) {
    const before = found.waiting.length;
    found.waiting = found.waiting.filter((age) => age <= staleHours());
    discarded = before - found.waiting.length;
  }
  const on = found.block.servers.filter((id) => found.servers.get(id) === false);
  for (const id of on) found.servers.set(id, true);
  found.block = null;
  return { switched_on: { [instance.name.replace(/-/g, "_")]: on }, mismatches: [], discarded };
}

export function sendQueue(instance: Instance): ProductionMailResult {
  const found = box(instance.name);
  if (found.block) throw new Problem(409, "Outgoing mail is blocked: allow it before sending the queue.");
  if (cronOff(instance))
    throw new Problem(409, "Scheduled actions are off for this instance (no cron workers): the queue cannot run.");
  found.waiting = [];
  return { databases: [instance.name.replace(/-/g, "_")] };
}
