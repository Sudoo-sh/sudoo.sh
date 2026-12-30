// The demo's notification centre and personal preferences (src/sudoo/notifications/centre.py, src/sudoo/preferences.py),
// kept in memory for the visitor: the bell lists the alerts (for who may read the audit log) and the pushes and builds
// of the demo's projects; a build that a job starts or ends in the demo arrives as the live event "inbox", as on a real
// panel, so its toast and its sound can be tried here.

import type { Alert, Build } from "@/api/types";
import type { CentreItem } from "@/lib/notify";
import { publish, subscribe } from "./bus";
import { pins, projects } from "./projects";
import { ME } from "./state";
import { Problem } from "./util";

// ---------------------------------------------------------------- preferences

const KEYS = new Set([
  "projects.view",
  "projects.sort",
  "projects.filters",
  "overview.charts",
  "audit.sort",
  "audit.size",
  "project.tab",
  "instance.chart",
  "instance.range",
  "sidebar.folded",
  "sidebar.favourites",
  "columns",
  "notifications",
  "search_history",
  "visual_effects",
  "visual_effects_play",
  "colours",
]);
const MAX_BYTES = 16 * 1024;
let saved: Record<string, unknown> = {};

export const preferences = () => ({ ...saved });

export function changePreferences(body: Record<string, unknown>): Record<string, unknown> {
  const unknown = Object.keys(body).filter((key) => !KEYS.has(key));
  if (!Object.keys(body).length) throw new Problem(400, "Send an object with the preferences to change.");
  if (unknown.length) throw new Problem(400, `Unknown preferences: ${unknown.join(", ")}.`);
  const next = { ...saved };
  for (const [key, value] of Object.entries(body)) {
    if (value === null) delete next[key];
    else next[key] = value;
  }
  if (JSON.stringify(next).length > MAX_BYTES) throw new Problem(413, "Preferences may take at most 16 KB.");
  saved = next;
  return { ...saved };
}

export function resetPreferences() {
  saved = {};
}

// ---------------------------------------------------------------- the feed

const feed: CentreItem[] = [];
const state = { seenBefore: 0, seen: new Map<string, number>(), unseen: new Set<string>(), deleted: new Set<string>() };
const SEVERITY: Record<string, CentreItem["severity"]> = {
  push_received: "info",
  build_started: "info",
  build_succeeded: "success",
  build_failed: "problem",
  build_warning: "warning",
};
const TITLES: Record<string, (branch: string) => string> = {
  push_received: (b) => `Push received on ${b}`,
  build_started: (b) => `Build of ${b} started`,
  build_succeeded: (b) => `Build of ${b} succeeded`,
  build_failed: (b) => `Build of ${b} failed`,
  build_warning: (b) => `Build of ${b} has warnings`,
};

function item(
  id: string,
  kind: CentreItem["kind"],
  projectId: string,
  branch: string,
  at: number,
  more: Partial<CentreItem> = {},
): CentreItem {
  const project = projects.get(projectId);
  return {
    id,
    source: "activity",
    kind,
    type: kind,
    severity: SEVERITY[kind] ?? "info",
    title: TITLES[kind]?.(branch) ?? kind,
    text: "",
    project: projectId,
    project_name: project?.name ?? projectId,
    branch,
    instance: null,
    commit: null,
    by: null,
    build: null,
    link: `/projects/${projectId}/builds`,
    at,
    last_at: at,
    count: 1,
    resolved_at: null,
    standing: false,
    ...more,
  };
}

function add(entry: CentreItem, live = true) {
  if (feed.some((i) => i.id === entry.id)) return;
  feed.unshift(entry);
  feed.splice(500);
  if (live) publish("inbox", entry.id, entry);
}

let seeded = false;
/** A few earlier pushes and builds, so the bell has something to show on a first visit. */
export function seedNotifications() {
  if (seeded) return;
  seeded = true;
  const now = Date.now() / 1000;
  const [first, second] = [...projects.values()];
  if (!first) return;
  const main = Object.keys(first.stages)[0] ?? "main";
  add(item("seed-push", "push_received", first.id, main, now - 3 * 3600, { by: "Lina Haddad" }), false);
  add(
    item("seed-ok", "build_succeeded", first.id, main, now - 3 * 3600 + 240, {
      commit: { sha: "4f2a9c1", subject: "Invoice layout: show the bank account" },
      text: "Built from the pushed commit",
    }),
    false,
  );
  if (second) {
    const branch = Object.keys(second.stages).find((b) => second.stages[b] === "development") ?? "main";
    add(
      item("seed-failed", "build_failed", second.id, branch, now - 26 * 3600, {
        commit: { sha: "9b03e7d", subject: "Stock: new picking rule" },
        text: "A module failed to install: stock_rules (a field is missing).",
      }),
      false,
    );
    state.seen.set("seed-failed", now);
  }
}

