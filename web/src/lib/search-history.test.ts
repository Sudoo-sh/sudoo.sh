import { describe, expect, it } from "vitest";
import { addDestination, HISTORY_SECONDS, PANEL_DEFAULTS, readHistory } from "./search-history";

const at = 1_800_000_000;
describe("personal search history", () => {
  it("is on by default and off only when switched off", () => {
    expect(readHistory(undefined, undefined, at)).toEqual({
      available: true,
      enabled: true,
      choice: null,
      entries: [],
    });
    expect(readHistory(null, undefined, at)).toEqual({ available: true, enabled: true, choice: null, entries: [] });
    expect(readHistory({ enabled: false, entries: [] }, undefined, at).enabled).toBe(false);
  });
  it("follows the panel's default until the person chooses", () => {
    const off = { enabled: true, default: false };
    const entries = [{ id: "page:/help", at }];
    expect(readHistory(undefined, off, at)).toEqual({ available: true, enabled: false, choice: null, entries: [] });
    expect(readHistory({ enabled: null, entries }, off, at).entries).toEqual([]);
    expect(readHistory({ enabled: null, entries }, PANEL_DEFAULTS, at)).toEqual({
      available: true,
      enabled: true,
      choice: null,
      entries,
    });
    expect(readHistory({ enabled: true, entries }, off, at)).toEqual({
      available: true,
      enabled: true,
      choice: true,
      entries,
    });
    expect(readHistory({ enabled: false, entries }, PANEL_DEFAULTS, at).enabled).toBe(false);
  });
  it("is hidden and empty for everyone while the panel has it switched off", () => {
    const history = readHistory(
      { enabled: true, entries: [{ id: "page:/help", at }] },
      { enabled: false, default: true },
      at,
    );
    expect(history).toEqual({ available: false, enabled: false, choice: true, entries: [] });
  });
  it("keeps nothing from a value it does not know", () => {
    expect(readHistory("on", undefined, at)).toMatchObject({ enabled: false, entries: [] });
    expect(readHistory({ enabled: "yes", entries: [] }, undefined, at)).toMatchObject({ enabled: false, entries: [] });
  });
  it("only reads enabled, unexpired destinations", () => {
    const entries = [
      { id: "project:olive", at },
      { id: "action:restart:live", at },
      { id: "page:/help", at: at - HISTORY_SECONDS - 1 },
    ];
    expect(readHistory({ enabled: false, entries }, undefined, at).entries).toEqual([]);
    expect(readHistory({ enabled: true, entries }, undefined, at).entries).toEqual([entries[0]]);
  });
  it("deduplicates, caps and never records actions or branch names", () => {
    const old = Array.from({ length: 50 }, (_, i) => ({ id: `project:project-${i}`, at: at - i - 1 }));
    expect(addDestination(old, "branch:olive:customer-email", at)).toBe(old);
    expect(addDestination(old, "action:restart:live", at)).toBe(old);
    const result = addDestination(old, "project:project-25", at);
    expect(result[0]).toEqual({ id: "project:project-25", at });
    expect(result.filter(({ id }) => id === "project:project-25")).toHaveLength(1);
    expect(addDestination(old, "page:/help", at)).toHaveLength(50);
  });
});
