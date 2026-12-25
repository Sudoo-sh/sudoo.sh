import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { HealthSignal, ProjectHealth } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/health")).default;
  return { useT: () => words[lang.current], words: () => words[lang.current], getLocale: () => lang.current };
});
vi.mock("./charts/Sparkline", () => ({ Sparkline: () => <canvas data-chart="history" /> }));
vi.mock("@/api/client", () => ({ api: {} }));

import { fixLink, HealthBadge, ProjectHealthView } from "./ProjectHealth";

const signal = (key: HealthSignal["key"], score: number | null): HealthSignal => ({
  key,
  score,
  value: null,
  weight: 10,
  action: key,
});

const health: ProjectHealth = {
  score: 62,
  colour: "amber",
  coverage: 80,
  branches: [
    {
      branch: "main",
      instance: "acme-main",
      score: 62,
      colour: "amber",
      coverage: 80,
      signals: [signal("backups", 0), signal("errors", null), signal("updates", 70)],
    },
  ],
  fixes: [{ ...signal("backups", 0), branch: "main", instance: "acme-main" }],
  history: [
    { at: "2026-12-01T00:00:00Z", score: 80 },
    { at: "2026-12-02T00:00:00Z", score: 62 },
  ],
  weights: {
    backups: 20,
    restore_test: 10,
    code_checks: 10,
    errors: 15,
    response_time: 10,
    growth: 5,
    certificate: 10,
    odoo_version: 10,
    updates: 5,
    scheduled_actions: 5,
  },
  thresholds: { green: 80, amber: 50 },
};

const render = (found: ProjectHealth) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ProjectHealthView project="acme" health={found} />
    </MemoryRouter>,
  );

beforeEach(() => {
  lang.current = "en";
});

describe("ProjectHealth", () => {
  it("keeps everything inside the card's margin", () => {
    const html = render(health);
    expect(html).toMatch(/^<section class="card health-card"[^>]*><div class="card-body stack">/);
  });

  it("shows the score, its colour, what to fix first with a button, the branches and the history", () => {
    const html = render(health);
    expect(html).toContain(">62<");
    expect(html).toContain("Needs care");
    expect(html).toContain("Based on 80%");
    expect(html).toContain("Fix these first");
    expect(html).toContain('href="/projects/acme/branches/main/backups?instance=acme-main"');
    expect(html).toContain("not measured");
    expect(html).toContain('data-chart="history"');
    lang.current = "ar";
    expect(render(health)).toContain("يحتاج إلى عناية");
  });

  it("says when there is no score, and when nothing needs fixing", () => {
    const none = render({ ...health, score: null, colour: "grey", fixes: [], branches: [], history: [] });
    expect(none).toContain("No score yet");
    expect(none).not.toContain("Fix these first");
    expect(render({ ...health, score: 100, colour: "green", fixes: [], coverage: 100 })).toContain("Nothing to fix");
  });

  it("links each signal to where it is fixed", () => {
    const at = (action: HealthSignal["key"]) => fixLink("acme", { action, branch: "eu/main", instance: "i" });
    expect(at("backups")).toBe("/projects/acme/branches/eu%2Fmain/backups?instance=i");
    expect(at("restore_test")).toBe("/projects/acme/branches");
    expect(at("code_checks")).toBe("/projects/acme/builds");
    expect(at("certificate")).toContain("/domains?");
    expect(at("odoo_version")).toContain("/upgrade?");
    expect(at("scheduled_actions")).toContain("/logs?");
    expect(at("errors")).toContain("/overview?");
  });

  it("opens the instance itself where there is no branch, and a safe copy where that tests the restore", () => {
    const at = (action: HealthSignal["key"], copies = true) =>
      fixLink("books", { action, branch: "", instance: "books-live" }, copies);
    expect(at("backups")).toBe("/i/books-live/backups");
    expect(at("certificate")).toBe("/i/books-live/domains");
    expect(at("errors")).toBe("/i/books-live");
    expect(at("restore_test")).toBe("/new?copy=books-live");
    expect(at("restore_test", false)).toBe("/projects/books/branches");
  });

  it("names the instance and the safe copy for another application", () => {
    const found: ProjectHealth = {
      ...health,
      branches: [{ ...health.branches[0]!, branch: "", instance: "books-live", signals: [signal("restore_test", 0)] }],
      fixes: [{ ...signal("restore_test", 0), branch: "", instance: "books-live" }],
    };
    const show = () =>
      renderToStaticMarkup(
        <MemoryRouter>
          <ProjectHealthView project="books" health={found} odoo={false} />
        </MemoryRouter>,
      );
    const html = show();
    expect(html).toContain("Production instances");
    expect(html).toContain("<bdi>books-live</bdi>");
    expect(html).toContain("Make a safe copy of production");
    expect(html).not.toMatch(/odoo|staging branch/i);
    lang.current = "ar";
    expect(show()).toContain("نسخة آمنة");
  });

  it("names and opens the instance itself where there is no branch", () => {
    const at = (action: HealthSignal["key"]) => fixLink("plain", { action, branch: "", instance: "plain-live" });
    expect(at("backups")).toBe("/i/plain-live/backups");
    expect(at("certificate")).toBe("/i/plain-live/domains");
    expect(at("odoo_version")).toBe("/i/plain-live/upgrade");
    expect(at("errors")).toBe("/i/plain-live");
    const two = ["plain-live", "plain-shop"].map((instance) => ({ ...health.branches[0]!, branch: "", instance }));
    const html = render({
      ...health,
      branches: two,
      fixes: [{ ...health.fixes[0]!, branch: "", instance: "plain-shop" }],
    });
    expect(html).toContain("<bdi>plain-live</bdi>");
    expect(html).toContain('href="/i/plain-shop/backups"');
  });

  it("puts a badge on the project card only with a score", () => {
    expect(renderToStaticMarkup(<HealthBadge health={{ score: 91, colour: "green" }} />)).toContain("91");
    expect(renderToStaticMarkup(<HealthBadge health={{ score: null, colour: "grey" }} />)).toBe("");
    expect(renderToStaticMarkup(<HealthBadge health={null} />)).toBe("");
  });
});
