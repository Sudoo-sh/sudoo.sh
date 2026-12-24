// @vitest-environment jsdom
// Installing from a plugin's card: the button becomes a ring, one press asks once, the tick, then the new state; the
// focus stays; a page opened meanwhile shows the same work; and the restart comes after the last plugin.

import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { keys } from "@/api/queries";
import type { CatalogPlugin, InstalledPlugin, Job } from "@/api/types";
import { PREFERENCES_KEY } from "@/lib/preferences";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

const restart = vi.hoisted(() => ({ asked: 0, back: null as null | ((ok: boolean) => void) }));
vi.mock("@/lib/restart", () => ({
  waitForBackend: () => {
    restart.asked++;
    return new Promise<boolean>((resolve) => (restart.back = resolve));
  },
}));
vi.mock("@/components/Shell", () => ({ Page: () => null, PageHead: () => null, useCan: () => () => true }));
vi.mock("@/components/Session", () => ({ useCan: () => () => true, useMe: () => ({ role: "super_admin" }) }));

import { ToastProvider } from "./app/overlay";
import { PluginWorkProvider } from "./PluginWork";
import { PluginCard } from "@/pages/Plugins";
import { usePlugins } from "@/api/queries";

const plugin = (id: string, name: string, type = "mailer") =>
  ({
    id,
    name,
    type,
    description: "",
    tier: "free",
    action: "install",
    plans: [],
    requires: [],
    tags: [],
  }) as unknown as CatalogPlugin;
const MAIL = plugin("com.sample.mail", "Mail");
const CHAT = plugin("com.sample.chat", "Chat");
const SNOW = plugin("com.sample.snow", "Snow", "effect");

let installed: InstalledPlugin[];
let working: { plugin: string; restarts: boolean; job: Job }[];
let refuse: string | null;
const sent: { method: string; path: string; body: unknown }[] = [];
let client: QueryClient;
let root: Root;
let host: HTMLElement;

const job = (id: string, status: Job["status"], percent: number | null = 0): Job =>
  ({
    id,
    status,
    progress_percent: percent,
    kind: "plugin-install",
    action: "Install",
    instance: "panel:plugins",
    steps: [],
    notes: [],
    error: status === "failed" ? "No room" : null,
  }) as unknown as Job;
const own = (one: CatalogPlugin, extra: Partial<InstalledPlugin> = {}) =>
  ({
    ...one,
    version: "1.0.0",
    status: "active",
    enabled: true,
    restart_pending: false,
    ...extra,
  }) as unknown as InstalledPlugin;

const settle = (ms = 0) => act(async () => void (await new Promise((resolve) => setTimeout(resolve, ms))));
/** The job changes on the server, and the page hears of it as from the live events. */
const hear = async (id: string, status: Job["status"], percent: number | null) => {
  for (const item of working) if (item.job.id === id) item.job = job(id, status, percent);
  if (status === "success" || status === "failed") working = working.filter((item) => item.job.id !== id);
  await act(async () => void client.setQueryData(keys.job(id), job(id, status, percent)));
  await settle(20);
};

beforeEach(() => {
  installed = [];
  working = [];
  refuse = null;
  sent.length = 0;
  restart.asked = 0;
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    const path = new URL(url, "http://panel").pathname.replace("/api/v1", "");
    const method = init?.method ?? "GET";
    const answer = (status: number, body: unknown) =>
      new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (method !== "GET") sent.push({ method, path, body: init?.body ? JSON.parse(String(init.body)) : null });
    if (method === "POST" && path === "/plugins") {
      if (refuse) return answer(409, { title: "Conflict", status: 409, detail: refuse });
      const id = (JSON.parse(String(init!.body)) as { id: string }).id;
      const started = job(`job-${id}`, "queued");
      working.push({ plugin: id, restarts: id !== SNOW.id, job: started });
      return answer(202, { data: started });
    }
    if (path.endsWith("/disable")) installed = installed.map((p) => ({ ...p, enabled: false }));
    if (path === "/plugins") return answer(200, { data: installed });
    if (path === "/plugins/work") return answer(200, { data: working });
    if (path.startsWith("/jobs/")) {
      const found = working.find((item) => path.endsWith(item.job.id));
      return found ? answer(200, { data: found.job }) : answer(404, { status: 404, detail: "none" });
    }
    if (path === "/visual-effects") return answer(200, { data: [{ id: SNOW.id, on: true, status: "out_of_season" }] });
    return answer(200, { data: {} });
  });
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

