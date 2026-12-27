// A right click on an instance's name offers exactly what its "..." menu does, for Odoo and for an application built
// from apps (docs/FRAMEWORKS.md), which gets its own actions and none that is only for Odoo. The page runs against the
// demo backend.

// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import type { Instance } from "@/api/types";
import words from "@/i18n/instance";
import { dateTime } from "@/lib/format";
import { instances, seedAll } from "@/demo/backend/state";
import { seedProjects } from "@/demo/backend/projects";
import { RequireSession } from "@/components/Session";
import { startDemo } from "@/test/demo-page";
import { InstanceView } from "./Instance";

/** What the panel answers about the instance shown, over what the demo has. */
let offered = true;
let shown: { name: string; more: Record<string, unknown>; permissions: string[] };

beforeAll(() => {
  startDemo();
  vi.stubGlobal(
    "ResizeObserver", // what places a menu asks for it, and jsdom has none
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  const demo = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const reply = await demo(input, init);
    const path = new URL(String(input), "http://panel.test/").pathname;
    if (path === "/api/v1/frameworks") return Response.json({ data: [{ id: "frappe", name: "ERPNext", offered }] });
    if (path !== `/api/v1/instances/${shown.name}` || !reply.ok) return reply;
    const body = await reply.json();
    return Response.json({
      ...body,
      data: { ...body.data, ...shown.more },
      meta: { ...body.meta, permissions: shown.permissions },
    });
  });
});

let root: Root;
let host: HTMLElement;

