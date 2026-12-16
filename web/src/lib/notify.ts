// What a push or a build tells the person: a sound, a toast, a desktop notification. The choices live in the
// person's preferences ("notifications", My account > Notifications); this file holds the rules, free of React and
// of the browser, so they can be tested: which event a live notification is, what it should do now, quiet hours, and
// the gate that lets at most one sound out per second (the most serious one wins).

import type { Alert } from "@/api/types";

export const NOTIFY_KINDS = ["push_received", "build_started", "build_succeeded", "build_failed", "warning"] as const;
export type NotifyKind = (typeof NOTIFY_KINDS)[number];

export interface EventChoice {
  sound: boolean;
  toast: boolean;
  desktop: boolean;
}

export interface NotifySettings {
  events: Record<NotifyKind, EventChoice>;
  /** 0 to 100 */
  volume: number;
  /** "mine": the projects the person works in; "all": everything they can see */
  scope: "mine" | "all";
  quiet: { on: boolean; from: string; to: string };
  muted: boolean;
  /** desktop notifications switched on by the person (the browser's permission is asked then) */
  desktop: boolean;
  /** how long a toast that closes by itself stays (one with a button always stays until it is closed) */
  toastTime: ToastTime;
}

/** How long toasts stay: as they always have (4 seconds, 7 for an error), twice or three times as long, or until
 *  they are closed. */
export const TOAST_TIMES = ["standard", "longer", "longest", "until_closed"] as const;
export type ToastTime = (typeof TOAST_TIMES)[number];

/** How many milliseconds a toast stays before it closes by itself, or null when it stays until it is closed. */
export function toastShownFor(tone: "success" | "error" | "info" | "warning", time: ToastTime): number | null {
  if (time === "until_closed") return null;
  const base = tone === "error" ? 7000 : 4000;
  return base * { standard: 1, longer: 2, longest: 3 }[time];
}

export const DEFAULT_NOTIFY: NotifySettings = {
  events: {
    push_received: { sound: false, toast: true, desktop: false },
    build_started: { sound: false, toast: true, desktop: false },
    build_succeeded: { sound: true, toast: true, desktop: false },
    build_failed: { sound: true, toast: true, desktop: false },
    warning: { sound: true, toast: true, desktop: false },
  },
  volume: 70,
  scope: "all",
  quiet: { on: false, from: "22:00", to: "07:00" },
  muted: false,
  desktop: false,
  toastTime: "standard",
};

const TIME = /^([01]\d|2[0-3]):[0-5]\d$/;
const bool = (value: unknown, start: boolean) => (typeof value === "boolean" ? value : start);
const record = (value: unknown): Record<string, unknown> =>
  value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};

/** The saved choices over the defaults: whatever is missing or of the wrong kind takes the default. */
export function notifySettings(raw: unknown): NotifySettings {
  const given = record(raw);
  const events = record(given.events);
  const quiet = record(given.quiet);
  const volume = given.volume;
  return {
    events: Object.fromEntries(
      NOTIFY_KINDS.map((kind) => {
        const choice = record(events[kind]);
        const start = DEFAULT_NOTIFY.events[kind];
        return [
          kind,
          {
            sound: bool(choice.sound, start.sound),
            toast: bool(choice.toast, start.toast),
            desktop: bool(choice.desktop, start.desktop),
          },
        ];
      }),
    ) as Record<NotifyKind, EventChoice>,
    volume:
      typeof volume === "number" && Number.isInteger(volume) && volume >= 0 && volume <= 100
        ? volume
        : DEFAULT_NOTIFY.volume,
    scope: given.scope === "mine" ? "mine" : "all",
    quiet: {
      on: bool(quiet.on, DEFAULT_NOTIFY.quiet.on),
      from: typeof quiet.from === "string" && TIME.test(quiet.from) ? quiet.from : DEFAULT_NOTIFY.quiet.from,
      to: typeof quiet.to === "string" && TIME.test(quiet.to) ? quiet.to : DEFAULT_NOTIFY.quiet.to,
    },
    muted: bool(given.muted, DEFAULT_NOTIFY.muted),
    desktop: bool(given.desktop, DEFAULT_NOTIFY.desktop),
    toastTime: TOAST_TIMES.includes(given.toastTime as ToastTime)
      ? (given.toastTime as ToastTime)
      : DEFAULT_NOTIFY.toastTime,
  };
}

/** How serious each event is: the sound of the most serious plays when several come at once. */
export const SEVERITY: Record<NotifyKind, number> = {
  push_received: 1,
  build_started: 2,
  build_succeeded: 3,
  warning: 4,
  build_failed: 5,
};

/** A notification of the bell (GET /api/v1/notifications, the live event "inbox"). */
export interface CentreItem {
  id: string;
  source: "alert" | "activity";
  kind:
    | "alert"
    | "push_received"
    | "build_started"
    | "build_succeeded"
    | "build_failed"
    | "build_warning"
    | "deploy_waiting"
    | "deploy_forced"
    | "deploy_succeeded"
    | "deploy_failed";
  type: string;
  severity: "problem" | "warning" | "success" | "info" | "recovered";
  title: string;
  text: string;
  project: string | null;
  project_name: string | null;
  branch: string | null;
  instance: string | null;
  commit: { sha: string; subject: string } | null;
  by: string | null;
  build: string | null;
  link: string | null;
  at: number;
  last_at: number;
  count: number;
  resolved_at: number | null;
  standing: boolean;
  seen?: boolean;
}

