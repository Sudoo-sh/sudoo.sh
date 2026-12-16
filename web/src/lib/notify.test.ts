import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Alert } from "@/api/types";
import {
  decide,
  DEFAULT_NOTIFY,
  eventFromAlert,
  eventFromItem,
  inQuietHours,
  notifySettings,
  SoundGate,
  toastShownFor,
  type CentreItem,
  type Context,
  type NotifyEvent,
  type NotifyKind,
} from "./notify";

const at = (time: string) => new Date(`2026-12-11T${time}:00`);

describe("the saved choices", () => {
  it("start from the defaults: sounds for success, failure and warning only, toasts on, desktop off", () => {
    const settings = notifySettings(undefined);
    expect(settings).toEqual(DEFAULT_NOTIFY);
    expect(settings.events.push_received.sound).toBe(false);
    expect(settings.events.build_started.sound).toBe(false);
    expect(settings.events.build_succeeded.sound).toBe(true);
    expect(settings.events.build_failed.sound).toBe(true);
    expect(settings.events.warning.sound).toBe(true);
    expect(Object.values(settings.events).every((e) => e.toast && !e.desktop)).toBe(true);
  });

  it("take what was saved and the default for anything missing or wrong", () => {
    const settings = notifySettings({
      events: { push_received: { sound: true }, build_failed: { toast: "no" } },
      volume: 140,
      scope: "mine",
      quiet: { on: true, from: "23:00", to: "25:00" },
      muted: true,
    });
    expect(settings.events.push_received).toEqual({ sound: true, toast: true, desktop: false });
    expect(settings.events.build_failed.toast).toBe(true);
    expect(settings.volume).toBe(70);
    expect(settings.scope).toBe("mine");
    expect(settings.quiet).toEqual({ on: true, from: "23:00", to: "07:00" });
    expect(settings.muted).toBe(true);
  });
});

describe("event mapping", () => {
  const item = (kind: CentreItem["kind"], more: Partial<CentreItem> = {}) =>
    ({ id: `x-${kind}`, kind, project: "p1", branch: "main", link: "/x", ...more }) as Partial<CentreItem>;

  it("maps the bell's notifications to the five events", () => {
    expect(eventFromItem(item("push_received"))?.kind).toBe("push_received");
    expect(eventFromItem(item("build_started"))?.kind).toBe("build_started");
    expect(eventFromItem(item("build_succeeded"))?.kind).toBe("build_succeeded");
    expect(eventFromItem(item("build_failed"))?.kind).toBe("build_failed");
    expect(eventFromItem(item("build_warning"))?.kind).toBe("warning");
    expect(eventFromItem(item("alert"))).toBeNull();
    expect(eventFromItem({ ...item("build_failed"), removed: true })).toBeNull();
  });

  it("keeps the branch, the commit and the link", () => {
    const event = eventFromItem(item("build_failed", { commit: { sha: "abc1234", subject: "Fix" }, text: "Failed" }));
    expect(event).toMatchObject({ branch: "main", project: "p1", link: "/x", text: "Failed" });
    expect(event?.commit?.sha).toBe("abc1234");
  });

  it("a first alert about a problem is a warning; repeats, recoveries and standing notices are not", () => {
    const alert = { id: "a", type: "instance_down", severity: "problem", count: 1, resolved_at: null, title: "Down" };
    expect(eventFromAlert(alert as Alert)?.kind).toBe("warning");
    expect(eventFromAlert({ ...alert, count: 2 } as Alert)).toBeNull();
    expect(eventFromAlert({ ...alert, severity: "recovered" } as Alert)).toBeNull();
    expect(eventFromAlert({ ...alert, resolved_at: 5 } as unknown as Alert)).toBeNull();
    expect(eventFromAlert({ ...alert, type: "default_admin_password" } as Alert)).toBeNull();
  });
});

describe("quiet hours", () => {
  it("within a day", () => {
    expect(inQuietHours(at("12:30"), "12:00", "13:00")).toBe(true);
    expect(inQuietHours(at("13:00"), "12:00", "13:00")).toBe(false);
    expect(inQuietHours(at("11:59"), "12:00", "13:00")).toBe(false);
  });
  it("over midnight", () => {
    expect(inQuietHours(at("23:30"), "22:00", "07:00")).toBe(true);
    expect(inQuietHours(at("03:00"), "22:00", "07:00")).toBe(true);
    expect(inQuietHours(at("07:00"), "22:00", "07:00")).toBe(false);
    expect(inQuietHours(at("12:00"), "22:00", "07:00")).toBe(false);
  });
  it("the same time twice, or a wrong time, is no quiet hours", () => {
    expect(inQuietHours(at("08:00"), "08:00", "08:00")).toBe(false);
    expect(inQuietHours(at("08:00"), "8:00", "09:00")).toBe(false);
  });
});

