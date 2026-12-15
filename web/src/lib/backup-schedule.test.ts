import { describe, expect, it } from "vitest";
import type { BackupSchedule } from "@/api/types";
import { scheduleParts, schedulePermitted, SCHEDULES, storageProblem } from "./backup-schedule";

const base: BackupSchedule = {
  schedule: "daily",
  every_hours: null,
  daily_time: "00:00",
  timezone: "UTC",
  source: "server",
  automatic: true,
  production: false,
  keep_hourly: 24,
};

describe("backup schedule", () => {
  it("orders the schedules from the least to the most often", () => {
    expect(SCHEDULES).toEqual(["daily", "12h", "8h", "6h", "4h", "3h", "2h", "1h"]);
  });

  it("allows only the same or a more frequent schedule than the floor", () => {
    expect(schedulePermitted("4h", "6h")).toBe(true);
    expect(schedulePermitted("6h", "6h")).toBe(true);
    expect(schedulePermitted("8h", "6h")).toBe(false);
    expect(schedulePermitted("daily", "daily")).toBe(true);
    expect(schedulePermitted("1h", null)).toBe(true);
  });

  it("says a daily schedule, used or always", () => {
    expect(scheduleParts(base)).toEqual({ kind: "daily", time: "00:00", zone: "UTC", always: false, from: null });
    expect(scheduleParts({ ...base, production: true })).toMatchObject({ kind: "daily", always: true });
  });

  it("says every N hours with the daily backup and how many are kept", () => {
    const found = scheduleParts({ ...base, schedule: "4h", every_hours: 4, source: "project" });
    expect(found).toEqual({ kind: "hours", hours: 4, time: "00:00", zone: "UTC", keep: 24, from: "project" });
  });

  it("says when automatic backups are off", () => {
    expect(scheduleParts({ ...base, automatic: false })).toEqual({ kind: "off" });
  });

  it("tells why a destination failed", () => {
    expect(storageProblem({ ok: false, error: "x", reason: "full" })).toBe("full");
    expect(storageProblem({ ok: false, error: "x", reason: "unreachable" })).toBe("unreachable");
    expect(storageProblem({ ok: false, error: "x", reason: null })).toBe("error");
    expect(storageProblem({ ok: true, error: null, reason: null })).toBeNull();
    expect(storageProblem(null)).toBeNull();
  });
});
