// The rights a project's Access tab lists and how it names them. Run with `npm test`.

import { expect, it } from "vitest";
import words from "@/i18n/teams";
import { hasRight, rightName } from "./project-rights";

const project = (odoo: boolean, repository: boolean) => ({
  odoo: odoo ? { version: "18.0", edition: "community" as const } : null,
  framework_name: odoo ? "Odoo" : "ERPNext",
  capabilities: [],
  repository: repository ? ({ full_name: "a/b" } as never) : null,
});

it("has no right to create a branch without a repository, or for another application", () => {
  expect(hasRight(project(true, true), "branches.create")).toBe(true);
  expect(hasRight(project(true, false), "branches.create")).toBe(false);
  expect(hasRight(project(false, false), "branches.create")).toBe(false);
});

it.each(["en", "ar"] as const)("names what is seen without branches or builds (%s)", (lang) => {
  const t = words[lang].roles;
  const branches = /branch|build|فرع|فروع|البناء/i;
  expect(rightName(project(true, true), "instances.view", t)).toMatch(branches);
  expect(rightName(project(true, false), "instances.view", t)).not.toMatch(branches);
  expect(rightName(project(false, false), "instances.view", t)).not.toMatch(branches);
  // Odoo without a repository is still Odoo
  expect(rightName(project(true, false), "instances.shell", t)).toBe(t.rights["instances.shell"]);
});

it.each([
  [1, "1 right", "صلاحية واحدة"],
  [2, "2 rights", "صلاحيتان"],
  [3, "3 rights", "3 صلاحيات"],
  [11, "11 rights", "11 صلاحية"],
])("counts %i", (n, en, ar) => {
  expect(words.en.people.count(n)).toBe(en);
  expect(words.ar.people.count(n)).toBe(ar);
});
