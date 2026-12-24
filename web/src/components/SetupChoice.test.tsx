// The setup page's question what the server will run (pages/Setup.tsx, Server step).

// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "@/i18n";
import words from "@/i18n/setup";
import { RunsStep } from "./SetupChoice";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;
const BIG = { memory_mb: 16000, disk_free_gb: 80 };

const draw = (props: Partial<Parameters<typeof RunsStep>[0]>) => {
  const host = document.createElement("div");
  document.body.replaceChildren(host);
  act(() => createRoot(host).render(<RunsStep runs="odoo" check={BIG} onChange={() => {}} {...props} />));
  return host;
};
const choices = (host: HTMLElement) => [...host.querySelectorAll<HTMLButtonElement>("[role=radio]")];

afterEach(() => setLocale("en", false));

describe("what the server will run", () => {
  it.each(["odoo", "erpnext", "both"] as const)("shows the installer's answer: %s", (runs) => {
    const chosen = choices(draw({ runs })).map((one) => one.getAttribute("aria-checked") === "true");
    expect(chosen).toEqual([runs === "odoo", runs === "erpnext", runs === "both"]);
  });

  it("can be changed", () => {
    const onChange = vi.fn();
    for (const one of choices(draw({ onChange }))) act(() => one.click());
    expect(onChange.mock.calls.flat()).toEqual(["odoo", "erpnext", "both"]);
  });

  it.each(["en", "ar"] as const)("says what ERPNext needs, and when the server has less: %s", (locale) => {
    setLocale(locale, false);
    const t = words[locale].runs;
    expect(draw({}).textContent).not.toContain(t.needs);
    expect(draw({ runs: "both" }).textContent).toContain(t.needs);
    expect(draw({ runs: "both", check: null }).textContent).toContain(t.needs);
    for (const less of [{ memory_mb: 3900 }, { disk_free_gb: 25 }])
      expect(draw({ runs: "erpnext", check: { ...BIG, ...less } }).textContent).toContain(t.tooSmall);
    const enough = { memory_mb: 7800, disk_free_gb: 30 }; // what a server of 8 GB reports
    expect(draw({ runs: "erpnext", check: { ...BIG, ...enough } }).textContent).not.toContain(t.tooSmall);
    expect(draw({ runs: "erpnext" }).textContent).toContain(t.trademark);
    expect(Object.values(t).join(" ")).not.toMatch(/docker|buildx|container|حاوي|دوكر/i);
  });
});
