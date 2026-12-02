import { describe, expect, it } from "vitest";
import { artOf, hueOf, initialsOf } from "./project-art";

describe("a project's drawn icon and banner", () => {
  it("takes the first letters of the first two words, in English and Arabic", () => {
    expect(initialsOf("Daet Kall")).toBe("DK");
    expect(initialsOf("nile logistics group")).toBe("NL");
    expect(initialsOf("ERP")).toBe("E");
    expect(initialsOf("مشروع جديد")).toBe("مج");
    expect(initialsOf("  (Acme) - retail ")).toBe("AR");
    expect(initialsOf("   ")).toBe("?");
  });
  it("gives the same colours to the same name, whatever its case or spacing", () => {
    expect(hueOf("Daet  Kall")).toBe(hueOf("daet kall"));
    expect(artOf("Daet Kall")).toEqual(artOf(" DAET   KALL "));
    expect(hueOf("Daet Kall")).toBeGreaterThanOrEqual(0);
    expect(hueOf("Daet Kall")).toBeLessThan(360);
  });
  it("draws the banner as one flat tint, never a gradient", () => {
    expect(artOf("Zahra Clinic").banner).not.toContain("gradient");
  });
  it("spreads different names over different colours", () => {
    const hues = new Set(
      ["Nile Logistics", "Zahra Clinic", "Acme Retail", "Sand Box", "Blue Mill", "Oud House"].map(hueOf),
    );
    expect(hues.size).toBeGreaterThanOrEqual(5);
  });
});
