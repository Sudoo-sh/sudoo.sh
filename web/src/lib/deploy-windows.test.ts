import { describe, expect, it } from "vitest";
import type { DeployPolicy } from "@/api/types";
import { localToIso, openingParts, policyProblem, windowCrossesMidnight, withDay } from "./deploy-windows";

const policy = (over: Partial<DeployPolicy> = {}): DeployPolicy => ({
  timezone: null,
  windows: [{ days: [0, 1, 2, 3, 4], start: "18:00", end: "24:00" }],
  freezes: [],
  ...over,
});

describe("checking a policy before it is saved", () => {
  it("accepts a valid policy and an empty one", () => {
    expect(policyProblem(policy())).toBeNull();
    expect(policyProblem(policy({ windows: [], freezes: [] }))).toBeNull();
    expect(
      policyProblem(policy({ freezes: [{ start: "2026-12-24", end: "2026-12-24", reason: "Holidays" }] })),
    ).toBeNull();
  });

  it("names the first problem", () => {
    expect(policyProblem(policy({ windows: [{ days: [], start: "18:00", end: "20:00" }] }))).toBe("noDays");
    expect(policyProblem(policy({ windows: [{ days: [1], start: "24:00", end: "20:00" }] }))).toBe("badTime");
    expect(policyProblem(policy({ windows: [{ days: [1], start: "9:00", end: "20:00" }] }))).toBe("badTime");
    expect(policyProblem(policy({ windows: [{ days: [1], start: "09:00", end: "24:01" }] }))).toBe("badTime");
    for (const [start, end] of [
      ["09:000", "10:00"],
      ["09:00", "10:000"],
      ["09:00", "1a:00"],
      ["09:00", "10:7x"],
      ["09:00", "10:6"],
      ["09:00", "x10:00"],
    ])
      expect(policyProblem(policy({ windows: [{ days: [1], start: start!, end: end! }] }))).toBe("badTime");
    expect(policyProblem(policy({ freezes: [{ start: "x2026-12-24", end: "2026-12-24", reason: "x" }] }))).toBe(
      "freezeDates",
    );
    expect(policyProblem(policy({ freezes: [{ start: "2026-12-26", end: "2026-12-24", reason: "x" }] }))).toBe(
      "freezeOrder",
    );
    expect(policyProblem(policy({ freezes: [{ start: "", end: "2026-12-24", reason: "x" }] }))).toBe("freezeDates");
    expect(policyProblem(policy({ freezes: [{ start: "2026-12-24", end: "2026-12-24", reason: " " }] }))).toBe(
      "freezeReason",
    );
  });
});

describe("windows", () => {
  it("knows a window that crosses midnight", () => {
    expect(windowCrossesMidnight({ days: [4], start: "22:00", end: "02:00" })).toBe(true);
    expect(windowCrossesMidnight({ days: [4], start: "00:00", end: "00:00" })).toBe(true);
    expect(windowCrossesMidnight({ days: [4], start: "18:00", end: "24:00" })).toBe(false);
    expect(windowCrossesMidnight({ days: [4], start: "18:00", end: "18:01" })).toBe(false);
  });

  it("adds and removes a day, kept in order", () => {
    expect(withDay([4, 0], 2)).toEqual([0, 2, 4]);
    expect(withDay([0, 2, 4], 2)).toEqual([0, 4]);
  });
});

describe("times", () => {
  it("shows the next opening in the policy's time zone", () => {
    expect(openingParts("2026-12-15T20:00:00Z", "Africa/Cairo")).toEqual({ day: "2026-12-15", time: "22:00" });
    expect(openingParts("2026-12-15T23:30:00Z", "Asia/Tokyo")).toEqual({ day: "2026-12-16", time: "08:30" });
  });

  it("turns the browser's local date and time into UTC", () => {
    const value = "2026-12-15T22:00";
    expect(localToIso(value)).toBe(new Date(2026, 11, 15, 22, 0).toISOString().replace(".000Z", "Z"));
    expect(localToIso("")).toBeNull();
    expect(localToIso("not a time")).toBeNull();
  });
});
