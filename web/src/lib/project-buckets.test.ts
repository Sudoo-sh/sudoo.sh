import { describe, expect, it } from "vitest";
import { bucketCounts, inBucket } from "./project-buckets";

const row = (state: "live" | "updating" | "failed" | "paused" | "off" | "none", extra: object = {}) => ({
  state,
  project: { attention: [] as string[], last_deploy: null, ...extra } as never,
});

describe("project count tabs", () => {
  it("counts each project in the tabs it belongs to", () => {
    const rows = [
      row("live"),
      row("live", { attention: ["a"] }),
      row("updating"),
      row("failed"),
      row("paused"),
      row("none"),
      row("live", { last_deploy: { status: "failed" } }),
    ];
    expect(bucketCounts(rows)).toEqual({ all: 7, ready: 1, building: 1, attention: 4 });
  });
  it("a live project with a failed newest build is not ready", () => {
    expect(inBucket(row("live", { last_deploy: { status: "failed" } }), "ready")).toBe(false);
  });
  it("a project building a branch counts as building", () => {
    expect(inBucket(row("live", { last_deploy: { status: "building" } }), "building")).toBe(true);
  });
});
