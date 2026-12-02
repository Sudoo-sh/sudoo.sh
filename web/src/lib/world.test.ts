// The starter data editor's pickers list Odoo's languages, the countries and the currencies by name (lib/world.ts).
import { describe, expect, test } from "vitest";
import { countries, currencies, languages, ODOO_LANGUAGES } from "./world";

describe("world", () => {
  test("languages show their name and Odoo's code", () => {
    const found = languages("en");
    expect(found).toHaveLength(ODOO_LANGUAGES.length);
    expect(found.find((l) => l.value === "ar_001")?.label).toMatch(/^Arabic.*\(ar_001\)$/);
    expect(languages("ar").find((l) => l.value === "ar_001")?.label).toMatch(/العربية/);
  });

  test("countries and currencies come with their codes", () => {
    expect(countries("en").find((c) => c.value === "SA")?.label).toBe("Saudi Arabia (SA)");
    expect(countries("en").some((c) => c.value === "ZZ")).toBe(false);
    expect(currencies("en").find((c) => c.value === "SAR")?.label).toBe("Saudi Riyal (SAR)");
  });
});
