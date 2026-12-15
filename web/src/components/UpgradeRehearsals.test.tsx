import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { UpgradeRehearsal } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/upgrades")).default;
  return {
    useT: () => words[lang.current],
    words: () => words[lang.current],
    getLocale: () => lang.current,
    intlTag: () => "en",
  };
});
vi.mock("@/api/client", () => ({ api: {}, errorText: (e: unknown) => String(e) }));
vi.mock("@/api/queries", () => ({ keys: {}, useCall: () => ({}), useUpgrade: () => ({}) }));
vi.mock("@/components/app/typed-confirm", () => ({ useTypedConfirm: () => ({ ready: true, field: null }) }));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));

import { RehearsalList } from "./UpgradeTab";

const done: UpgradeRehearsal = {
  id: "abc123abc123",
  source: "acme-prod",
  target: "19.0",
  method: "openupgrade",
  instance: "acme-prod-rehearsal-19",
  instance_exists: true,
  state: "done",
  by: "ada",
  job: "j1",
  started_at: "2026-12-01T10:00:00Z",
  finished_at: "2026-12-01T10:40:00Z",
  verdict: "problems",
  counts: { checked: 40, ok: 37, failed: 1, missing: 1, not_ported: 1 },
  keep_days: 3,
};

const render = (list: UpgradeRehearsal[]) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <RehearsalList rehearsals={list} />
    </MemoryRouter>,
  );

beforeEach(() => {
  lang.current = "en";
});

describe("upgrade rehearsals", () => {
  it("shows each rehearsal's verdict, what fails, its instance and the report to download", () => {
    const html = render([done]);
    expect(html).toContain("Needs work first");
    expect(html).toContain("1 failing, 1 missing, 1 not ported");
    expect(html).toContain('href="/i/acme-prod-rehearsal-19"');
    expect(html).toContain('href="/api/v1/instances/acme-prod/upgrade/rehearsals/abc123abc123/report"');
    lang.current = "ar";
    expect(render([done])).toContain("تنزيل التقرير");
  });

  it("a running rehearsal has no report yet, and a deleted instance is no link", () => {
    const html = render([
      { ...done, state: "running", verdict: null, counts: null, instance_exists: false, finished_at: null },
    ]);
    expect(html).toContain("Running");
    expect(html).not.toContain("Download the report");
    expect(html).toContain("(deleted)");
    expect(html).not.toContain('href="/i/');
  });

  it("says when there is none", () => {
    expect(render([])).toContain("No rehearsal yet.");
  });
});
