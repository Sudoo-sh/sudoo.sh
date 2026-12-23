// The demo's two display settings, through its own /api/v1 as the web app calls them: the Overview's recent activity
// (none while OVERVIEW_RECENT_ACTIVITY is off, the default) and the session's text_selection (PANEL_TEXT_SELECTION).
// Run with `npm test`.

import { afterAll, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { answer } from "./api";
import { seedAll, session } from "./state";

// the little of a browser the demo's backend reads while it loads (the language of a signed-out visitor)
vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; detail?: string };

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

const activity = async () =>
  (await call("GET", "/overview/activity")).body.data as { enabled: boolean; entries: { ts: number }[] };
const textSelection = async () =>
  ((await call("GET", "/session")).body.data as { text_selection: boolean }).text_selection;

// changing a setting is the super admin's (the demo's default administrator may not: settings.manage)
const role = session.role;
beforeAll(() => {
  session.signedIn = true;
  session.role = "super_admin";
});

afterAll(() => {
  session.role = role;
});

beforeEach(() => {
  seedAll();
});

describe("the display settings", () => {
  test("both are off by default", async () => {
    expect(await textSelection()).toBe(false);
    expect(await activity()).toEqual({ enabled: false, entries: [] });
  });

  test("recent activity sends the last ten entries, newest first, once it is on", async () => {
    expect((await call("PATCH", "/settings", { overview_recent_activity: true })).status).toBe(200);
    const shown = await activity();
    expect(shown.enabled).toBe(true);
    expect(shown.entries.length).toBeGreaterThan(0);
    expect(shown.entries.length).toBeLessThanOrEqual(10);
    const stamps = shown.entries.map((e) => e.ts);
    expect(stamps).toEqual([...stamps].sort((a, b) => b - a));
    expect((await call("PATCH", "/settings", { overview_recent_activity: null })).status).toBe(200);
    expect(await activity()).toEqual({ enabled: false, entries: [] });
  });

  test("the audit log is the same whether recent activity is on or off", async () => {
    const before = (await call("GET", "/audit")).body.data as unknown[];
    await call("PATCH", "/settings", { overview_recent_activity: true });
    expect(((await call("GET", "/audit")).body.data as unknown[]).length).toBe(before.length);
  });

  test("the session says whether page text may be selected", async () => {
    await call("PATCH", "/settings", { panel_text_selection: true });
    expect(await textSelection()).toBe(true);
    await call("PATCH", "/settings", { panel_text_selection: null });
    expect(await textSelection()).toBe(false);
  });
});

describe("the right-click menu", () => {
  const menu = async () => ((await call("GET", "/session")).body.data as { context_menu: boolean }).context_menu;

  test("is on until an administrator turns it off", async () => {
    expect(await menu()).toBe(true);
    await call("PATCH", "/settings", { panel_context_menu: false });
    expect(await menu()).toBe(false);
    await call("PATCH", "/settings", { panel_context_menu: null });
    expect(await menu()).toBe(true);
  });
});

describe("the interface effects", () => {
  const effects = async () => ((await call("GET", "/session")).body.data as { effects: { on: boolean } }).effects;

  test("are on by default", async () => {
    expect(await effects()).toEqual({ on: true });
  });

  test("can be turned off, and on again", async () => {
    await call("PATCH", "/settings", { panel_effects: false });
    expect(await effects()).toEqual({ on: false });
    await call("PATCH", "/settings", { panel_effects: null });
    expect(await effects()).toEqual({ on: true });
  });
});
