// A branch's page in a project: the tab its address names, and in Arabic no sentence of the panel's in English. The
// page runs against the demo backend, with the branches of its ERPNext project.

// @vitest-environment jsdom
import { Route, Routes } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import { setLocale } from "@/i18n";
import buildReasons from "@/i18n/build-reasons";
import builds from "@/i18n/builds";
import { instances } from "@/demo/backend/state";
import { renderPage, startDemo } from "@/test/demo-page";
import { ProjectPage } from "./Projects";

beforeAll(() => {
  startDemo();
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
});
afterEach(() => setLocale("en", false));

async function branch(path: string): Promise<HTMLElement> {
  const page = document.createElement("div");
  page.innerHTML = await renderPage(
    `/projects/orchard-foods/branches/${path}`,
    <Routes>
      <Route path="/projects/:id" element={<ProjectPage />}>
        <Route path="branches/:branch/:view?" />
      </Route>
    </Routes>,
  );
  return page.querySelector<HTMLElement>(".ws-pane")!;
}

const openTab = (pane: HTMLElement) => pane.querySelector("nav.tabs a.active")?.textContent?.trim();
const content = (pane: HTMLElement) => pane.querySelector(".tab-panel")?.textContent?.trim();

describe("a branch's page", () => {
  it.each(["builds", "upgrade", "code"])(
    "shows its history at the address of a tab it does not have: %s",
    async (tab) => {
      const pane = await branch(`pallet-labels/${tab}`);
      expect(openTab(pane)).toBe(builds.en.history.title);
      expect(content(pane)).toBeTruthy();
    },
  );

  it("shows the tab its address names", async () => {
    expect(openTab(await branch("pallet-labels/backups"))).toBe("Backups");
  });

  it("says in Arabic why the last update failed", async () => {
    setLocale("ar", false);
    const pane = await branch("pallet-labels/backups"); // not the history, which says it too
    expect(pane.textContent).toContain(buildReasons.ar.kept.version);
    expect(pane.textContent).toContain("وهذا الإصدار غير موجود");
    expect(pane.textContent).not.toContain("needs the package");
  });

  it("says when a failed update is tried again, and shows the server's sentence for a failure without a code", async () => {
    const failed = [...instances.values()].find((i) => i.git.branch === "pallet-labels")!;
    const before = failed.update_failure!;
    try {
      failed.update_failure = { ...before, next_try: "2099-01-02T03:04:00Z" };
      expect((await branch("pallet-labels/backups")).textContent).toContain("It is tried again after");
      failed.update_failure = { ...before, next_try: before.failed_at };
      expect((await branch("pallet-labels/backups")).textContent).toContain("at the next check for new code");
      failed.update_failure = { ...before, build: null, message: "The backup failed." };
      expect((await branch("pallet-labels/backups")).textContent).toContain("The backup failed.");
    } finally {
      failed.update_failure = before;
    }
  });

  it("says in Arabic what the branch's new stage does", async () => {
    setLocale("ar", false);
    const pane = await branch("staging");
    expect(pane.textContent).toContain(builds.ar.history.stageMeaning.staging);
    expect(pane.textContent).not.toContain("for testing with real data");
  });
});
