// A branch's page in a project: the tab its address names. The page runs against the demo backend, with the branches of
// its ERPNext project.

// @vitest-environment jsdom
import { Route, Routes } from "react-router";
import { beforeAll, describe, expect, it, vi } from "vitest";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import builds from "@/i18n/builds";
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
});
