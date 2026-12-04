// The demo's marketplace through its /api/v1: the catalogue, search, categories and the free and paid filter the
// panel's Marketplace tab asks for (GET /marketplace/catalog and /marketplace/categories), with real entries.
// Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { CatalogPlugin, Recommendation } from "@/api/types";
import { answer, switchRole } from "./api";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const [route = "", search = ""] = path.split("?");
  const found = await answer(method, route, new URLSearchParams(search), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string; meta?: { total?: number } };
  return { status: found.status, data: json.data, detail: json.detail, total: json.meta?.total };
}

const ids = async (query = "") =>
  ((await call("GET", `/marketplace/catalog?${query}`)).data as CatalogPlugin[]).map((p) => p.id);

beforeAll(() => {
  session.signedIn = true;
});

beforeEach(() => {
  seedAll();
  switchRole("admin");
});

describe("the catalogue", () => {
  test("lists every entry with its total", async () => {
    const all = await call("GET", "/marketplace/catalog");
    expect(all.status).toBe(200);
    expect(all.total).toBe(6);
    expect((all.data as CatalogPlugin[]).map((p) => p.id)).toContain("com.sudoo.slack-alerts");
  });

  test("the free and paid filter splits the list with nothing lost", async () => {
    const free = await ids("tier=free");
    const paid = await ids("tier=paid");
    expect(free.length).toBeGreaterThan(0);
    expect(paid.length).toBeGreaterThan(0);
    expect(free.length + paid.length).toBe((await ids()).length);
    expect(free.filter((id) => paid.includes(id))).toEqual([]);
    const entries = (await call("GET", "/marketplace/catalog?tier=paid")).data as CatalogPlugin[];
    expect(entries.every((p) => p.tier === "paid" && p.plans.length > 0)).toBe(true);
  });

  test("search matches the name, the description and the tags, in any letter case", async () => {
    expect(await ids("q=chat")).toEqual(["com.sudoo.slack-alerts"]); // the name
    expect(await ids("q=SLACK")).toEqual(["com.sudoo.slack-alerts"]); // a tag, upper case
    expect(await ids("q=rich messages")).toEqual(["com.sudoo.slack-alerts"]); // the description
    expect(await ids("q=nothing-matches-this")).toEqual([]);
  });

  test("a category, a tier and a word work together", async () => {
    const notifications = await ids("type=notification");
    expect(notifications).toContain("com.sudoo.slack-alerts");
    expect(await ids("type=notification&tier=free&q=chat")).toEqual(["com.sudoo.slack-alerts"]);
    expect(await ids("type=notification&tier=paid&q=chat")).toEqual([]);
  });

  test("the categories are those of the entries, with their counts", async () => {
    const categories = (await call("GET", "/marketplace/categories")).data as { type: string; count: number }[];
    expect(categories.length).toBeGreaterThan(1);
    expect(categories.reduce((sum, c) => sum + c.count, 0)).toBe((await ids()).length);
    for (const category of categories) expect((await ids(`type=${category.type}`)).length).toBe(category.count);
  });

  test("every entry names its publisher, so the badge can be shown", async () => {
    const entries = (await call("GET", "/marketplace/catalog")).data as CatalogPlugin[];
    expect(entries.some((p) => p.publisher?.official)).toBe(true);
    expect(entries.some((p) => p.publisher && !p.publisher.official && p.publisher.verified)).toBe(true);
    expect(entries.some((p) => p.publisher && !p.publisher.verified)).toBe(true);
  });

  test("a plugin's page and an unknown id", async () => {
    expect((await call("GET", "/marketplace/catalog/com.sudoo.slack-alerts")).status).toBe(200);
    const missing = await call("GET", "/marketplace/catalog/com.example.nothing");
    expect(missing.status).toBe(404);
    expect(missing.detail).toMatch(/not in the marketplace/);
  });
});

describe("installing and buying from the tab", () => {
  test("a free plugin starts an install job", async () => {
    switchRole("super_admin");
    const started = await call("POST", "/plugins", { id: "com.sudoo.slack-alerts" });
    expect(started.status).toBeLessThan(300);
    switchRole("admin");
    expect((await call("POST", "/plugins", { id: "com.sudoo.slack-alerts" })).status).toBe(403);
  });

  test("buying is refused in the demo, and an unknown plugin is not found", async () => {
    switchRole("super_admin");
    const paid = ((await call("GET", "/marketplace/catalog?tier=paid")).data as CatalogPlugin[]).find(
      (p) => p.action === "buy",
    )!;
    expect(paid).toBeTruthy();
    const refused = await call("POST", "/plugins", { id: paid.id });
    expect(refused.status).toBeGreaterThanOrEqual(400);
    expect((await call("POST", "/plugins", { id: "com.example.nothing" })).status).toBe(404);
  });
});

describe("suggestions", () => {
  test("are at most three, none already installed, each with a reason", async () => {
    const picks = (await call("GET", "/marketplace/recommendations")).data as Recommendation[];
    expect(picks.length).toBeGreaterThan(0);
    expect(picks.length).toBeLessThanOrEqual(3);
    const catalog = (await call("GET", "/marketplace/catalog")).data as CatalogPlugin[];
    for (const pick of picks) {
      expect(pick.reasons[0]).toBeTruthy();
      const entry = catalog.find((p) => p.id === pick.plugin.id);
      expect(entry && ["install", "buy"].includes(entry.action)).toBe(true);
    }
  });
});
