// Typing the name to confirm (lib/typed-confirm.ts), the live log view (lib/log-view.ts) and the keep policy in
// words (lib/keep-policy.ts, i18n/keep-policy.ts). Run with `npm test`.

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import keepWords from "@/i18n/keep-policy";
import { keptParts, sameForAll } from "./keep-policy";
import {
  intervalParts,
  levelsFor,
  levelViewOf,
  liveStatus,
  readRefresh,
  recent,
  REFRESH_KEY,
  REFRESH_SECONDS_DEFAULT,
  refreshChoices,
  saveRefresh,
  viewLines,
} from "./log-view";
import type { LogEntry } from "./logs";
import { deleteConfirmation, TYPED_ACTIONS, typedReady, typingFor } from "./typed-confirm";

describe("typing the name to confirm", () => {
  it("lets the button work only once the name, and production for production, is typed exactly", () => {
    expect(typedReady(true, "shop", false, { name: "", stage: "" })).toBe(false);
    expect(typedReady(true, "shop", false, { name: "shop ", stage: "" })).toBe(false);
    expect(typedReady(true, "shop", false, { name: "shop", stage: "" })).toBe(true);
    expect(typedReady(true, "shop", true, { name: "shop", stage: "" })).toBe(false);
    expect(typedReady(true, "shop", true, { name: "shop", stage: "production" })).toBe(true);
  });
  it("is a plain question when the setting is off", () => {
    expect(typedReady(false, "shop", true, { name: "", stage: "" })).toBe(true);
  });
  it("still sends an explicit confirmation to the server", () => {
    expect(deleteConfirmation(true, "shop", true)).toEqual({ confirm: "shop", confirm_stage: "production" });
    expect(deleteConfirmation(true, "shop", false)).toEqual({ confirm: "shop" });
    expect(deleteConfirmation(false, "shop", true)).toEqual({ confirm: true, confirm_production: true });
    expect(deleteConfirmation(false, "shop", false)).toEqual({ confirm: true });
  });
  it("asks only for the actions the panel names, all of them when an older panel names none", () => {
    expect(typingFor(undefined, undefined, "delete")).toBe(true);
    expect(typingFor(false, undefined, "delete")).toBe(false);
    expect(typingFor(true, ["restore"], "delete")).toBe(false);
    expect(typingFor(true, ["restore"], "restore")).toBe(true);
  });
  it("names the same actions as the server (config.CONFIRM_ACTIONS)", () => {
    const config = readFileSync(new URL("../../../src/sudoo/config.py", import.meta.url), "utf8");
    const found = /CONFIRM_ACTIONS = \(([^)]*)\)/.exec(config)![1]!;
    expect([...found.matchAll(/"([a-z]+)"/g)].map((m) => m[1])).toEqual([...TYPED_ACTIONS]);
  });
});

const entry = (id: string, more = 0): LogEntry =>
  ({ id, more: Array.from({ length: more }, () => "  more") }) as LogEntry;

describe("the live log view", () => {
  it("offers the panel's refresh intervals, or 5 s, 30 s and 1 min", () => {
    expect(refreshChoices(undefined)).toEqual(REFRESH_SECONDS_DEFAULT);
    expect(REFRESH_SECONDS_DEFAULT).toEqual([5, 30, 60]);
    expect(refreshChoices([10, 120])).toEqual([10, 120]);
    expect(refreshChoices(["x", 0, 4000])).toEqual(REFRESH_SECONDS_DEFAULT);
    expect(intervalParts(5)).toEqual({ unit: "s", n: 5 });
    expect(intervalParts(60)).toEqual({ unit: "min", n: 1 });
    expect(intervalParts(90)).toEqual({ unit: "s", n: 90 });
  });
  it("remembers the interval per browser, and survives a storage that refuses", () => {
    const kept = new Map<string, string>();
    const storage = {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
    };
    expect(readRefresh(storage, [5, 30, 60])).toBe(5);
    saveRefresh(storage, 30);
    expect(kept.get(REFRESH_KEY)).toBe("30");
    expect(readRefresh(storage, [5, 30, 60])).toBe(30);
    expect(readRefresh(storage, [10, 20])).toBe(10); // no longer offered: the first one
    const refusing = {
      getItem: () => {
        throw new Error("denied");
      },
      setItem: () => {
        throw new Error("denied");
      },
    };
    expect(readRefresh(refusing, [5, 30])).toBe(5);
    expect(() => saveRefresh(refusing, 30)).not.toThrow();
    expect(readRefresh(undefined, [30])).toBe(30);
  });
  it("keeps up to LOG_VIEW_LINES recent lines, within its bounds", () => {
    expect(viewLines(undefined)).toBe(500);
    expect(viewLines(1200)).toBe(1200);
    expect(viewLines(10)).toBe(100);
    expect(viewLines(99999)).toBe(5000);
    const entries = [entry("a"), entry("b", 2), entry("c"), entry("d")];
    expect(recent(entries, 10).map((e) => e.id)).toEqual(["a", "b", "c", "d"]);
    expect(recent(entries, 5).map((e) => e.id)).toEqual(["b", "c", "d"]); // b counts with its two lines
    expect(recent(entries, 2).map((e) => e.id)).toEqual(["c", "d"]);
    expect(recent([entry("long", 9)], 2).map((e) => e.id)).toEqual(["long"]); // the newest always stays
  });
  it("filters all lines, or errors and warnings only", () => {
    expect(levelsFor("all")).toEqual([]);
    expect(levelsFor("problems")).toEqual(["WARNING", "ERROR", "CRITICAL"]);
    expect(levelViewOf([], false)).toBe("all");
    expect(levelViewOf(["CRITICAL", "WARNING", "ERROR"], false)).toBe("problems");
    expect(levelViewOf(["ERROR"], false)).toBeNull();
    expect(levelViewOf([], true)).toBeNull();
    expect(liveStatus(true)).toBe("live");
    expect(liveStatus(false)).toBe("paused");
    expect(liveStatus(true, false)).toBe("stopped");
    expect(liveStatus(false, false)).toBe("stopped");
  });
});

describe("the keep policy in words", () => {
  const policy = {
    retention: true,
    production: { daily: 7, weekly: 4, monthly: 3 },
    other: { daily: 7, weekly: 4, monthly: 3 },
    manual_days: 30,
    safety_days: { production: 14, other: 7 },
  };
  it("says what is kept, leaving out a period set to 0", () => {
    expect(keepWords.en.kept(keptParts(policy.other))).toBe("Kept: 7 daily, 4 weekly, 3 monthly");
    expect(keepWords.ar.kept(keptParts(policy.other))).toBe("يُحتفظ بـ: 7 يومية، 4 أسبوعية، 3 شهرية");
    expect(keepWords.en.kept(keptParts({ daily: 5, weekly: 0, monthly: 2 }))).toBe("Kept: 5 daily, 2 monthly");
    expect(sameForAll(policy)).toBe(true);
    expect(sameForAll({ ...policy, production: { daily: 14, weekly: 4, monthly: 3 } })).toBe(false);
  });
  it("says that the other kinds follow their own rules", () => {
    const text = keepWords.en.rules(30, 14, 7);
    expect(text).toContain("Manual backups");
    expect(text).toContain("30 days");
    expect(text).toContain("14 days for production");
  });
});
