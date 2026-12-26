import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", () => {
  const pick = (all: Record<"en" | "ar", unknown>) => all[lang.current];
  return { useT: pick, words: pick, getLocale: () => lang.current };
});
vi.mock("@/api/queries", () => ({
  keys: { instance: () => [], instances: [], resources: () => [] },
  useCall: () => ({ mutate: () => {}, isPending: false }),
}));
vi.mock("@/components/ResourcesCard", () => ({ ResourcesCard: () => null, RightSizeNote: () => null }));
vi.mock("@/components/AccessRules", () => ({ AccessRulesCard: () => null }));
vi.mock("@/components/ProductionMail", () => ({ ProductionMailCard: () => null }));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));
vi.mock("./permissions", () => ({ useCanIn: () => () => true }));

import { SettingsTab } from "./SettingsTab";

const app = (name: string, more: object) => ({ name, url: `https://x/${name}`, ref: "main", commit: "a", ...more });
const page = (settings: object, plain = true) =>
  renderToStaticMarkup(
    <SettingsTab
      plain={plain}
      instance={
        {
          name: "books",
          stage: "staging",
          source: "plain",
          odoo: null,
          capabilities: ["push_updates"],
          apps: [app("frappe", { can_follow: false }), app("shop", { can_follow: true, followed: true })],
          settings: { auto_update: true, auto_upgrade: false, auto_pause: false, delete_after_days: 0, ...settings },
        } as unknown as Instance
      }
    />,
  );

beforeEach(() => {
  lang.current = "en";
});

describe("the apps of an instance that a push updates", () => {
  it("are not shown while the panel does not offer it", () => {
    expect(page({ auto_update_possible: false })).not.toMatch(/Get new code automatically|Follow/);
    expect(page({})).not.toMatch(/Get new code automatically|Follow/);
  });
  it("nor is Odoo's own, for an instance of a branch", () => {
    expect(page({ auto_update_possible: false }, false)).not.toMatch(/Get new code automatically|modules/);
  });
  it("can be chosen once it is on, except those that are never followed", () => {
    const html = page({ auto_update_possible: true });
    expect(html).toContain("Get new code automatically");
    expect(html).toContain("Follow \u2066shop\u2069");
    expect(html).not.toContain("Follow \u2066frappe\u2069");
    expect(page({ auto_update_possible: true, auto_update: false })).not.toContain("Follow");
  });
  it("are named in Arabic too", () => {
    lang.current = "ar";
    expect(page({ auto_update_possible: true })).toContain("تابِع \u2066shop\u2069");
  });
});
