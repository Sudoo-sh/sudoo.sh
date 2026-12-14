import { describe, expect, it } from "vitest";
import { deleteMode, withInstancesBody, withInstancesReady, type DeletionPlan } from "./project-delete";

const plan = (over: Partial<DeletionPlan> = {}): DeletionPlan => ({
  instances: [
    { name: "erp-main", stage: "production", branch: "main", production: true, blocked: null },
    { name: "erp-dev", stage: "development", branch: "dev", production: false, blocked: null },
  ],
  with_instances: { enabled: true, allowed: true, role: "admins", refusal: null },
  blockers: [],
  backups: "deletion",
  production_typed: true,
  email_code: false,
  ...over,
});
const input = { name: "ERP", stage: "production", productionTicked: false, code: "" };

describe("project deletion", () => {
  it("offers the usual deletion for an empty project and refuses one with instances unless allowed", () => {
    expect(deleteMode(0, undefined)).toBe("empty");
    expect(deleteMode(0, plan({ instances: [] }))).toBe("empty");
    expect(deleteMode(2, plan())).toBe("with");
    const off = plan({ with_instances: { enabled: false, allowed: false, role: "admins", refusal: "off" } });
    expect(deleteMode(2, off)).toBe("refused");
    expect(deleteMode(2, undefined)).toBe("refused");
  });

  it("needs the exact name and production typed", () => {
    expect(withInstancesReady(plan(), "ERP", input)).toBe(true);
    expect(withInstancesReady(plan(), "ERP", { ...input, name: "erp" })).toBe(false);
    expect(withInstancesReady(plan(), "ERP", { ...input, stage: "prod" })).toBe(false);
    const noProduction = plan({ instances: [plan().instances[1]!] });
    expect(withInstancesReady(noProduction, "ERP", { ...input, stage: "" })).toBe(true);
  });

  it("asks for the tick instead of typing when typing is off for deletions", () => {
    const ticked = plan({ production_typed: false });
    expect(withInstancesReady(ticked, "ERP", { ...input, stage: "" })).toBe(false);
    expect(withInstancesReady(ticked, "ERP", { ...input, stage: "", productionTicked: true })).toBe(true);
    expect(withInstancesBody(ticked, "ERP", { ...input, productionTicked: true })).toEqual({
      with_instances: true,
      confirm: "ERP",
      confirm_production: true,
    });
  });

  it("needs the e-mailed code without a second factor, and stops while something blocks it", () => {
    const coded = plan({ email_code: true });
    expect(withInstancesReady(coded, "ERP", input)).toBe(false);
    expect(withInstancesReady(coded, "ERP", { ...input, code: "123 456" })).toBe(true);
    expect(withInstancesBody(coded, "ERP", { ...input, code: "123 456" })).toEqual({
      with_instances: true,
      confirm: "ERP",
      confirm_stage: "production",
      email_code: "123456",
    });
    expect(withInstancesReady(plan({ blockers: ["erp-dev is busy"] }), "ERP", input)).toBe(false);
  });
});
