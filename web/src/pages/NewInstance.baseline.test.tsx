// The New instance page of a panel that offers Odoo only, as every panel does until an administrator turns another
// application on (FRAPPE_ENABLED): recorded with the code of 3.15, before the panel knew any other. Nothing of the
// others may show there. A deliberate change of the page updates the recording with `npx vitest run -u` and says why.

// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from "vitest";

// one fixed moment, set before the demo backend loads: its sample data is dated from the time it loads
vi.hoisted(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-14T12:00:00Z"));
});

import { settings } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { renderPage, startDemo } from "@/test/demo-page";
import { NewInstancePage } from "./NewInstance";

beforeAll(() => {
  startDemo();
  settings.find((one) => one.key === "frappe_enabled")!.value = false; // the demo offers ERPNext
});

/** The page's HTML; the end of the suggested name is drawn by lot. */
const draw = async () => (await renderPage("/new", <NewInstancePage />)).replace(/-[0-9a-f]{4}(?=")/g, "-xxxx");

describe("the New instance page where only Odoo is offered", () => {
  it.each(["en", "ar"] as const)("is what it was: %s", async (locale) => {
    setLocale(locale, false);
    try {
      expect(await draw()).toMatchSnapshot();
    } finally {
      setLocale("en", false);
    }
  });
});
