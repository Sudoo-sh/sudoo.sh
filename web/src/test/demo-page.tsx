// Pages rendered with the demo's own data, for the recordings that pin a page before it is changed
// (pages/*.baseline.test.tsx). The page runs in jsdom; its requests are answered by the demo backend
// (demo/backend/api.ts) through a stubbed fetch, and the HTML is read once nothing loads and it holds still.
//
// Each test file keeps two things itself, because Vitest hoists them only inside test files: the fixed clock set
// before the demo loads (its sample data is dated from load time), and the canvas chart stand-ins (vi.mock).

import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import { answer } from "@/demo/backend/api";
import { seedTeams } from "@/demo/backend/access";
import { seedProjects } from "@/demo/backend/projects";
import { seedAll, session } from "@/demo/backend/state";
import { RequireSession } from "@/components/Session";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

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

/** The demo, freshly seeded and signed in as its administrator, behind fetch; call in beforeAll. */
export function startDemo() {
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
  }));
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
  Element.prototype.scrollIntoView ??= () => {}; // jsdom lays nothing out, so there is nothing to scroll to
  localStorage.clear(); // the demo keeps its paid packages there (demo/backend/premium.ts): every run starts the same
  sessionStorage.clear();
  seedAll();
  seedTeams();
  seedProjects();
  session.signedIn = true;
}

/** The page's HTML at `path` once every query it asks for has its demo answer and nothing is loading. */
export async function renderPage(path: string, element: React.ReactNode): Promise<string> {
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
  // settled: nothing loading and the same HTML for six rounds (lazy parts of the page load in between). React's
  // generated ids count every component rendered before, in this test file too, and the demo's profile ids end in
  // random letters: both are made neutral.
  const html = () =>
    host.innerHTML.replace(/_r_[0-9a-z]+_/g, "_r_").replace(/(\/profiles\/\d{8}-\d{6})-[0-9a-f]{6}/g, "$1-random");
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
