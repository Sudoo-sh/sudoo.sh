import { afterEach, describe, expect, it, vi } from "vitest";
import { CHANGE_MS, isActivity, noteInput, Presence, READ_MS, SLEEP_MS, TICK_MS } from "./presence";

vi.mock("@/i18n", async () => {
  const common = (await import("@/i18n/common")).default;
  return { words: () => common.en, useT: () => common.en };
});

const IDLE = 5 * 60_000;

describe("the activity header", () => {
  it("is on a change made soon after a real input, and on a page read right after one", () => {
    noteInput(1_000_000);
    expect(isActivity("POST", 1_000_000 + CHANGE_MS)).toBe(true);
    expect(isActivity("GET", 1_000_000 + READ_MS)).toBe(true);
  });
  it("is off for a poll or a refetch that runs on a timer, long after any input", () => {
    noteInput(1_000_000);
    expect(isActivity("GET", 1_000_000 + READ_MS + 1)).toBe(false);
    expect(isActivity("POST", 1_000_000 + CHANGE_MS + 1)).toBe(false);
  });
});

describe("the client", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("sends X-Sudoo-Activity only with a request that follows an input", async () => {
    const { api } = await import("@/api/client");
    const fetchMock = vi.fn(
      async () => new Response(JSON.stringify({ data: 1 }), { headers: { "Content-Type": "application/json" } }),
    );
    vi.stubGlobal("fetch", fetchMock);
    noteInput(0); // long ago
    await api.get("/instances");
    noteInput(Date.now());
    await api.post("/tokens", { name: "ci" });
    const headers = fetchMock.mock.calls.map(
      (c) => (c as unknown as [string, RequestInit])[1].headers as Record<string, string>,
    );
    expect(headers[0]!["X-Sudoo-Activity"]).toBeUndefined();
    expect(headers[1]!["X-Sudoo-Activity"]).toBe("1");
  });
});

describe("being away", () => {
  it("counts after the idle limit without input, once until the next input", () => {
    const p = new Presence(() => IDLE, 0);
    let now = 0;
    const tick = () => p.onTick((now += TICK_MS));
    for (let i = 0; i < IDLE / TICK_MS - 1; i++) expect(tick()).toBeNull();
    expect(tick()).toBeNull(); // exactly the limit: not yet
    expect(tick()).toBe("idle");
    expect(tick()).toBeNull(); // told once
    p.onInput(now);
    expect(tick()).toBeNull();
  });

  it("counts a tab hidden longer than the limit, not a short look away", () => {
    const p = new Presence(() => IDLE, 0);
    p.onHidden(1_000);
    expect(p.onVisible(1_000 + 60_000)).toBeNull();
    p.onInput(70_000);
    p.onHidden(80_000);
    expect(p.onVisible(80_000 + IDLE + 1)).toBe("hidden");
  });

  it("counts a sleep: a one-second timer that fires more than a minute late", () => {
    const p = new Presence(() => IDLE, 0);
    expect(p.onTick(TICK_MS)).toBeNull();
    p.onInput(TICK_MS);
    expect(p.onTick(2 * TICK_MS + SLEEP_MS)).toBeNull(); // a minute late exactly: a slow tab, not a sleep
    p.onInput(2 * TICK_MS + SLEEP_MS);
    expect(p.onTick(3 * TICK_MS + 2 * SLEEP_MS + 1)).toBe("sleep");
  });

  it("does not count the time a hidden tab's timer is held back as idle", () => {
    const p = new Presence(() => IDLE, 0);
    p.onHidden(10);
    let now = 0;
    for (let i = 0; i < IDLE / TICK_MS + 5; i++) expect(p.onTick((now += TICK_MS))).toBeNull();
  });
});