// a build that a job starts or ends in the demo: its notification, as the real panel's centre records it
subscribe((topic, key, data) => {
  if (topic !== "build" || !data || typeof data !== "object") return;
  const build = data as Build;
  if (build.type !== "build") return;
  const kind = (
    { building: "build_started", success: "build_succeeded", warning: "build_warning", failed: "build_failed" } as const
  )[build.status as "building" | "success" | "warning" | "failed"];
  if (!kind) return;
  const now = Date.now() / 1000;
  const commit = build.commit ? { sha: build.commit.sha, subject: build.commit.subject } : null;
  const link = build.job ? `/i/${build.instance}/activity?job=${build.job}` : `/projects/${build.project}/builds`;
  if (kind === "build_started" && build.trigger === "push")
    add(item(`${key}-push_received`, "push_received", build.project, build.branch, now, { instance: build.instance }));
  add(
    item(`${key}-${kind}`, kind, build.project, build.branch, now, {
      instance: build.instance,
      commit,
      text: build.result,
      link,
      build: build.id,
      by: build.by,
    }),
  );
});

// ---------------------------------------------------------------- one person's view

function alertItem(alert: Alert): CentreItem {
  return {
    ...(alert as unknown as CentreItem),
    source: "alert",
    kind: "alert",
    type: alert.type,
    project: null,
    project_name: null,
    branch: null,
    commit: null,
    by: null,
    build: null,
    standing: alert.type === "default_admin_password" || alert.type === "country_database",
  };
}

const isSeen = (entry: CentreItem) =>
  entry.standing ||
  (!state.unseen.has(entry.id) &&
    ((state.seen.get(entry.id) ?? 0) >= entry.last_at || entry.last_at <= state.seenBefore));
const counts = (entry: CentreItem) => !entry.standing && !(entry.source === "alert" && entry.severity === "info");

export function everything(alerts: Alert[]): CentreItem[] {
  seedNotifications();
  return [...alerts.map(alertItem), ...feed]
    .filter((entry) => !state.deleted.has(entry.id))
    .map((entry) => ({ ...entry, seen: isSeen(entry) }))
    .sort((a, b) => Number(b.standing) - Number(a.standing) || b.last_at - a.last_at);
}

const when = (value: string | null) => {
  if (!value) return null;
  const parsed = /^\d+(\.\d+)?$/.test(value) ? Number(value) : Date.parse(value) / 1000;
  if (Number.isNaN(parsed))
    throw new Problem(400, "since and until must be a date and time (ISO 8601) or a Unix time.");
  return parsed;
};

export function listNotifications(alerts: Alert[], query: URLSearchParams) {
  const all = everything(alerts);
  const words = (query.get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const kinds = (query.get("kind") ?? "").split(",").filter(Boolean);
  const project = query.get("project") ?? "";
  const since = when(query.get("since"));
  const until = when(query.get("until"));
  const seen = query.get("seen");
  const limit = Math.min(200, Math.max(1, Number(query.get("limit") ?? 50) || 50));
  const offset = Math.max(0, Number(query.get("offset") ?? 0) || 0);
  const chosen = all.filter((entry) => {
    const text = [
      entry.title,
      entry.text,
      entry.branch,
      entry.instance,
      entry.project_name,
      entry.commit?.sha,
      entry.commit?.subject,
    ]
      .join(" ")
      .toLowerCase();
    return (
      words.every((word) => text.includes(word)) &&
      (!kinds.length || kinds.includes(entry.kind)) &&
      (!project || entry.project === project) &&
      (since === null || entry.last_at >= since) &&
      (until === null || entry.last_at < until) &&
      (!seen || entry.seen === (seen === "true"))
    );
  });
  return {
    data: chosen.slice(offset, offset + limit),
    meta: {
      total: chosen.length,
      count: Math.min(limit, Math.max(0, chosen.length - offset)),
      limit,
      offset,
      unseen: all.filter((entry) => !entry.seen && counts(entry)).length,
      kinds: ["alert", "push_received", "build_started", "build_succeeded", "build_failed", "build_warning"],
      my_projects: [...projects.values()].filter((p) => pins.has(p.id) || p.created_by === ME).map((p) => p.id),
    },
  };
}

function find(alerts: Alert[], id: string): CentreItem {
  const found = everything(alerts).find((entry) => entry.id === id);
  if (!found) throw new Problem(404, "This notification does not exist.");
  return found;
}

const changed = () => publish("inbox.state", ME, { changed: true });

export function markSeen(alerts: Alert[], id: string) {
  const found = find(alerts, id);
  state.seen.set(id, Math.max(Date.now() / 1000, found.last_at));
  state.unseen.delete(id);
  changed();
}

export function markUnseen(alerts: Alert[], id: string) {
  if (find(alerts, id).standing) throw new Problem(409, "This notice stays until its cause is fixed.");
  state.seen.delete(id);
  state.unseen.add(id);
  changed();
}

export function markAllSeen(alerts: Alert[], before?: number) {
  state.seenBefore = Math.max(state.seenBefore, before ?? Date.now() / 1000);
  if (before === undefined) {
    state.seen.clear();
    state.unseen.clear();
  }
  changed();
  return { unseen: everything(alerts).filter((entry) => !entry.seen && counts(entry)).length };
}

export function removeOne(alerts: Alert[], id: string) {
  if (find(alerts, id).standing) throw new Problem(409, "This notice stays until its cause is fixed.");
  state.deleted.add(id);
  changed();
}

export function removeSeen(alerts: Alert[]) {
  const gone = everything(alerts).filter((entry) => entry.seen && !entry.standing);
  for (const entry of gone) state.deleted.add(entry.id);
  changed();
  return { deleted: gone.length };
}
