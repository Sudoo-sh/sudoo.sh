// Visual effects in the demo, as on a real panel (src/sudoo/web/v1/visual_effects.py): offered, never on by
// themselves, turned on with one request, and gone when turned off.

import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-22T12:00:00Z"));
});

import type { Session, VisualEffectItem } from "@/api/types";
import { answer, switchRole } from "./api";
import { plugins, seedAll, session } from "./state";
import { inSeason } from "./visual-effects";

const WINTER = "com.sudoo.effects-winter";
const AUTUMN = "com.sudoo.effects-autumn";

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  return { status: found.status, data: ((found.body ?? {}) as { data?: unknown }).data };
}
const items = async () => (await call("GET", "/visual-effects")).data as VisualEffectItem[];
const status = async (id: string) => (await items()).find((item) => item.id === id)?.status;
const showing = async () => ((await call("GET", "/session")).data as Session).visual_effects?.showing?.id ?? null;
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
  for (const id of [WINTER, AUTUMN]) {
    const at = plugins.findIndex((plugin) => plugin.id === id);
    if (at >= 0) plugins.splice(at, 1);
  }
});

describe("visual effects in the demo", () => {
  test("a person's choice not to play with the snow is kept", async () => {
    expect((await call("PUT", "/account/preferences", { visual_effects_play: false })).status).toBe(200);
    expect((await call("GET", "/account/preferences")).data).toMatchObject({ visual_effects_play: false });
    await call("DELETE", "/account/preferences");
  });

  test("are offered and nothing shows", async () => {
    expect((await items()).map((item) => item.status)).toEqual(["available", "available"]);
    expect(await showing()).toBeNull();
    expect((await call("GET", "/visual-effects/current")).status).toBe(404);
  });

  test("one request installs one and turns it on; another turns it off", async () => {
    await turnOn(WINTER);
    expect(await showing()).toBe(WINTER);
    expect((await call("GET", "/visual-effects/current")).data).toMatchObject({ id: WINTER, strength: 100 });
    await call("POST", `/plugins/${WINTER}/disable`);
    expect(await showing()).toBeNull();
    expect(await status(WINTER)).toBe("off");
  });

  test("out of its dates an effect waits, unless it is set to show all year", async () => {
    await turnOn(AUTUMN);
    expect(await status(AUTUMN)).toBe("out_of_season");
    await call("PATCH", `/visual-effects/${AUTUMN}`, { show: "always" });
    expect(await showing()).toBe(AUTUMN);
    await call("PATCH", `/visual-effects/${AUTUMN}`, { show: "dates" });
  });

  test("clients are told of none", async () => {
    await turnOn(WINTER);
    switchRole("client");
    expect(((await call("GET", "/session")).data as Session).visual_effects).toBeNull();
  });

  test("dates may pass the new year", () => {
    const winter = { from: "12-01", to: "02-28" };
    expect(["12-01", "01-15", "02-28"].every((day) => inSeason(winter, day))).toBe(true);
    expect(["11-30", "03-01", "07-10"].some((day) => inSeason(winter, day))).toBe(false);
    expect(inSeason(undefined, "07-10")).toBe(true);
  });
});