export interface NotifyEvent {
  kind: NotifyKind;
  id: string;
  project: string | null;
  projectName: string | null;
  branch: string | null;
  instance: string | null;
  commit: { sha: string; subject: string } | null;
  /** the result in the server's words (a build's result, an alert's title) */
  text: string;
  link: string | null;
  by: string | null;
}

const KIND_OF: Partial<Record<CentreItem["kind"], NotifyKind>> = {
  push_received: "push_received",
  build_started: "build_started",
  build_succeeded: "build_succeeded",
  build_failed: "build_failed",
  build_warning: "warning",
};

/** The event a new notification of the bell is (an activity notification; alerts come with their own event). */
export function eventFromItem(item: Partial<CentreItem> & { removed?: boolean }): NotifyEvent | null {
  if (item.removed || !item.id || !item.kind) return null;
  const kind = KIND_OF[item.kind];
  if (!kind) return null;
  return {
    kind,
    id: item.id,
    project: item.project ?? null,
    projectName: item.project_name ?? null,
    branch: item.branch ?? null,
    instance: item.instance ?? null,
    commit: item.commit ?? null,
    text: item.text ?? "",
    link: item.link ?? null,
    by: item.by ?? null,
  };
}

/** A new alert about a problem (its first time, not over) is a warning: something needs attention. */
export function eventFromAlert(alert: Alert): NotifyEvent | null {
  if (alert.severity !== "problem" || alert.resolved_at || alert.count !== 1) return null;
  if (alert.type === "default_admin_password" || alert.type === "country_database") return null;
  return {
    kind: "warning",
    id: `alert:${alert.id}`,
    project: null,
    projectName: null,
    branch: null,
    instance: alert.instance,
    commit: null,
    text: alert.title,
    link: alert.link,
    by: null,
  };
}

const minutes = (time: string) => {
  const [h, m] = time.split(":").map(Number);
  return (h ?? 0) * 60 + (m ?? 0);
};

/** Whether `now` (local time) is inside the quiet hours from `from` to `to` (HH:MM; over midnight when `to` is
 *  earlier). The same time twice means no quiet hours. */
export function inQuietHours(now: Date, from: string, to: string): boolean {
  if (!TIME.test(from) || !TIME.test(to)) return false;
  const start = minutes(from);
  const end = minutes(to);
  const at = now.getHours() * 60 + now.getMinutes();
  if (start === end) return false;
  return start < end ? at >= start && at < end : at >= start || at < end;
}

export interface Context {
  /** the panel's tab is in the background */
  hidden: boolean;
  now: Date;
  /** the projects the person works in */
  mine: readonly string[];
  /** the browser's permission for desktop notifications */
  permission: NotificationPermission | "unsupported";
}

export interface Decision {
  sound: boolean;
  toast: boolean;
  desktop: boolean;
}

const NOTHING: Decision = { sound: false, toast: false, desktop: false };

/** What `event` should do now. A desktop notification replaces the sound; quiet hours and mute silence sounds only. */
export function decide(event: NotifyEvent, settings: NotifySettings, context: Context): Decision {
  if (settings.scope === "mine" && event.project && !context.mine.includes(event.project)) return NOTHING;
  const choice = settings.events[event.kind];
  const desktop = settings.desktop && choice.desktop && context.hidden && context.permission === "granted";
  const quiet = settings.quiet.on && inQuietHours(context.now, settings.quiet.from, settings.quiet.to);
  const sound = choice.sound && !settings.muted && settings.volume > 0 && !quiet && !desktop;
  return { sound, toast: choice.toast, desktop };
}

/** Lets at most one sound out per `gapMs`: events that come together (or while a sound has just played) wait, and
 *  only the most serious of them plays. A first event waits `gatherMs`, so a push and its build starting together
 *  play once. */
export class SoundGate {
  private pending: NotifyKind | null = null;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private last = -Infinity;

  constructor(
    private readonly play: (kind: NotifyKind) => void,
    private readonly gapMs = 1000,
    private readonly gatherMs = 120,
    private readonly now: () => number = () => Date.now(),
  ) {}

  offer(kind: NotifyKind) {
    if (this.pending === null || SEVERITY[kind] > SEVERITY[this.pending]) this.pending = kind;
    if (this.timer !== null) return;
    const wait = Math.max(this.gatherMs, this.last + this.gapMs - this.now());
    this.timer = setTimeout(() => this.release(), wait);
  }

  private release() {
    this.timer = null;
    const kind = this.pending;
    this.pending = null;
    if (kind === null) return;
    this.last = this.now();
    this.play(kind);
  }

  dispose() {
    if (this.timer !== null) clearTimeout(this.timer);
    this.timer = null;
    this.pending = null;
  }
}
