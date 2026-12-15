import { beforeAll, describe, expect, it } from "vitest";
import type { MetricRange, RangeHistory } from "@/api/types";

/** The demo answers the instance chart's longer ranges as the panel does (instances/metrics_history.py): the finest
 *  points kept for the whole range, and ranges beyond METRICS_HISTORY_DAYS unavailable with the reason. */

let answer: typeof import("./api").answer;
let session: typeof import("./state").session;
let seedAll: typeof import("./state").seedAll;

beforeAll(async () => {
  (globalThis as { document?: unknown }).document ??= { cookie: "", documentElement: { lang: "", dir: "" } };
  ({ answer } = await import("./api"));
  ({ session, seedAll } = await import("./state"));
  seedAll();
  session.role = "super_admin";
});

const call = (method: string, path: string, query = "", body?: Record<string, unknown>) =>
  answer(method, path, new URLSearchParams(query), body);
const data = async <T>(method: string, path: string, query = "", body?: Record<string, unknown>) =>
  ((await call(method, path, query, body)).body as { data: T }).data;

describe("demo metrics ranges", () => {
  it("lists every range, those beyond the days kept unavailable with the reason", async () => {
    const ranges = await data<MetricRange[]>("GET", "/metrics/ranges");
    expect(ranges.map((r) => r.range)).toEqual(["1h", "6h", "24h", "2d", "7d", "30d"]);
    expect(ranges.map((r) => r.available)).toEqual([true, true, true, true, true, false]);
    expect(ranges[5]!.reason).toContain("METRICS_HISTORY_DAYS");
    expect(ranges.every((r) => r.kept_days === 7)).toBe(true);
  });

  it("answers a range from the finest points kept for all of it", async () => {
    const six = await data<RangeHistory>("GET", "/instances/acme-retail-main/metrics/history", "range=6h");
    expect(six.available).toBe(true);
    expect(six.step_seconds).toBe(300);
    expect(six.history.t.length).toBeGreaterThan(60);
    expect(six.history.cpu_percent!.some((v) => v != null)).toBe(true);
    const week = await data<RangeHistory>("GET", "/instances/acme-retail-main/metrics/history", "range=7d");
    expect(week.step_seconds).toBe(3600);
  });

  it("follows METRICS_HISTORY_DAYS", async () => {
    await call("PATCH", "/settings", "", { metrics_history_days: 30 });
    try {
      const month = await data<RangeHistory>("GET", "/instances/acme-retail-main/metrics/history", "range=30d");
      expect(month.available).toBe(true);
      await call("PATCH", "/settings", "", { metrics_history_days: 1 });
      const two = await data<RangeHistory>("GET", "/instances/acme-retail-main/metrics/history", "range=2d");
      expect([two.available, two.history.t.length]).toEqual([false, 0]);
      expect(two.reason).toContain("1 day");
    } finally {
      await call("PATCH", "/settings", "", { metrics_history_days: 7 });
    }
  });

  it("refuses a range it does not offer", async () => {
    const refused = await call("GET", "/instances/acme-retail-main/metrics/history", "range=3w");
    expect(refused.status).toBe(400);
  });
});
