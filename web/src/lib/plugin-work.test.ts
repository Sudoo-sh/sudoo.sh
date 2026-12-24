import { describe, expect, it } from "vitest";
import type { CatalogPlugin, InstalledPlugin, Job, Recommendation } from "@/api/types";
import {
  adopted,
  cardState,
  effectNote,
  readyToRestart,
  suggested,
  worthSuggesting,
  type Work,
  type WorkItem,
} from "./plugin-work";

const store = (extra: Partial<CatalogPlugin> = {}) =>
  ({ id: "a.b.c", type: "mailer", action: "install", installed_version: null, ...extra }) as CatalogPlugin;
const own = (extra: Partial<InstalledPlugin> = {}) =>
  ({ id: "a.b.c", status: "active", enabled: true, restart_pending: false, ...extra }) as InstalledPlugin;
const work = (extra: Partial<Work> = {}): Work => ({
  verb: "installed",
  job: "j1",
  restarts: true,
  stage: "running",
  ...extra,
});
const reported = (plugin: string, job: string, kind = "plugin-install"): WorkItem => ({
  plugin,
  restarts: true,
  job: { id: job, kind } as Job,
});

describe("a card's button", () => {
  it.each([
    ["a free plugin installs", store(), undefined, "install"],
    ["an effect is turned on with the same press", store({ type: "effect" }), undefined, "turn_on"],
    ["a paid one is bought", store({ action: "buy" }), undefined, "buy"],
    ["an installed one says so", store({ action: "installed" }), own(), "installed"],
    ["also before the store has heard of it", store(), own(), "installed"],
    ["also while the installed list still loads", store({ installed_version: "1.0.0" }), undefined, "installed"],
    ["an update is offered", store({ action: "update" }), own(), "update"],
    ["changed files are repaired", store({ action: "installed" }), own({ status: "modified" }), "repair"],
    ["an effect that is on can be turned off", store({ type: "effect" }), own(), "turn_off"],
    ["an installed effect that is off can be turned on", store({ type: "effect" }), own({ enabled: false }), "turn_on"],
    ["a plugin waiting for the restart says so", store(), own({ restart_pending: true }), "restarting"],
    ["an announced one only says it comes", store({ action: "coming_soon" }), undefined, "coming_soon"],
    ["one that does not fit this panel says so", store({ action: "incompatible" }), undefined, "incompatible"],
  ])("%s", (_name, plugin, installed, state) => {
    expect(cardState(plugin, installed, undefined)).toBe(state);
  });

  it("shows the work under way before anything else", () => {
    const plugin = store({ action: "installed" });
    expect(cardState(plugin, own(), work())).toBe("working");
    expect(cardState(plugin, own(), work({ stage: "restarting" }))).toBe("restarting");
    expect(cardState(plugin, own(), work({ stage: "done" }))).toBe("done");
    expect(cardState(store(), undefined, work({ stage: "failed" }))).toBe("failed");
  });
});

describe("work the panel reports", () => {
  it("is shown after a reload, with the right words", () => {
    const works = adopted({}, [reported("a.b.c", "j1"), reported("a.b.d", "j2", "plugin-uninstall")], [own()]);
    expect(works["a.b.c"]).toEqual(work({ verb: "updated" }));
    expect(works["a.b.d"]!.verb).toBe("uninstalled");
    expect(adopted({}, [reported("a.b.c", "j1")], [])["a.b.c"]!.verb).toBe("installed");
  });

  it("does not replace what this page started, nor bring back what failed", () => {
    const mine = { "a.b.c": work({ job: null }) };
    expect(adopted(mine, [reported("a.b.c", "j1")], [])).toBe(mine);
    const failed = { "a.b.c": work({ stage: "failed" }) };
    expect(adopted(failed, [reported("a.b.c", "j1")], [])).toBe(failed);
    expect(adopted(failed, [reported("a.b.c", "j2")], [])["a.b.c"]).toEqual(work({ job: "j2" }));
  });

  it("waits for the restart only after the last job", () => {
    expect(readyToRestart({ a: work({ stage: "restarting" }), b: work() })).toBe(false);
    expect(readyToRestart({ a: work({ stage: "restarting" }), b: work({ stage: "failed" }) })).toBe(true);
    expect(readyToRestart({ a: work({ stage: "done" }) })).toBe(false);
  });
});

describe("why an effect that is on is not seen", () => {
  const on = (status: "showing" | "out_of_season" | "not_allowed" | "behind" | "off") => ({ on: true, status });
  it.each([
    [on("showing"), "on", false, null],
    [on("showing"), "on", true, "reduced"],
    [on("showing"), "paused", true, "paused"],
    [on("showing"), "off", false, "off_for_you"],
    [on("out_of_season"), "off", false, "out_of_season"],
    [on("not_allowed"), "on", false, "not_allowed"],
    [on("behind"), "on", false, "behind"],
    [{ on: false, status: "off" as const }, "off", true, null],
    [undefined, "off", true, null],
  ] as const)("%o, the person's choice %s, less motion %s: %s", (item, choice, reduced, note) => {
    expect(effectNote(item, choice, reduced)).toBe(note);
  });
});

describe("the suggestions", () => {
  const pick = (id: string, tier: "free" | "paid" = "free") =>
    ({ plugin: { id, name: id, tier }, score: 1, reasons: [] }) as unknown as Recommendation;
  const listed = (count: number) => Array.from({ length: count }, (_, i) => store({ id: `s${i}` }));

  it("do not repeat a small store's own list", () => {
    expect(worthSuggesting([pick("s0"), pick("elsewhere")], listed(6), [], 6).map((p) => p.plugin.id)).toEqual([
      "elsewhere",
    ]);
    expect(worthSuggesting([pick("s0")], listed(7), [], 6)).toHaveLength(1);
    expect(worthSuggesting([pick("s0")], listed(1), [], 0)).toHaveLength(1); // 0: always
  });

  it("wait for the list, and leave out what is installed", () => {
    expect(worthSuggesting([pick("s0")], undefined, [], 6)).toEqual([]);
    expect(worthSuggesting([pick("s0")], listed(20), [own({ id: "s0" })], 6)).toEqual([]);
  });

  it("take the store's entry when it is listed", () => {
    const entry = store({ id: "s0", action: "update" });
    expect(suggested(pick("s0"), [entry])).toBe(entry);
    expect(suggested(pick("x", "paid"), [entry])).toMatchObject({ id: "x", action: "buy", plans: [] });
  });
});
