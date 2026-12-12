import { describe, expect, it } from "vitest";
import { addDestination, HISTORY_SECONDS, readHistory } from "./search-history";

const at = 1_800_000_000;
describe("personal search history", () => {
  it("is on by default and off only when switched off", () => {
    expect(readHistory(undefined, at)).toEqual({ enabled: true, entries: [] });
    expect(readHistory(null, at)).toEqual({ enabled: true, entries: [] });
    expect(readHistory({ enabled: false, entries: [] }, at).enabled).toBe(false);
  });
  it("only reads enabled, unexpired destinations", () => {
    const entries = [
      { id: "project:olive", at },
      { id: "action:restart:live", at },
      { id: "page:/help", at: at - HISTORY_SECONDS - 1 },
    ];
    expect(readHistory({ enabled: false, entries }, at).entries).toEqual([]);
    expect(readHistory({ enabled: true, entries }, at).entries).toEqual([entries[0]]);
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
