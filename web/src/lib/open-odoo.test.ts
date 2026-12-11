import { describe, expect, it } from "vitest";
import { afterRefusal, choices, CONFIRMATIONS, permitted, sourceLine } from "./open-odoo";

/** The fields of an ApiError (api/client.ts) that matter here. */
const refusal = (status: number, code?: string, extra: Record<string, unknown> = {}) => ({ status, code, extra });

describe("production confirmation under a lock", () => {
  it("allows every value without a lock", () => {
    expect(choices(null)).toEqual(CONFIRMATIONS);
    for (const value of CONFIRMATIONS) expect(permitted(value, null)).toBe(true);
  });

  it("allows only the same or a stricter value under a lock", () => {
    expect(choices("any_second_factor")).toEqual(["any_second_factor", "passkey_only"]);
    expect(choices("passkey_only")).toEqual(["passkey_only"]);
    expect(choices("off")).toEqual(CONFIRMATIONS);
    expect(permitted("off", "any_second_factor")).toBe(false);
    expect(permitted("passkey_only", "any_second_factor")).toBe(true);
  });
});

describe("where a value comes from", () => {
  it("names the level's own value", () => {
    expect(sourceLine("project", "project", null)).toBe("setOnProject");
    expect(sourceLine("branch", "branch", "server")).toBe("setOnBranch");
  });

  it("says a lock requires an inherited value", () => {
    expect(sourceLine("server", "project", "server")).toBe("requiredByServer");
    expect(sourceLine("project", "branch", "project")).toBe("requiredByProject");
    expect(sourceLine("server", "branch", "server")).toBe("requiredByServer");
  });

  it("says where an inherited value comes from without a lock", () => {
    expect(sourceLine("server", "project", null)).toBe("fromServer");
    expect(sourceLine("project", "branch", null)).toBe("fromProject");
    expect(sourceLine("server", "branch", "project")).toBe("fromServer");
  });
});

describe("a refused Open Odoo", () => {
  it("opens the user picker when the default user is missing", () => {
    const missing = refusal(409, "default_user_missing", { login: "admin" });
    expect(afterRefusal(missing)).toEqual({ choose: true, login: "admin" });
  });

  it("shows any other refusal", () => {
    expect(afterRefusal(refusal(409))).toEqual({ choose: false });
    expect(afterRefusal(refusal(403, "passkey_required"))).toEqual({ choose: false });
    expect(afterRefusal(null)).toEqual({ choose: false });
    expect(afterRefusal(new Error("x"))).toEqual({ choose: false });
  });
});
