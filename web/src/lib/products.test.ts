// The Products and Starter data pages' own computations (lib/products.ts). Run with `npm test`.

import { describe, expect, test } from "vitest";
import type { Product } from "@/api/products";
import {
  branchFor,
  changeOf,
  draftOf,
  kindOf,
  problemsAt,
  starterBody,
  starterDraftOf,
  textOf,
  valueOf,
} from "./products";

const PRODUCT: Product = {
  id: "crm-plus",
  name: "CRM Plus",
  name_ar: "",
  description: "Better CRM",
  summary_ar: "",
  long_description: "",
  long_description_ar: "",
  author: { name: "Acme" },
  category: "crm",
  tags: [],
  licence: "LGPL-3",
  depends: {},
  starter_data: [],
  banner: "",
  screenshots: [],
  from_manifest: false,
  overrides: [],
  checks: {},
  checked: "unchecked",
  status: "active",
  sales_status: "not_for_sale",
  pricing: null,
  history: [],
  read_at: null,
  used_by: [],
  logo: "",
  repository: { full_name: "acme/crm-plus", url: "https://github.com/acme/crm-plus" },
  path: "addons",
  modules: ["crm_plus", "crm_plus_reports"],
  versions: ["19.0", "20.0"],
  branches: { "19.0": "19.0", "20.0": "odoo-20" },
  own_branches: { "20.0": "odoo-20" },
  way: "linked",
  scope: { stages: ["staging"], branches: ["release/*"] },
  revision: 4,
  created_at: null,
  created_by: null,
  changed_at: null,
  changed_by: null,
};

describe("products", () => {
  test("a version maps to the repository's branch by the pattern", () => {
    expect(branchFor("{version}", "19.0")).toBe("19.0");
    expect(branchFor("odoo-{major}", "20.0")).toBe("odoo-20");
    expect(branchFor("v{major}/{version}", "saas-18.2")).toBe("v18/saas-18.2");
  });

  test("a new product sends everything, with the newest version offered first", () => {
    const draft = draftOf(null, { way: "submodule", versions: ["18.0", "19.0"] });
    expect(draft.versions).toEqual(["19.0"]);
    expect(draft.way).toBe("submodule");
    const body = changeOf(
      {
        ...draft,
        name: " Fleet ",
        repository: "acme/fleet",
        modules: ["fleet_a", "fleet_b", "fleet_c"],
        patterns: ["main", "release/*"],
      },
      null,
    );
    expect(body).toMatchObject({
      name: "Fleet",
      modules: ["fleet_a", "fleet_b", "fleet_c"],
      versions: ["19.0"],
      branches: {},
      scope: { stages: [], branches: ["main", "release/*"] },
    });
    expect(body.revision).toBeUndefined();
  });

  test("a change sends only what changed, and the revision it was made from", () => {
    const draft = draftOf(PRODUCT, { way: "linked", versions: [] });
    expect(draft.modules).toEqual(["crm_plus", "crm_plus_reports"]);
    expect(draft.branches).toEqual({ "20.0": "odoo-20" });
    expect(changeOf(draft, PRODUCT)).toEqual({ revision: 4 });
    expect(changeOf({ ...draft, description: "Even better" }, PRODUCT)).toEqual({
      revision: 4,
      description: "Even better",
    });
    // dropping a version also drops its own branch
    expect(changeOf({ ...draft, versions: ["19.0"] }, PRODUCT)).toEqual({
      revision: 4,
      versions: ["19.0"],
      branches: {},
    });
  });
});

describe("starter data values", () => {
  test("each kind reads back what it shows", () => {
    for (const value of ["Acme", 45, true, null, { ref: "acme" }, { xmlid: "base.sa" }] as const) {
      const kind = kindOf(value);
      expect(valueOf(kind, textOf(value))).toEqual(value);
    }
    expect(kindOf({ ref: "x" })).toBe("ref");
    expect(kindOf({ xmlid: "base.sa" })).toBe("xmlid");
  });

  test("a number that is not one stays text, for the server to point out", () => {
    expect(valueOf("number", "12.5")).toBe(12.5);
    expect(valueOf("number", "twelve")).toBe("twelve");
    expect(valueOf("number", "")).toBe("");
    expect(valueOf("bool", "false")).toBe(false);
  });

  test("the body leaves out empty company parts and empty keys", () => {
    const draft = starterDraftOf(null);
    const body = starterBody({
      ...draft,
      name: " Demo ",
      company: { name: "Acme", country: "", currency: " " },
      records: [{ model: " res.partner ", key: " ", values: { name: "A" } }],
    });
    expect(body.name).toBe("Demo");
    expect(body.company).toEqual({ name: "Acme" });
    expect(body.records).toEqual([{ model: "res.partner", values: { name: "A" } }]);
  });

  test("a draft keeps today's content and edition, and a modules-only body has no records", () => {
    const draft = starterDraftOf(null);
    expect([draft.content, draft.edition]).toEqual(["records_and_modules", ""]);
    const body = starterBody({
      ...draft,
      name: "Apps",
      content: "modules_only",
      modules: ["crm"],
      records: [{ model: "res.partner", values: { name: "A" } }],
    });
    expect(body.records).toEqual([]);
    expect(body.content).toBe("modules_only");
  });

  test("problems are found by where they are", () => {
    const problems = [
      { where: "records[2].values.name", message: "a" },
      { where: "records[12].model", message: "b" },
      { where: "name", message: "c" },
    ];
    expect(problemsAt(problems, "records[2]").map((p) => p.message)).toEqual(["a"]);
    expect(problemsAt(problems, "name").map((p) => p.message)).toEqual(["c"]);
  });
});
