// Characterisation of the Settings page before its definitions move out (Task 153): every tab rendered for a super
// admin with the demo backend's own settings (test/demo-page.tsx) and compared with the recorded HTML in __snapshots__. A
// behaviour-preserving move leaves every recording unchanged; a deliberate change updates them (`npx vitest run -u`)
// and says why in the pull request.

// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from "vitest";

// one fixed moment, set before the demo backend loads: its sample data is dated from the time it loads
vi.hoisted(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-14T12:00:00Z"));
});

// charts draw on a canvas jsdom does not have: a stand-in shows what the page gave them
const { chart } = vi.hoisted(() => ({
  chart: (props: Record<string, unknown>) => <div data-chart={Object.keys(props).sort().join(",")} />,
}));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import { acceptLicence, LICENCE } from "@/demo/backend/licence";
import { session } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { renderPage, startDemo } from "@/test/demo-page";
import { SettingsPage } from "./Settings";

beforeAll(() => {
  startDemo();
  session.role = "super_admin"; // the settings themselves are a super admin's (settings.manage); admins see headings
  // a super admin is first sent to the licence page until the panel's licence is accepted: in the demo's own records
  // (in memory, this test only) it is, so the page stays on the tab asked for
  acceptLicence(
    { accepted: true, version: LICENCE.version, sha256: LICENCE.sha256, use: "personal" },
    { user: "sara", display_name: "Sara Nassar", email: "sara@example.com" },
    "panel",
  );
});

const TABS = [
  "plan", "support", "clients", "maintenance", "sales", "general", "instances", "resources", "odoo", "backups",
  "security", "domains", "email", "servers", "alerts", "github", "marketplace", "advanced", "about",
]; // prettier-ignore

describe("the Settings page, as it is", () => {
  it.each(TABS)("renders the tab %s", async (tab) => {
    const html = await renderPage(`/settings?tab=${tab}`, <SettingsPage />);
    expect(html).toContain("<h1");
    expect(html).toMatchSnapshot();
  });

  it("renders for an administrator, who sees the groups but not the settings", async () => {
    session.role = "admin";
    try {
      expect(await renderPage("/settings?tab=security", <SettingsPage />)).toMatchSnapshot();
    } finally {
      session.role = "super_admin";
    }
  });

  it.each(["general", "instances", "security"])("renders in Arabic, tab %s", async (tab) => {
    setLocale("ar", false);
    try {
      expect(await renderPage(`/settings?tab=${tab}`, <SettingsPage />)).toMatchSnapshot();
    } finally {
      setLocale("en", false);
    }
  });
});
