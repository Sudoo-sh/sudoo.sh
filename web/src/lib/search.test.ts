import { describe, expect, it } from "vitest";
import { fold, matches, matchRanges } from "./search";

describe("fold", () => {
  it("ignores case, accents, width, Arabic diacritics and the tatweel, and folds the swapped Arabic letters", () => {
    expect(fold("Café ÉLAN")).toBe("cafe elan");
    expect(fold("Ｄａｅｔ")).toBe("daet");
    expect(fold("مُحَمَّد")).toBe("محمد");
    expect(fold("مـــشروع")).toBe("مشروع");
    expect(fold("أحمد إسلام آمال")).toBe("احمد اسلام امال");
    expect(fold("مستشفى الزهراء")).toBe(fold("مستشفي الزهراء"));
    expect(fold("عيادة")).toBe(fold("عياده"));
  });
});

describe("matches", () => {
  const fields = ["Daet Kall", "acme/daet-kall", "feature/invoices", "daet-kall.example.com", "18.0"];

  it("finds partial words, in any case, every word somewhere", () => {
    expect(matches("daet", fields)).toBe(true);
    expect(matches("KAL", fields)).toBe(true);
    expect(matches("dae inv", fields)).toBe(true);
    expect(matches("dae nothing", fields)).toBe(false);
    expect(matches("", fields)).toBe(true);
    expect(matches("   ", fields)).toBe(true);
  });

  it("finds a branch, an address and an Odoo version", () => {
    expect(matches("invoices", fields)).toBe(true);
    expect(matches("example.com", fields)).toBe(true);
    expect(matches("18.0", fields)).toBe(true);
    expect(matches("17.0", fields)).toBe(false);
  });

  it("finds Arabic names whatever the diacritics, tatweel and letter forms typed", () => {
    const arabic = ["عيادة الزّهراء", "acme/zahra"];
    expect(matches("عياده", arabic)).toBe(true);
    expect(matches("الزهراء", arabic)).toBe(true);
    expect(matches("زهـــراء", arabic)).toBe(true);
    expect(matches("مستشفى", arabic)).toBe(false);
  });
});

describe("matchRanges", () => {
  it("marks the matched parts of the text itself, merged and in order", () => {
    expect(matchRanges("Daet Kall", "kal")).toEqual([[5, 8]]);
    expect(matchRanges("Daet Kall", "da ka")).toEqual([
      [0, 2],
      [5, 7],
    ]);
    expect(matchRanges("Daet Kall", "")).toEqual([]);
    expect(matchRanges("Café", "cafe")).toEqual([[0, 4]]);
  });

  it("keeps an Arabic letter with its diacritic and skips the tatweel", () => {
    const text = "عيادة الزّهراء";
    const [[start, end]] = matchRanges(text, "الزهراء") as [[number, number]];
    expect(text.slice(start, end)).toBe("الزّهراء");
  });
});
