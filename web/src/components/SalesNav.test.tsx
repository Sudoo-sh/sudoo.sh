// @vitest-environment jsdom
// The notice of the selling pages while Odoo is switched off for new instances: nothing new can be sold.

import { cleanup, render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  sales: undefined as unknown,
  may: true,
}));
vi.mock("@/api/sales", () => ({ useSales: () => ({ data: state.sales }) }));
vi.mock("./Session", () => ({ useCan: () => () => state.may }));
vi.mock("./Shell", () => ({ NavGroup: () => null, NavItem: () => null }));

import words from "@/i18n/sales";
import { setLocale } from "@/i18n";
import { SalesGate } from "./SalesNav";

afterEach(() => {
  cleanup();
  setLocale("en", false);
  state.may = true;
});

const draw = (on_hold: { store_told: boolean } | null | undefined) => {
  state.sales = { gate: { state: "on", until: null }, on_hold };
  return render(
    <MemoryRouter>
      <SalesGate />
    </MemoryRouter>,
  ).container;
};

describe("selling while Odoo is switched off", () => {
  it("says nothing on a panel that offers Odoo", () => {
    expect(draw(null).textContent).toBe("");
    expect(draw(undefined).textContent).toBe(""); // an older panel
  });

  it.each(["en", "ar"] as const)("says that nothing new can be sold, and whether the store knows: %s", (locale) => {
    setLocale(locale, false);
    const t = words[locale].hold;
    const told = draw({ store_told: true });
    expect(told.textContent).toContain(t.text);
    expect(told.textContent).not.toContain(t.waiting);
    expect(told.querySelector("a")?.getAttribute("href")).toContain("focus=odoo_enabled");
    expect(draw({ store_told: false }).textContent).toContain(t.waiting);
  });

  it("links to the setting only for who may change it", () => {
    state.may = false;
    expect(draw({ store_told: true }).querySelector("a")).toBeNull();
  });
});
