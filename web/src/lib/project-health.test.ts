import { describe, expect, it } from "vitest";
import type { Instance } from "@/api/types";
import { healthOf } from "./project-health";

const instance = (extra: Partial<Instance> = {}) =>
  ({
    name: "p",
    status: "online",
    git: { branch: "main", branch_deleted_on_github: false },
    update_failure: null,
    gateway_error: null,
    drift: null,
    expires_at: null,
    ...extra,
  }) as unknown as Instance;

describe("a project's health dot", () => {
  it("is green while production runs and nothing is found, grey without production", () => {
    expect(healthOf(instance())).toEqual({ level: "green", reasons: ["running"] });
    expect(healthOf(null)).toEqual({ level: "none", reasons: ["noProduction"] });
  });

  it("is amber for a paused, switched off, updating or hand-changed production, or one ending soon", () => {
    expect(healthOf(instance({ status: "paused" })).level).toBe("amber");
    expect(healthOf(instance({ status: "switched_off" })).reasons).toEqual(["off"]);
    expect(healthOf(instance({ status: "busy" })).reasons).toEqual(["updating"]);
    const now = Date.parse("2026-12-01T00:00:00Z");
    expect(healthOf(instance({ expires_at: "2026-12-03T00:00:00Z" }), {}, now).reasons).toEqual(["expiring"]);
    expect(healthOf(instance(), { attention: true }).level).toBe("amber");
  });

  it("is red for a failed update, an unreachable production, a gateway error or a failed deploy, worst first", () => {
    const failed = healthOf(instance({ status: "paused", gateway_error: "502" }));
    expect(failed.level).toBe("red");
    expect(failed.reasons).toEqual(["gatewayError", "paused"]);
    expect(healthOf(instance({ status: "unreachable" })).level).toBe("red");
    expect(healthOf(instance(), { deployFailed: true }).level).toBe("red");
  });
});
