// Every page names itself in the browser tab ("Page · Sudoo.sh"), in English and in Arabic: each route of the web app
// (router.tsx) is opened with the demo's data and its title read. A new route fails here until it has an example
// below, so it cannot ship without a title. Run with `npm test`.

// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider, type RouteObject } from "react-router";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

// charts draw on a canvas jsdom does not have; the terminal needs one too
const { chart } = vi.hoisted(() => ({ chart: () => null }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import { acceptLicence, LICENCE } from "@/demo/backend/licence";
import { projects } from "@/demo/backend/projects";
import { instances, session } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { BRAND } from "@/lib/page-title";
import { startDemo } from "@/test/demo-page";
import { portalTitle } from "@/pages/ClientPortal";
import { routes } from "./router";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

/** Every route's path, as written in router.tsx ("/i/:name/:tab?", "*"), children joined to their parent. */
function paths(list: readonly RouteObject[], parent = ""): string[] {
  return list.flatMap((route) => {
    const own =
      route.path === undefined
        ? parent
        : route.path.startsWith("/") || !parent
          ? route.path
          : `${parent}/${route.path}`;
    return [...(route.path !== undefined ? [own] : []), ...paths(route.children ?? [], own)];
  });
}

let project = "";
let instance = "";
/** An address for each route; public ones are opened signed out. */
const examples = (): Record<string, { path: string; signedOut?: boolean; expected?: RegExp }> => ({
  "/login": { path: "/login", signedOut: true, expected: /^(Sign in|تسجيل الدخول) · / },
  "/login/github": { path: "/login/github", signedOut: true },
  "/request-access": { path: "/request-access", signedOut: true, expected: /^(Request access|طلب الوصول) · / },
  "/invite": { path: "/invite", signedOut: true, expected: /^(Invitation|الدعوة) · / },
  "/status/:token": { path: "/status/no-such-token", signedOut: true, expected: /^(Status|الحالة) · / },
  "/setup": { path: "/setup", signedOut: true },
  "/change-password": { path: "/change-password" },
  "/setup-second-factor": { path: "/setup-second-factor" },
  "/licence": { path: "/licence", expected: /^(Licence|الترخيص) · / },
  "/": { path: "/" },
  "/instances": { path: "/instances" },
  "/projects": { path: "/projects" },
  "/recently-deleted": { path: "/recently-deleted" },
  "/products": { path: "/products" },
  "/products/:id": { path: "/products/no-such-product" },
  "/starter-data": { path: "/starter-data" },
  "/starter-data/:id": { path: "/starter-data/no-such-template" },
  "/projects/new": { path: "/projects/new" },
  "/projects/:id": { path: `/projects/${project}` },
  "/projects/:id/branches/:branch/:view?": {
    path: `/projects/${project}/branches/main`,
    expected: /^main · .+ · (Projects|المشاريع) · /,
  },
  "/projects/:id/:tab": { path: `/projects/${project}/builds` },
  "/i/:name/:tab?": { path: `/i/${instance}/logs`, expected: new RegExp(`^(Logs|السجلات) · ${instance} · ${BRAND}$`) },
  "/new": { path: "/new" },
  "/settings": { path: "/settings" },
  "/settings/selling/approval-layers": { path: "/settings/selling/approval-layers" },
  "/settings/company": { path: "/settings/company" },
  "/email-templates": { path: "/email-templates" },
  "/plugins/:tab?/:plugin?": { path: "/plugins" },
  "/accounts": { path: "/accounts" },
  "/teams": { path: "/teams" },
  "/tokens": { path: "/tokens" },
  "/maintenance": { path: "/maintenance" },
  "/updates": { path: "/updates" },
  "/orders": { path: "/orders" },
  "/orders/:id": { path: "/orders/no-such-order" },
  "/demos": { path: "/demos" },
  "/subscriptions": { path: "/subscriptions" },
  "/suggestions": { path: "/suggestions" },
  "/backups": { path: "/backups" },
  "/support-access": { path: "/support-access" },
  "/servers/*": { path: "/servers" },
  "/customise": { path: "/customise" },
  "/activity": { path: "/activity" },
  "/github/app/:step": { path: "/github/app/done" },
  "/github": { path: "/github" },
  "/account": { path: "/account", expected: /^(My account|حسابي) · / },
  "/account/preferences": {
    path: "/account/preferences",
    expected: /^(Preferences · My account|التفضيلات · حسابي) · /,
  },
  "/help/*": { path: "/help" },
  "*": { path: "/no-such-page", expected: /^(Page not found|الصفحة غير موجودة) · / },
});

async function titleAt(path: string, signedOut = false): Promise<string> {
  session.signedIn = !signedOut;
  document.title = BRAND;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  // until the page's code has loaded and every query it asks for has its answer
  for (let round = 0; round < 160 && (client.isFetching() > 0 || round < 8 || document.title === BRAND); round++)
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 25));
    });
  const title = document.title;
  cleanup();
  return title;
}

beforeAll(() => {
  startDemo();
  window.scrollTo = () => {};
  // jsdom lays nothing out: the licence's choices measure themselves with a ResizeObserver
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  session.role = "super_admin";
  acceptLicence(
    { accepted: true, version: LICENCE.version, sha256: LICENCE.sha256, use: "personal" },
    { user: "sara", display_name: "Sara Nassar", email: "sara@example.com" },
    "panel",
  );
  project = [...projects.keys()][0]!;
  instance = [...instances.keys()][0]!;
});
afterEach(() => setLocale("en", false));
afterAll(() => {
  session.signedIn = true;
});

describe("every route", () => {
  it("has an example here", () => {
    expect(
      paths(routes)
        .filter((path) => !(path in examples()))
        .sort(),
    ).toEqual([]);
  });

  for (const locale of ["en", "ar"] as const)
    it(`sets the browser tab's title (${locale})`, { timeout: 120_000 }, async () => {
      const missing: string[] = [];
      for (const [route, example] of Object.entries(examples())) {
        setLocale(locale, false);
        const title = await titleAt(example.path, example.signedOut);
        const named = title !== BRAND && title.endsWith(` · ${BRAND}`);
        if (!named || (example.expected && !example.expected.test(title))) missing.push(`${route}: "${title}"`);
      }
      expect(missing).toEqual([]);
    });
});

describe("the client portal's titles", () => {
  const names = {
    home: "Your projects",
    activity: "Activity log",
    confirm: "Waiting for your e-mail confirmation",
    account: "Account",
    help: "Help",
    maintenance: "Maintenance",
    subscriptions: "Subscriptions",
    demo: "Book a demo",
    project: (id: string) => (id === "acme" ? "Acme" : null),
  };

  it("names each page, a project's pages with the project", () => {
    expect(portalTitle("/", names)).toEqual(["Your projects"]);
    expect(portalTitle("/account", names)).toEqual(["Account"]);
    expect(portalTitle("/maintenance", names)).toEqual(["Maintenance"]);
    expect(portalTitle("/p/acme", names)).toEqual(["Acme"]);
    expect(portalTitle("/p/acme/activity", names)).toEqual(["Activity log", "Acme"]);
    expect(portalTitle("/p/acme/shell/acme-main", names)).toEqual(["acme-main", "Acme"]);
  });

  it("names a project not loaded yet by the list's name", () => {
    expect(portalTitle("/p/other", names)).toEqual(["Your projects"]);
  });
});
