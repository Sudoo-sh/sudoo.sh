// Restart on a production instance asks first (CONFIRM_PRODUCTION_RESTART, on by default); with the setting off, or on
// a development or staging instance, one press restarts it. The page runs against the demo backend.

// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import type { Instance } from "@/api/types";
import { answer } from "@/demo/backend/api";
import { seedAll, session } from "@/demo/backend/state";
import { seedProjects } from "@/demo/backend/projects";
import { RequireSession } from "@/components/Session";
import { startDemo } from "@/test/demo-page";
import { InstanceView } from "./Instance";

beforeAll(startDemo);

let root: Root;
let host: HTMLElement;

beforeEach(() => {
  seedAll();
  seedProjects();
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  document.body.innerHTML = "";
});

const wait = () =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 25));
  });

async function until<T>(find: () => T | null | undefined): Promise<T> {
  for (let round = 0; round < 200; round++) {
    const found = find();
    if (found) return found;
    await wait();
  }
  throw new Error("not found");
}

async function show(name: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[`/i/${name}`]}>
          <Routes>
            <Route element={<RequireSession />}>
              <Route path="*" element={<InstanceView name={name} tab="" />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
}

// the header's Restart (its label may keep room for "Restarting…" and "Restarted" beside it)
const restartButton = () =>
  [...host.querySelectorAll<HTMLButtonElement>("button.header-secondary")].find((b) =>
    b.textContent?.trim().startsWith("Restart"),
  );
// a question (the job's own side panel, which opens once a job starts, is a sheet)
const dialog = () => document.querySelector<HTMLElement>('[data-slot="dialog-content"]');
const job = async (name: string) =>
  ((await answer("GET", `/instances/${name}`, new URLSearchParams(), undefined)).body as { data: Instance }).data
    .current_job;
const click = (el: HTMLElement) => act(async () => el.click());

async function firstOnline(stage: "production" | "development") {
  const list = (await answer("GET", "/instances", new URLSearchParams(), undefined)).body as { data: Instance[] };
  return list.data.find((i) => i.stage === stage && i.status === "online" && !i.current_job)!.name;
}

describe("Restart on the instance page", () => {
  it("asks first on a production instance, and restarts only once confirmed", async () => {
    const name = await firstOnline("production");
    await show(name);
    await click(await until(restartButton));
    const asked = await until(dialog);
    expect(asked.textContent?.replace(/[\u2066-\u2069]/g, "")).toContain(`Restart ${name}?`);
    expect(asked.textContent).toContain("This is a production instance");
    await wait();
    expect(await job(name)).toBeFalsy();
    const confirm = [...asked.querySelectorAll<HTMLButtonElement>("button")].find(
      (b) => b.textContent?.trim() === "Restart",
    )!;
    await click(confirm);
    await wait();
    expect(await job(name)).toBeTruthy();
  });

  it("restarts with one press when the setting is off", async () => {
    const role = session.role;
    session.role = "super_admin"; // who may change the panel's settings
    const off = await answer("PATCH", "/settings", new URLSearchParams(), { confirm_production_restart: false });
    expect(off.status).toBe(200);
    try {
      const name = await firstOnline("production");
      await show(name);
      await click(await until(restartButton));
      await wait();
      expect(dialog()).toBeNull();
      expect(await job(name)).toBeTruthy();
    } finally {
      await answer("PATCH", "/settings", new URLSearchParams(), { confirm_production_restart: true });
      session.role = role;
    }
  });

  it("restarts a development instance with one press", async () => {
    const name = await firstOnline("development");
    await show(name);
    await click(await until(restartButton));
    await wait();
    expect(dialog()).toBeNull();
    expect(await job(name)).toBeTruthy();
  });
});
