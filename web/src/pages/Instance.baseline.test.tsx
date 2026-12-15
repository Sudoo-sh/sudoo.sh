// Characterisation of the Instance page before it is split (Task 153): every tab of a demo instance is rendered to
// static HTML with the demo backend's own answers (demo/backend/api.ts) and compared with the recorded HTML in
// __snapshots__. A behaviour-preserving move must leave every snapshot unchanged; a deliberate change updates them
// with `npx vitest run -u` and says why in the pull request.

// @vitest-environment jsdom
import { beforeAll, describe, expect, it, vi } from "vitest";

// one fixed moment, set before the demo backend loads: its sample data is dated from the time it loads
vi.hoisted(() => {
  process.env.TZ = "UTC"; // dates are shown in local time: the same recordings on every machine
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

import { session } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { renderPage as render, startDemo } from "@/test/demo-page";
import { InstanceView } from "./Instance";

beforeAll(startDemo);

const TABS = [
  "",
  "activity",
  "code",
  "logs",
  "backups",
  "domains",
  "settings",
  "access",
  "mail",
  "shell",
  "tools",
  "upgrade",
];

describe("the Instance page, as it is", () => {
  it.each(TABS)("renders the tab %s of a production instance", async (tab) => {
    const html = await render(`/i/acme-retail-main/${tab}`, <InstanceView name="acme-retail-main" tab={tab} />);
    expect(html).toContain("acme-retail-main");
    expect(html).toMatchSnapshot();
  });
});

describe("the Instance page for other people, stages and layouts", () => {
  it.each(["viewer", "developer", "maintainer"] as const)("shows the tabs a %s may open", async (role) => {
    session.role = role;
    try {
      const html = await render("/i/acme-retail-main", <InstanceView name="acme-retail-main" tab="" />);
      expect(html).toMatchSnapshot();
    } finally {
      session.role = "admin";
    }
  });

  it.each([
    ["acme-retail-pos-refunds", ""],
    ["acme-retail-pos-refunds", "settings"],
    ["acme-retail-pos-refunds", "backups"],
    ["acme-retail-staging", ""],
  ])("renders %s, tab %s", async (name, tab) => {
    const html = await render(`/i/${name}/${tab}`, <InstanceView name={name} tab={tab} />);
    expect(html).toContain(name);
    expect(html).toMatchSnapshot();
  });

  it.each(["", "settings", "history", "branch-settings"])(
    "renders embedded in a project branch, tab %s",
    async (tab) => {
      const lead = { id: "history", label: "History", icon: <span />, content: <p>the branch history</p> };
      const trail = {
        id: "branch-settings",
        label: "Branch settings",
        icon: <span />,
        content: <p>branch settings</p>,
      };
      const html = await render(
        `/projects/acme-retail/branches/main/${tab}`,
        <InstanceView
          name="acme-retail-main"
          tab={tab}
          embedded
          afterDelete="/projects/acme-retail"
          tabLink={(id) => `/projects/acme-retail/branches/main${id ? `/${id}` : ""}`}
          lead={lead}
          trail={trail}
        />,
      );
      expect(html).toMatchSnapshot();
    },
  );

  it.each(["", "settings", "backups"])("renders in Arabic, tab %s", async (tab) => {
    setLocale("ar", false);
    try {
      const html = await render(`/i/acme-retail-main/${tab}`, <InstanceView name="acme-retail-main" tab={tab} />);
      expect(html).toMatchSnapshot();
    } finally {
      setLocale("en", false);
    }
  });
});
