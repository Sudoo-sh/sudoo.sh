import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

let setLocale: typeof import("@/i18n").setLocale;
let calendarDay: typeof import("./zoned").calendarDay;
let todayIn: typeof import("./zoned").todayIn;
let zonedTime: typeof import("./zoned").zonedTime;
let uses24Hours: typeof import("./zoned").uses24Hours;
let toZonedInput: typeof import("./zoned").toZonedInput;
let fromZonedInput: typeof import("./zoned").fromZonedInput;

beforeAll(async () => {
  // the words read the language from a cookie: a stand-in document, as the demo's tests do
  (globalThis as { document?: unknown }).document ??= { cookie: "", documentElement: { lang: "", dir: "" } };
  ({ setLocale } = await import("@/i18n"));
  ({ calendarDay, todayIn, zonedTime, uses24Hours, toZonedInput, fromZonedInput } = await import("./zoned"));
});

/** Times of selling are read in the company's time zone, whatever the browser's is, with Western digits in Arabic. */

afterEach(() => {
  vi.useRealTimers();
  setLocale("en", false);
});

describe("zoned times", () => {
  it("names today in the company's zone, not the browser's", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-30T22:30:00Z")); // already 1 December in Gaza (UTC+2)
    expect(todayIn("Asia/Gaza")).toBe("2026-12-01");
    expect(todayIn("UTC")).toBe("2026-11-30");
    expect(todayIn("America/New_York")).toBe("2026-11-30");
    expect(todayIn("Asia/Gaza", 1)).toBe("2026-12-02");
  });

  it("shows a booked time as the company reads it", () => {
    expect(zonedTime("2026-12-03T07:00:00Z", "Asia/Gaza", true)).toBe("09:00");
    expect(zonedTime("2026-12-03T13:30:00Z", "UTC", true)).toBe("13:30");
    expect(zonedTime("2026-12-03T13:30:00Z", "UTC", false)).toMatch(/^01:30\s?PM$/);
  });

  it("follows the locale's own clock: 24 hours in en-GB and de, 12 in en-US", () => {
    expect(uses24Hours("en-GB")).toBe(true);
    expect(uses24Hours("de-DE")).toBe(true);
    expect(uses24Hours("en-US")).toBe(false);
  });

  it("reads and writes datetime fields in the company's zone, not the browser's", () => {
    expect(toZonedInput("2026-12-03T07:00:00Z", "Asia/Gaza")).toBe("2026-12-03T09:00");
    expect(fromZonedInput("2026-12-03T09:00", "Asia/Gaza")).toBe("2026-12-03T07:00:00Z");
    expect(fromZonedInput("2026-07-03T09:00", "Europe/Berlin")).toBe("2026-07-03T07:00:00Z"); // summer time
    expect(fromZonedInput("not a time", "UTC")).toBeNull();
  });

  it("keeps a calendar day the same day everywhere, with Western digits in Arabic", () => {
    expect(calendarDay("2026-11-30")).toContain("30");
    setLocale("ar", false);
    expect(calendarDay("2026-11-30")).toMatch(/30/);
    expect(calendarDay(null)).toBe("—");
  });
});
