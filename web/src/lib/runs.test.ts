import { describe, expect, it } from "vitest";
import type { Instance, Project } from "@/api/types";
import {
  appNames,
  applicationOf,
  kindOf,
  otherVersion,
  projectKind,
  projectRuns,
  projectVersion,
  runsOdoo,
  versionOf,
} from "./runs";

const odoo = { odoo: { version: "19.0", edition: "enterprise", database: "x" } } as Instance;
const other = {
  odoo: null,
  runtime: { framework: "frappe", name: "ERPNext", version: "16", edition: null, database: null },
  apps: [
    { name: "frappe", url: "https://github.com/frappe/frappe", ref: "v16.68.0", commit: "a" },
    { name: "erpnext", url: "https://github.com/frappe/erpnext", ref: "v16.64.0", commit: "b" },
  ],
} as unknown as Instance;

describe("what an instance runs", () => {
  it("is Odoo with its version and edition", () => {
    expect([runsOdoo(odoo), versionOf(odoo), kindOf(odoo), appNames(odoo)]).toEqual([true, "19.0", "Enterprise", ""]);
  });

  it("is another framework with its version, name and apps", () => {
    expect([runsOdoo(other), versionOf(other), kindOf(other)]).toEqual([false, "16", "ERPNext"]);
    expect(appNames(other)).toBe("frappe, erpnext");
    expect([applicationOf(odoo), applicationOf(other)]).toEqual(["Odoo", "ERPNext"]);
  });

  it("says nothing it does not know", () => {
    const lost = { odoo: null } as Instance;
    expect([versionOf(lost), kindOf(lost), appNames(lost)]).toEqual(["", "", ""]);
  });
});

describe("what a project runs", () => {
  it("is Odoo's version and edition, or the framework's name", () => {
    expect(projectVersion({ odoo: { version: "18.0", edition: "community" } })).toBe("18.0");
    expect(projectKind({ odoo: { version: "18.0", edition: "community" } })).toBe("Community");
    const project = { odoo: null, framework_name: "ERPNext" } as Pick<Project, "odoo" | "framework_name">;
    expect([projectVersion(project), projectKind(project)]).toEqual(["", "ERPNext"]);
  });

  it("is said with its version, which another framework's instances know", () => {
    const own = { odoo: { version: "18.0", edition: "community" }, framework_name: "Odoo" } as const;
    expect([projectRuns(own, odoo), otherVersion(own, odoo)]).toEqual(["Odoo 18.0", ""]);
    const project = { odoo: null, framework_name: "ERPNext" };
    expect([projectRuns(project, other), otherVersion(project, other)]).toEqual(["ERPNext 16", "16"]);
    expect([projectRuns(project, undefined), otherVersion(project, null)]).toEqual(["ERPNext", ""]); // no instance yet
  });
});
