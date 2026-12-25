// Settings, Instances: what new instances can be made with (ODOO_ENABLED, FRAPPE_ENABLED). The switch of the last one
// that is on is locked, with the reason.

// @vitest-environment jsdom
import { beforeAll, describe, expect, it } from "vitest";
import { acceptLicence, LICENCE } from "@/demo/backend/licence";
import { session, settings } from "@/demo/backend/state";
import words from "@/i18n/settings";
import { renderPage, startDemo } from "@/test/demo-page";
import { isLastOffer } from "./settings/definitions";
import { SettingsPage } from "./Settings";

beforeAll(() => {
  startDemo();
  session.role = "super_admin";
  acceptLicence(
    { accepted: true, version: LICENCE.version, sha256: LICENCE.sha256, use: "personal" },
    { user: "sara", display_name: "Sara Nassar", email: "sara@example.com" },
    "panel",
  );
});

const drawWith = async (odoo: boolean, erpnext: boolean) => {
  const rows = { odoo_enabled: odoo, frappe_enabled: erpnext };
  for (const [key, value] of Object.entries(rows)) settings.find((one) => one.key === key)!.value = value;
  try {
    const page = document.createElement("div");
    page.innerHTML = await renderPage("/settings?tab=instances", <SettingsPage />);
    return page;
  } finally {
    settings.find((one) => one.key === "odoo_enabled")!.value = true;
    settings.find((one) => one.key === "frappe_enabled")!.value = true; // as the demo has them
  }
};
const row = (page: HTMLElement, key: string) => page.querySelector<HTMLElement>(`#setting-${key}`)!;
const locked = (page: HTMLElement, key: string) => {
  const found = row(page, key);
  const off = found.querySelector("[role=switch]")!.hasAttribute("disabled");
  expect(found.textContent!.includes(words.en.lastOffer[key]!)).toBe(off); // never locked without the reason
  return off;
};

describe("the switches of what new instances can be made with", () => {
  it.each([
    [true, false, true, false],
    [false, true, false, true],
    [true, true, false, false],
  ])("Odoo %s, ERPNext %s: locked %s, %s", async (odoo, erpnext, odooLocked, erpnextLocked) => {
    const page = await drawWith(odoo, erpnext);
    expect(locked(page, "odoo_enabled")).toBe(odooLocked);
    expect(locked(page, "frappe_enabled")).toBe(erpnextLocked);
    expect(row(page, "odoo_enabled").textContent).toContain("instances and projects that exist go on");
  });

  it("follows what is chosen before it is saved, and leaves every other setting alone", () => {
    expect(isLastOffer("odoo_enabled", (key) => key === "odoo_enabled")).toBe(true);
    expect(isLastOffer("odoo_enabled", () => true)).toBe(false);
    expect(isLastOffer("auto_pause", (key) => key === "auto_pause")).toBe(false);
  });
});
