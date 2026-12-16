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
