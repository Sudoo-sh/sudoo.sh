import { describe, expect, it } from "vitest";
import type { Instance } from "@/api/types";
import { copySources } from "./copies";

const instance = (name: string, change: object = {}) =>
  ({ name, stage: "production", odoo: null, runtime: { framework: "frappe" }, ...change }) as unknown as Instance;

describe("copySources", () => {
  it("lists the production instances of the framework", () => {
    const all = [
      instance("live"),
      instance("try", { stage: "staging" }),
      instance("sales", { odoo: { version: "19.0" }, runtime: { framework: "odoo" } }),
      instance("other", { runtime: { framework: "else" } }),
      instance("trashed", { expired_at: "2026-12-01T00:00:00Z" }),
      instance("unknown", { runtime: undefined }),
    ];
    expect(copySources(all, "frappe").map((one) => one.name)).toEqual(["live"]);
  });
});
