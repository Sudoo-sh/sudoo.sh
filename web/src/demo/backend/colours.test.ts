// Colour plugins in the demo, as on a real panel (src/sudoo/web/v1/colours.py): offered, never on by themselves,
// turned on with one request next to a visual effect, and gone when turned off.

import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-22T12:00:00Z"));
});

import type { ColoursItem, Session } from "@/api/types";
import { answer, switchRole } from "./api";
import { startWithColours } from "./colours";
import { plugins, seedAll, session } from "./state";

const EVENING = "com.sudoo.colours-evening-glow";
const WINTER = "com.sudoo.effects-winter";

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  return { status: found.status, data: ((found.body ?? {}) as { data?: unknown }).data };
}
const current = async () => (await call("GET", "/session")).data as Session;
const item = async () => ((await call("GET", "/colours")).data as ColoursItem[])[0]!;
async function turnOn(id: string) {
  expect((await call("POST", "/plugins", { id, turn_on: true })).status).toBe(202);
  await vi.advanceTimersByTimeAsync(30_000);
}

beforeEach(() => {
  seedAll();
  session.signedIn = true;
  switchRole("super_admin");
});
afterEach(() => {
  for (const id of [EVENING, WINTER]) {
    const at = plugins.findIndex((plugin) => plugin.id === id);
    if (at >= 0) plugins.splice(at, 1);
  }
});

describe("colour plugins in the demo", () => {
  test("are offered, and the panel keeps its own colours", async () => {
    expect(await item()).toMatchObject({ id: EVENING, status: "available", installed: false });
    expect((await current()).colours).toEqual({ showing: null, default: true });
  });

  test("one request installs one and turns it on, next to a visual effect; another turns it off", async () => {
    await turnOn(EVENING);
    await turnOn(WINTER);
    const now = await current();
    expect(now.colours?.showing).toMatchObject({ id: EVENING, dark: 100, light: 100 });
    expect(now.visual_effects?.showing?.id).toBe(WINTER);
    await call("POST", `/plugins/${EVENING}/disable`);
    expect((await current()).colours?.showing).toBeNull();
    expect((await item()).status).toBe("off");
  });

  test("the address of the demo can start with one on, and only with one it has", async () => {
    for (const other of ["", "?colours=", "?colours=../x", "?colours=ocean"]) startWithColours(other);
    expect((await current()).colours?.showing).toBeNull();
    startWithColours("?colours=evening-glow");
    expect((await current()).colours?.showing?.id).toBe(EVENING);
    expect((await item()).status).toBe("showing");
  });

  test("the strengths of the two themes are apart", async () => {
    await turnOn(EVENING);
    await call("PATCH", `/colours/${EVENING}`, { light: 0 });
    expect((await current()).colours?.showing).toMatchObject({ dark: 100, light: 0 });
    await call("PATCH", `/colours/${EVENING}`, { light: 100 });
  });

  test("a person's own choice is kept, and clients are told of none", async () => {
    expect((await call("PUT", "/account/preferences", { colours: "off" })).status).toBe(200);
    expect((await call("GET", "/account/preferences")).data).toMatchObject({ colours: "off" });
    await call("DELETE", "/account/preferences");
    await turnOn(EVENING);
    switchRole("client");
    expect((await current()).colours).toBeNull();
  });
});
