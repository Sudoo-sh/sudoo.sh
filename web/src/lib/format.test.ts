import { afterEach, beforeAll, describe, expect, it } from "vitest";

let setLocale: typeof import("@/i18n").setLocale;
let bytes: typeof import("./format").bytes;
let percent: typeof import("./format").percent;

beforeAll(async () => {
  // the words read the language from a cookie: a stand-in document, as the demo's tests do
  (globalThis as { document?: unknown }).document ??= { cookie: "", documentElement: { lang: "", dir: "" } };
  ({ setLocale } = await import("@/i18n"));
  ({ bytes, percent } = await import("./format"));
});

afterEach(() => setLocale("en", false));

describe("a number with its unit inside a sentence", () => {
  it("stays as it is in English", () => {
    expect(bytes(1.8 * 1024 ** 3)).toBe("1.8 GB");
    expect(percent(42)).toBe("42%");
  });

  it("is kept in one left-to-right piece in Arabic, so the unit stays beside its number", () => {
    setLocale("ar", false);
    expect(bytes(1.8 * 1024 ** 3)).toBe("⁦1.8 GB⁩");
    expect(percent(42)).toBe("⁦42%⁩");
    expect(bytes(null)).toBe("—");
  });
});

it("names months and days in Arabic as the server's e-mails do (src/sudoo/mail/dates.py)", async () => {
  const { readFileSync } = await import("node:fs");
  const server = readFileSync("../src/sudoo/mail/dates.py", "utf8");
  const named = (list: string) =>
    [...server.match(new RegExp(`^${list} = \\(([^)]*)\\)`, "m"))![1]!.matchAll(/"([^"]+)"/g)].map((m) => m[1]);
  const shown = (count: number, part: Intl.DateTimeFormatOptions, date: (i: number) => number) =>
    Array.from({ length: count }, (_, i) =>
      new Date(date(i)).toLocaleDateString("ar-u-nu-latn", { ...part, timeZone: "UTC" }),
    );
  expect(named("MONTHS_AR")).toEqual(shown(12, { month: "long" }, (i) => Date.UTC(2026, i, 5)));
  expect(named("DAYS_AR")).toEqual(shown(7, { weekday: "long" }, (i) => Date.UTC(2024, 0, 1 + i)));
});