describe("what an event does", () => {
  const event = (kind: NotifyKind, project: string | null = "p1"): NotifyEvent => ({
    kind,
    id: kind,
    project,
    projectName: null,
    branch: "main",
    instance: null,
    commit: null,
    text: "",
    link: null,
    by: null,
  });
  const context = (more: Partial<Context> = {}): Context => ({
    hidden: false,
    now: at("12:00"),
    mine: ["p1"],
    permission: "default",
    ...more,
  });

  it("follows the defaults", () => {
    expect(decide(event("build_failed"), DEFAULT_NOTIFY, context())).toEqual({
      sound: true,
      toast: true,
      desktop: false,
    });
    expect(decide(event("push_received"), DEFAULT_NOTIFY, context())).toEqual({
      sound: false,
      toast: true,
      desktop: false,
    });
  });

  it("is silent while muted, during quiet hours or at volume 0; the toast stays", () => {
    const muted = { ...DEFAULT_NOTIFY, muted: true };
    expect(decide(event("build_failed"), muted, context())).toMatchObject({ sound: false, toast: true });
    const quiet = { ...DEFAULT_NOTIFY, quiet: { on: true, from: "11:00", to: "13:00" } };
    expect(decide(event("build_failed"), quiet, context()).sound).toBe(false);
    expect(decide(event("build_failed"), quiet, context({ now: at("14:00") })).sound).toBe(true);
    expect(decide(event("build_failed"), { ...DEFAULT_NOTIFY, volume: 0 }, context()).sound).toBe(false);
  });

  it("shows a desktop notification only when enabled, chosen, allowed and the tab is hidden; then no sound", () => {
    const desktop = {
      ...DEFAULT_NOTIFY,
      desktop: true,
      events: { ...DEFAULT_NOTIFY.events, build_failed: { sound: true, toast: true, desktop: true } },
    };
    expect(decide(event("build_failed"), desktop, context({ hidden: true, permission: "granted" }))).toEqual({
      sound: false,
      toast: true,
      desktop: true,
    });
    expect(decide(event("build_failed"), desktop, context({ hidden: false, permission: "granted" })).desktop).toBe(
      false,
    );
    expect(decide(event("build_failed"), desktop, context({ hidden: true, permission: "denied" }))).toMatchObject({
      sound: true,
      desktop: false,
    });
    expect(
      decide(event("build_failed"), { ...desktop, desktop: false }, context({ hidden: true, permission: "granted" }))
        .desktop,
    ).toBe(false);
  });

  it("with 'projects I work in', other projects stay silent; alerts without a project still count", () => {
    const mine = { ...DEFAULT_NOTIFY, scope: "mine" as const };
    expect(decide(event("build_failed", "p2"), mine, context())).toEqual({
      sound: false,
      toast: false,
      desktop: false,
    });
    expect(decide(event("build_failed", "p1"), mine, context()).sound).toBe(true);
    expect(decide(event("warning", null), mine, context()).sound).toBe(true);
  });
});

describe("the sound gate", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("plays one sound for events that come together, the most serious", () => {
    const played: NotifyKind[] = [];
    const gate = new SoundGate(
      (kind) => played.push(kind),
      1000,
      120,
      () => Date.now(),
    );
    gate.offer("push_received");
    gate.offer("build_failed");
    gate.offer("build_started");
    vi.advanceTimersByTime(200);
    expect(played).toEqual(["build_failed"]);
  });

  it("lets at most one sound out per second", () => {
    const played: NotifyKind[] = [];
    const gate = new SoundGate(
      (kind) => played.push(kind),
      1000,
      120,
      () => Date.now(),
    );
    gate.offer("build_started");
    vi.advanceTimersByTime(150);
    expect(played).toEqual(["build_started"]);
    gate.offer("build_succeeded");
    vi.advanceTimersByTime(300);
    expect(played).toHaveLength(1); // still within the second
    gate.offer("warning");
    vi.advanceTimersByTime(700);
    expect(played).toEqual(["build_started", "warning"]);
    vi.advanceTimersByTime(5000);
    expect(played).toHaveLength(2);
  });

  it("forgets what waits when disposed", () => {
    const played: NotifyKind[] = [];
    const gate = new SoundGate((kind) => played.push(kind));
    gate.offer("build_failed");
    gate.dispose();
    vi.advanceTimersByTime(2000);
    expect(played).toEqual([]);
  });
});

describe("how long toasts stay", () => {
  it("keeps today's times by default: 4 seconds, 7 for an error", () => {
    expect(DEFAULT_NOTIFY.toastTime).toBe("standard");
    expect(toastShownFor("success", "standard")).toBe(4000);
    expect(toastShownFor("error", "standard")).toBe(7000);
  });

  it("makes them longer or keeps them until closed when the person chose so", () => {
    expect(toastShownFor("info", "longer")).toBe(8000);
    expect(toastShownFor("error", "longest")).toBe(21000);
    expect(toastShownFor("warning", "until_closed")).toBeNull();
  });

  it("reads the saved choice, and the default for anything else", () => {
    expect(notifySettings({ toastTime: "longest" }).toastTime).toBe("longest");
    expect(notifySettings({ toastTime: "forever" }).toastTime).toBe("standard");
  });
});
