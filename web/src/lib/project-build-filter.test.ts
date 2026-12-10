import { describe, expect, it } from "vitest";
import type { Build } from "@/api/types";
import { matchingBuilds } from "./project-build-filter";

function sample(status: Build["status"], subject: string, started_at: string | null = null): Build {
  return { status, started_at, commit: { subject, sha: "12e5d2c", full_sha: "12e5d2c98dfda1a10b" } } as Build;
}

describe("project build filters", () => {
  const good = sample("success", "Shipping fixes");
  const warning = sample("warning", "Printing");
  const failed = sample("failed", "Shipping tests");
  const running = sample("building", "Next build", "2026-12-10T00:00:00Z");
  const queued = sample("building", "Queued");
  const builds = [good, warning, failed, running, queued];

  it("searches by branch, hash or message, ignoring case and extra space", () => {
    expect(matchingBuilds("shop", builds, " SHOP ", "all")).toEqual(builds);
    expect(matchingBuilds("shop", builds, "12E5D2C98", "all")).toEqual(builds);
    expect(matchingBuilds("shop", builds, "shipping", "all")).toEqual([good, failed]);
    expect(matchingBuilds("shop", builds, "missing", "all")).toEqual([]);
  });

  it("combines search with result and distinguishes active from queued builds", () => {
    expect(matchingBuilds("shop", builds, "", "succeeded")).toEqual([good, warning]);
    expect(matchingBuilds("shop", builds, "shipping", "failed")).toEqual([failed]);
    expect(matchingBuilds("shop", builds, "", "running")).toEqual([running]);
  });
});