beforeEach(() => {
  offered = true;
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

/** Long enough for what the page still asks for: the person's rights here, the engines offered. */
async function settle() {
  for (let round = 0; round < 8; round++) await wait();
}

async function until<T>(what: string, find: () => T | null | undefined): Promise<T> {
  for (let round = 0; round < 60; round++) {
    const found = find();
    if (found) return found;
    await wait();
  }
  throw new Error(`not there: ${what}`);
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

const t = words.en.head;
const ODOO_ONLY = [
  t.updateSubmodules,
  t.installModules,
  t.upgradeModules,
  t.connectRepository,
  t.switchBranch,
  t.updateImages,
];

const EVERYTHING = ["view", "logs", "update", "operate", "create", "restore", "delete", "move", "connect"].map(
  (what) => `instances.${what}`,
);

/** The first instance of `stage` that runs, as one of ERPNext when `erpnext`. */
function choose(stage: Instance["stage"], erpnext: boolean, permissions = EVERYTHING): string {
  const found = [...instances.values()].find((i) => i.stage === stage && i.status === "online" && !i.current_job)!;
  const more = {
    odoo: null,
    runtime: { framework: "frappe", name: "ERPNext", version: "16", edition: null, database: null },
    apps: [{ name: "frappe" }, { name: "erpnext" }],
    project: null,
    source: "plain",
    git: { ...found.git, repository: null, branch: null, commit: null },
  };
  shown = { name: found.name, more: erpnext ? more : {}, permissions };
  return found.name;
}

const items = () =>
  [...document.querySelectorAll<HTMLElement>('[role="menu"] [role="menuitem"]')].map((item) => ({
    text: item.textContent?.trim(),
    disabled: item.hasAttribute("data-disabled"),
    danger: item.dataset.variant,
    narrow: item.classList.contains("header-secondary-item"),
  }));

const rightClick = (on: Element) => fireEvent.contextMenu(on, { button: 2, clientX: 40, clientY: 60 });
const name = () => until("the instance's name", () => host.querySelector("h1 bdi"));
const moreButton = () => host.querySelector(`button[aria-label="${t.moreActions}"]`);

/** What the "..." menu has, and what a right click on the instance's name has. */
async function both() {
  const title = await name();
  await settle();
  // the menu opens on a press, not on the click after it
  fireEvent.pointerDown(await until("the ... button", moreButton), { button: 0, ctrlKey: false });
  await until("the ... menu", () => items().length);
  const dots = items();
  fireEvent.keyDown(document.querySelector('[role="menu"]')!, { key: "Escape" });
  await until("the ... menu closed", () => !items().length);
  expect(rightClick(title)).toBe(false); // the browser's own menu stays away
  await until("the right-click menu", () => items().length);
  return { dots, right: items() };
}

describe("a right click on an instance's name", () => {
  it.each(["production", "development"] as const)(
    "offers what the menu of an ERPNext instance does: %s",
    async (stage) => {
      await show(choose(stage, true));
      const { dots, right } = await both();
      expect(right).toEqual(dots);
      const offered = right.map((item) => item.text);
      expect(offered).toContain(t.changeRelease);
      expect(offered.includes(t.safeCopy)).toBe(stage === "production"); // only production is copied
      expect(offered).toEqual(expect.arrayContaining([t.pause, t.switchOff, t.delete]));
      expect(offered.filter((text) => ODOO_ONLY.includes(text!) || /odoo/i.test(text!))).toEqual([]);
    },
  );

  it("goes on without a copy while no new ERPNext instances are offered", async () => {
    offered = false;
    await show(choose("production", true));
    const { dots, right } = await both();
    expect(right).toEqual(dots);
    const has = right.map((item) => item.text);
    expect(has).not.toContain(t.safeCopy);
    expect(has).toEqual(expect.arrayContaining([t.changeRelease, t.pause, t.switchOff, t.delete]));
  });

  it("offers what the menu of an Odoo instance does, and nothing of the others", async () => {
    await show(choose("production", false));
    const { dots, right } = await both();
    expect(right).toEqual(dots);
    const offered = right.map((item) => item.text);
    expect(offered).toEqual(expect.arrayContaining([t.installModules, t.upgradeModules, t.updateImages]));
    expect(offered).not.toContain(t.changeRelease);
    expect(offered).not.toContain(t.safeCopy);
  });

  it("chooses the same: another release opens its window", async () => {
    await show(choose("development", true));
    const { right } = await both();
    expect(right.length).toBeGreaterThan(0);
    const item = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
      (each) => each.textContent?.trim() === t.changeRelease,
    )!;
    fireEvent.click(item);
    const asked = await until("the window", () => document.querySelector('[data-slot="dialog-content"]'));
    expect(asked.textContent).toContain(t.changeRelease);
  });

  it("names what is deleted and restarted, not Odoo", async () => {
    await show(choose("production", true));
    await both();
    fireEvent.click(
      [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find((i) => i.textContent?.trim() === t.delete)!,
    );
    const asked = await until("the window", () => document.querySelector('[data-slot="dialog-content"]'));
    expect(asked.textContent).toContain("ERPNext, its database and its files are removed.");
    for (const language of [words.en, words.ar])
      for (const text of [language.stop.restartText("ERPNext"), language.remove.removed("ERPNext")]) {
        expect(text).toContain("ERPNext");
        expect(text).not.toMatch(/odoo|أودو/i);
      }
  });

  it("stays the browser's for a person without actions", async () => {
    await show(choose("development", true, ["instances.view"]));
    const title = await name();
    await settle();
    expect(rightClick(title)).toBe(true);
    expect(moreButton()).toBeNull();
  });
});

describe("an Odoo instance whose copied data is not finished", () => {
  const u = words.en.unfinishedCopy;
  const unfinished = (can_rebuild: boolean, permissions = EVERYTHING) => {
    const name = choose("staging", false, permissions);
    shown.more = { status: "stopped", unfinished_copy: { can_rebuild, last_state_at: null } };
    return name;
  };
  const button = (text: string) =>
    [...host.querySelectorAll<HTMLButtonElement>("button")].find((one) => one.textContent?.trim() === text);
  const away = () => {
    act(() => root.unmount());
    host.remove();
    document.body.innerHTML = "";
  };

  it("says why it is off and what finishes it, for staging and for the others", async () => {
    await show(unfinished(true));
    await until("the banner", () => host.textContent?.includes(u.title));
    expect(host.textContent).toContain(u.finishStaging);
    expect(button(u.backups)).toBeTruthy();
    expect(button(t.start)?.disabled).toBe(true);
    await act(async () => fireEvent.click(button(u.rebuild)!));
    const asked = await until("the question", () => document.querySelector('[role="dialog"]'));
    expect(asked.textContent).toContain(shown.name);
    away();
    await show(unfinished(false));
    await until("the banner", () => host.textContent?.includes(u.finish));
    expect(button(u.rebuild)).toBeUndefined();
    expect(host.textContent).not.toContain(words.en.refresh.unfinishedTitle);
  });

  it("offers nothing the reader may not do", async () => {
    await show(unfinished(true, ["instances.view"]));
    await until("the banner", () => host.textContent?.includes(u.title));
    expect(button(u.rebuild) ?? button(u.backups)).toBeUndefined();
  });

  it("shows nothing on a finished one", async () => {
    await show(choose("staging", false));
    await settle();
    expect(host.textContent).not.toContain(u.title);
  });

  it("is deleted without a backup, and the question says so without naming production", async () => {
    await show(unfinished(true));
    await settle();
    rightClick(await name());
    const item = await until("Delete", () =>
      [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
        (one) => one.textContent?.trim() === t.delete,
      ),
    );
    await act(async () => fireEvent.click(item));
    const asked = await until("the question", () => document.querySelector('[role="dialog"]'));
    expect(asked.textContent).toContain(words.en.remove.unfinishedData.trim());
    expect(asked.textContent).not.toContain("copy of production");
  });
});

describe("a safe copy of production", () => {
  const copy = (unfinished: boolean, permissions = EVERYTHING) => {
    const name = choose("staging", true, permissions);
    shown.more = { ...shown.more, safe_copy: { refreshed_at: null, unfinished, keeps_state: true } };
    if (unfinished) shown.more = { ...shown.more, status: "stopped" };
    return name;
  };
  const menu = async () => {
    rightClick(await name());
    await until("the menu", () => document.querySelector('[role="menu"]'));
    return items().map((item) => item.text);
  };

  it("can be refreshed from production, after a question that says what stays and what goes", async () => {
    await show(copy(false));
    await settle();
    expect(await menu()).toContain(t.refreshCopy);
    const item = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
      (one) => one.textContent?.trim() === t.refreshCopy,
    )!;
    await act(async () => fireEvent.click(item));
    const dialog = await until("the question", () => document.querySelector('[role="dialog"]'));
    expect(dialog.textContent).toContain(words.en.refresh.text);
    expect(dialog.textContent).toContain(words.en.refresh.kept);
    expect(host.textContent).not.toContain(words.en.refresh.unfinishedTitle);
  });

  it("is not offered without the right, nor on another instance", async () => {
    await show(copy(false, ["instances.view", "instances.update", "instances.operate"]));
    await settle();
    expect(await menu()).not.toContain(t.refreshCopy);
    act(() => root.unmount());
    host.remove();
    document.body.innerHTML = "";
    await show(choose("staging", true));
    await settle();
    expect(await menu()).not.toContain(t.refreshCopy);
  });

  it("is deleted without a backup while it is unfinished, and the question says so", async () => {
    for (const [unfinished, last] of [
      [true, null],
      [true, "2026-12-20T10:00:00Z"],
      [false, null],
    ] as const) {
      const name = copy(unfinished);
      shown.more = {
        ...shown.more,
        safe_copy: { refreshed_at: null, unfinished, keeps_state: true, last_state_at: last },
      };
      await show(name);
      await settle();
      const offered = await menu();
      const remove = offered.find((text) => text === t.delete)!;
      const item = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
        (one) => one.textContent?.trim() === remove,
      )!;
      await act(async () => fireEvent.click(item));
      const dialog = await until("the question", () => document.querySelector('[role="dialog"]'));
      expect(dialog.textContent!.includes(words.en.remove.unfinished)).toBe(unfinished);
      expect(dialog.textContent!.includes(words.en.remove.noLastState)).toBe(unfinished && !last);
      expect(dialog.textContent!.includes(words.en.remove.lastStateKept(dateTime(last)))).toBe(!!last);
      expect(dialog.textContent!.includes(words.en.remove.backupFirst)).toBe(!unfinished);
      expect(dialog.textContent!.includes(words.en.remove.withoutBackup)).toBe(!unfinished);
      expect(dialog.textContent!.includes(words.en.remove.withoutLastState)).toBe(!!last);
      act(() => root.unmount());
      host.remove();
      document.body.innerHTML = "";
    }
  });

  it("says so of an import that was not finished, which is no copy of production", async () => {
    const name = copy(false);
    shown.more = {
      ...shown.more,
      safe_copy: null,
      import_unfinished: true,
      import_last_state_at: "2026-12-20T10:00:00Z",
    };
    await show(name);
    await settle();
    await menu();
    const item = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(
      (one) => one.textContent?.trim() === t.delete,
    )!;
    await act(async () => fireEvent.click(item));
    const said = (await until("the question", () => document.querySelector('[role="dialog"]'))).textContent!;
    expect(said).toContain(words.en.remove.importUnfinished);
    expect(said).toContain(words.en.remove.lastStateKept(dateTime("2026-12-20T10:00:00Z")));
    expect(said).toContain(words.en.remove.withoutLastState);
    expect(said).not.toContain("copy of production");
  });

  it("says that it stays off while it is unfinished", async () => {
    await show(copy(true));
    await settle();
    expect(host.textContent).toContain(words.en.refresh.unfinishedTitle);
    // the server refuses both, so they are not offered
    const buttons = [...host.querySelectorAll<HTMLButtonElement>("button")];
    for (const label of [t.start, t.getLatest])
      expect(buttons.find((one) => one.textContent?.includes(label))?.disabled, label).toBe(true);
  });
});
