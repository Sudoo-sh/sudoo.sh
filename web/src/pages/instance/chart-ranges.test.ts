import { describe, expect, it } from "vitest";
import type { MetricRange } from "@/api/types";
import { RANGES, rangeChoices, shownRange } from "./chart-ranges";

const listed = (days: number): MetricRange[] =>
  (
    [
      ["1h", 3600],
      ["6h", 21600],
      ["24h", 86400],
      ["2d", 172800],
      ["7d", 604800],
      ["30d", 2592000],
    ] as const
  ).map(([range, seconds]) => ({
    range,
    seconds,
    available: seconds <= days * 86400,
    reason: seconds <= days * 86400 ? null : `kept ${days}`,
    kept_days: days,
  }));

const why = (days: number) => `only ${days} days`;

describe("the instance chart's ranges", () => {
  it("offers the live minutes and the longer ranges kept on disk", () => {
    expect(RANGES).toEqual([15, 30, 60, 360, 1440, 2880, 10080, 43200]);
    expect(rangeChoices(listed(7), why).map((c) => c.code)).toEqual([null, null, null, "6h", "24h", "2d", "7d", "30d"]);
  });

  it("greys out a range longer than the days kept, with the reason", () => {
    const choices = rangeChoices(listed(7), why);
    expect(choices.filter((c) => !c.available).map((c) => c.minutes)).toEqual([43200]);
    expect(choices.find((c) => c.minutes === 43200)!.reason).toBe("only 7 days");
    expect(choices.find((c) => c.minutes === 10080)!.reason).toBeNull();
    expect(
      rangeChoices(listed(1), why)
        .filter((c) => !c.available)
        .map((c) => c.minutes),
    ).toEqual([2880, 10080, 43200]);
  });

  it("keeps the live ranges whatever is kept on disk, and before the list arrives", () => {
    expect(rangeChoices(undefined, why).every((c) => c.available)).toBe(true);
    expect(
      rangeChoices(listed(1), why)
        .slice(0, 3)
        .every((c) => c.available),
    ).toBe(true);
  });

  it("shows the hour instead of a chosen range that is no longer kept", () => {
    expect(shownRange(43200, rangeChoices(listed(7), why))).toBe(60);
    expect(shownRange(10080, rangeChoices(listed(7), why))).toBe(10080);
    expect(shownRange(30, rangeChoices(listed(7), why))).toBe(30);
  });
});