function Cards({ plugins }: { plugins: CatalogPlugin[] }) {
  const { data } = usePlugins();
  return plugins.map((one) => (
    <PluginCard key={one.id} plugin={one} installed={data?.find((p) => p.id === one.id)} onOpen={() => {}} />
  ));
}
async function show(...plugins: CatalogPlugin[]) {
  client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 60_000 } } });
  client.setQueryData(PREFERENCES_KEY, {});
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () =>
    root.render(
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <ToastProvider>
            <PluginWorkProvider>
              <Cards plugins={plugins} />
            </PluginWorkProvider>
          </ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
  await settle(20);
}
const card = (one: CatalogPlugin) => host.querySelector<HTMLElement>(`[data-plugin-card="${one.id}"]`)!;
const button = (one: CatalogPlugin) => card(one).querySelector<HTMLButtonElement>(".work-button");
const press = async (element: HTMLElement, times = 1) => {
  await act(async () => {
    for (let i = 0; i < times; i++) element.click();
  });
  await settle(20);
};
const posts = () => sent.filter((one) => one.path === "/plugins");

describe("an effect", () => {
  it("is on after one press, shown on its card, and can be turned off there", async () => {
    await show(SNOW);
    expect(button(SNOW)!.textContent).toBe("Turn on");
    button(SNOW)!.focus();
    const pressed = button(SNOW)!;
    await press(pressed, 3); // a double click, and one more
    expect(posts()).toEqual([{ method: "POST", path: "/plugins", body: { id: SNOW.id, turn_on: true } }]);
    await hear("job-com.sample.snow", "running", 33);
    expect(button(SNOW)).toBe(pressed); // the same button all the way: the focus stays on it
    expect(document.activeElement).toBe(pressed);
    expect(pressed.getAttribute("aria-label")).toContain("Installing");
    expect(pressed.textContent).toContain("33");
    installed = [own(SNOW)];
    await hear("job-com.sample.snow", "success", 100);
    expect(button(SNOW)!.dataset.stage).toBe("done");
    expect(card(SNOW).querySelector(".work-ring[data-done] .tick")).not.toBeNull();
    expect(host.querySelector("[role=status].sr-only")!.textContent).toContain("Snow");
    expect(restart.asked).toBe(0);
    await settle(2400);
    expect(button(SNOW)!.textContent).toBe("Turn off");
    expect(card(SNOW).querySelector(".pc-note")!.textContent).toContain("On");
    await press(button(SNOW)!);
    expect(sent.at(-1)!.path).toBe(`/plugins/${SNOW.id}/disable`);
    expect(button(SNOW)!.textContent).toBe("Turn on");
  });
});

describe("a plugin that restarts the panel", () => {
  it("says so, and waits until the panel is back; the panel is waited for once, after the last plugin", async () => {
    await show(MAIL, CHAT);
    await press(button(MAIL)!);
    await press(button(CHAT)!);
    expect(posts()).toHaveLength(2);
    expect(button(CHAT)!.textContent).toContain("Waiting");
    expect(card(MAIL).querySelector(".pc-note")!.textContent).toContain("restarts");
    await hear("job-com.sample.mail", "success", 100);
    expect(button(MAIL)!.textContent).toContain("Restarting");
    expect(restart.asked).toBe(0); // the other one still runs
    await hear("job-com.sample.chat", "success", 100);
    expect(restart.asked).toBe(1);
    installed = [own(MAIL), own(CHAT)];
    await act(async () => restart.back!(true));
    await settle(30);
    expect(button(MAIL)!.dataset.stage).toBe("done");
    expect(button(CHAT)!.dataset.stage).toBe("done");
    await settle(2400);
    expect(card(MAIL).textContent).toContain("Installed");
    expect(button(MAIL)).toBeNull();
  });
});

describe("what goes on elsewhere, or goes wrong", () => {
  it("shows an installation that was running before the page was opened", async () => {
    working = [{ plugin: MAIL.id, restarts: true, job: job("j9", "running", 50) }];
    await show(MAIL);
    await settle(40);
    expect(button(MAIL)!.dataset.stage).toBe("running");
    expect(button(MAIL)!.textContent).toContain("50");
    await press(button(MAIL)!);
    expect(posts()).toHaveLength(0); // it opens the details
  });

  it("offers the button again when the panel refuses", async () => {
    refuse = "This plugin is being worked on already.";
    await show(MAIL);
    await press(button(MAIL)!);
    expect(button(MAIL)!.textContent).toBe("Install");
    expect(document.body.textContent).toContain(refuse);
  });

  it("says on the card that it failed, and tries again", async () => {
    await show(MAIL);
    await press(button(MAIL)!);
    await hear("job-com.sample.mail", "failed", 50);
    expect(card(MAIL).querySelector(".pc-note.failed")!.textContent).toContain("was not installed");
    expect(button(MAIL)!.textContent).toBe("Try again");
    await press(button(MAIL)!);
    expect(posts()).toHaveLength(2);
  });
});
