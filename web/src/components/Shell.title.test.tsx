// The browser tab's title follows the page (components/Shell.tsx, lib/page-title.ts): the names the breadcrumb shows,
// the most specific first, then the panel's name, in the language shown. Run with `npm test`.

// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

// charts draw on a canvas jsdom does not have
const { chart } = vi.hoisted(() => ({ chart: () => null }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import { acceptLicence, LICENCE } from "@/demo/backend/licence";
import { session } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { pageTitle } from "@/lib/page-title";
import { startDemo } from "@/test/demo-page";
import { RequireSession } from "./Session";
import { Shell, usePageTitleParts, useSubCrumb } from "./Shell";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

beforeAll(() => {
  startDemo();
  window.scrollTo = () => {}; // jsdom lays nothing out, so there is nothing to scroll
  session.role = "super_admin";
  acceptLicence(
    { accepted: true, version: LICENCE.version, sha256: LICENCE.sha256, use: "personal" },
    { user: "sara", display_name: "Sara Nassar", email: "sara@example.com" },
    "panel",
  );
});
afterEach(() => {
  cleanup();
  setLocale("en", false);
});

/** A page that names its own last crumb, as Settings names its tab. */
function Tab({ name }: { name: string }) {
  useSubCrumb(name);
  return null;
}

/** A page that adds its own names to the title (an instance's tab, a branch), or names it alone (`whole`). */
function Part({ names, whole = false }: { names: string[]; whole?: boolean }) {
  usePageTitleParts(names, whole);
  return null;
}

async function titleAt(path: string, page: React.ReactNode = null): Promise<string> {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const router = createMemoryRouter(
    [{ element: <RequireSession />, children: [{ element: <Shell />, children: [{ path: "*", element: page }] }] }],
    { initialEntries: [path] },
  );
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  // until every query the top bar asks for has its answer
  for (let round = 0; round < 40 && (client.isFetching() > 0 || round < 4); round++)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 25));
    });
  return document.title;
}

describe("pageTitle", () => {
  it("puts the page's names first and the panel's name last", () => {
    expect(pageTitle(["Instances"])).toBe("Instances · Sudoo.sh");
    expect(pageTitle(["E-mail", "Settings"])).toBe("E-mail · Settings · Sudoo.sh");
    expect(pageTitle([undefined, " ", "Projects"])).toBe("Projects · Sudoo.sh");
  });

  it("takes another panel name", () => {
    expect(pageTitle(["Projects"], "My panel")).toBe("Projects · My panel");
  });
});

describe("the browser tab's title", () => {
  it("names the page", async () => {
    expect(await titleAt("/projects")).toBe("Projects · Sudoo.sh");
  });

  it("names a page's own part first", async () => {
    expect(await titleAt("/settings", <Tab name="E-mail" />)).toBe("E-mail · Settings · Sudoo.sh");
  });

  it("names an instance and its project", async () => {
    expect(await titleAt("/i/acme-retail-main")).toBe("acme-retail-main · Acme Retail · Sudoo.sh");
  });

  it("names an instance's tab before the instance", async () => {
    expect(await titleAt("/i/acme-retail-main/logs", <Part names={["Logs"]} />)).toBe(
      "Logs · acme-retail-main · Sudoo.sh",
    );
  });

  it("puts a page's own part before its names", async () => {
    expect(await titleAt("/projects", <Part names={["main"]} />)).toBe("main · Projects · Sudoo.sh");
  });

  it("lets a page name the title alone", async () => {
    expect(await titleAt("/account/nowhere", <Part names={["Page not found"]} whole />)).toBe(
      "Page not found · Sudoo.sh",
    );
  });

  it("is in Arabic when the panel is", async () => {
    setLocale("ar", false);
    expect(await titleAt("/projects")).toBe("المشاريع · Sudoo.sh");
  });

  it("comes back to what it was when the page closes", async () => {
    document.title = "Sudoo.sh";
    expect(await titleAt("/projects")).not.toBe("Sudoo.sh");
    cleanup();
    expect(document.title).toBe("Sudoo.sh");
  });
});
