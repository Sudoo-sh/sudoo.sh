// Characterisation of the Instance page before it is split (Task 153): every tab of a demo instance is rendered to
// static HTML with the demo backend's own answers (demo/backend/api.ts) and compared with the recorded HTML in
// __snapshots__. A behaviour-preserving move must leave every snapshot unchanged; a deliberate change updates them
// with `npx vitest run -u` and says why in the pull request.

// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { beforeAll, describe, expect, it, vi } from "vitest";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;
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

import { answer } from "@/demo/backend/api";
import { seedTeams } from "@/demo/backend/access";
import { seedProjects } from "@/demo/backend/projects";
import { seedAll, session } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { RequireSession } from "@/components/Session";
import { InstanceView } from "./Instance";

async function demoFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const url = new URL(String(input), "http://panel.test/");
  const method = (init?.method ?? "GET").toUpperCase();
  const body = typeof init?.body === "string" && init.body ? JSON.parse(init.body) : undefined;
  const found = await answer(method, url.pathname.replace(/^\/api\/v1/, ""), url.searchParams, body);
  if (found.status === 204) return new Response(null, { status: 204 });
  return new Response(JSON.stringify(found.body ?? null), {
    status: found.status,
    headers: { "Content-Type": "application/json", ...found.headers },
  });
}

/** The page's HTML once every query it asks for has its demo answer and nothing is loading. */
async function render(path: string, element: React.ReactNode): Promise<string> {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route element={<RequireSession />}>
              <Route path="*" element={element} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
  // settled: nothing loading and the same HTML for six rounds (lazy parts of the page load in between) (React's generated ids are made neutral: they
  // count every component rendered before, in this test file too)
  const html = () =>
    host.innerHTML.replace(/_r_[0-9a-z]+_/g, "_r_").replace(/(\/profiles\/\d{8}-\d{6})-[0-9a-f]{6}/g, "$1-random"); // the demo's profile ids end in random letters
  let last = "";
  let same = 0;
  for (let round = 0; round < 200 && same < 6; round++) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 25));
    });
    const now = html();
    same = client.isFetching() === 0 && now === last ? same + 1 : 0;
    last = now;
  }
  act(() => root.unmount());
  host.remove();
  return last;
}

beforeAll(() => {
  vi.stubGlobal("fetch", demoFetch);
  // what jsdom does not have: no media query matches, live streams never send anything
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  })); // fmt: skip
  vi.stubGlobal(
    "EventSource",
    class {
      readyState = 0;
      onmessage = null;
      onerror = null;
      onopen = null;
      addEventListener() {}
      removeEventListener() {}
      close() {}
    },
  );
  localStorage.clear(); // the demo keeps its paid packages there (demo/backend/premium.ts): every run starts the same
  sessionStorage.clear();
  seedAll();
  seedTeams();
  seedProjects();
  session.signedIn = true;
});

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
