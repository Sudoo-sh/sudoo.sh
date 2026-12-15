import { describe, expect, it } from "vitest";
import {
  arrange,
  columnsShown,
  effective,
  isHidden,
  moveBefore,
  moved,
  renamed,
  setHidden,
  setNames,
  setOrder,
  shown,
  unknownRules,
  type Rule,
} from "./ui-layout";

const hide = (target: string, roles: Rule["roles"] = "everyone"): Rule => ({ target, action: "hide", roles });
const rename = (target: string, value: Record<string, string>, roles: Rule["roles"] = "everyone"): Rule => ({
  target,
  action: "rename",
  value,
  roles,
});
const order = (target: string, value: string[], roles: Rule["roles"] = "everyone"): Rule => ({
  target,
  action: "order",
  value,
  roles,
});

describe("which rules apply to a role", () => {
  it("keeps the rules for everyone and those naming the role", () => {
    const rules = [hide("menu:/a"), hide("menu:/b", ["viewer"]), hide("menu:/c", ["admin"])];
    expect(effective(rules, "viewer")).toEqual([hide("menu:/a"), hide("menu:/b", ["viewer"])]);
  });
  it("lets a rule naming the role win over the one for everyone, whatever their order", () => {
    const everyone = rename("menu:/p", { en: "Work" });
    const viewers = rename("menu:/p", { en: "Sites" }, ["viewer"]);
    expect(effective([viewers, everyone], "viewer")).toEqual([viewers]);
    expect(effective([everyone, viewers], "viewer")).toEqual([viewers]);
    expect(effective([everyone, viewers], "admin")).toEqual([everyone]);
  });
  it("keeps the last of two rules for the same part and action", () => {
    const first = rename("menu:/p", { en: "A" });
    const last = rename("menu:/p", { en: "B" });
    expect(effective([first, last], "viewer")).toEqual([last]);
  });
  it("with no role keeps only the rules for everyone (editing for everyone)", () => {
    expect(effective([hide("menu:/a"), hide("menu:/b", ["viewer"])], "")).toEqual([hide("menu:/a")]);
  });
});

describe("hidden and renamed parts", () => {
  it("hides a part with a hide rule", () => {
    expect(isHidden([hide("menu:/a")], "menu:/a")).toBe(true);
    expect(isHidden([hide("menu:/a")], "menu:/b")).toBe(false);
  });
  it("is not hidden by a rule of another kind", () => {
    expect(isHidden([rename("menu:/a", { en: "A" })], "menu:/a")).toBe(false);
  });
  it("shows a part whose rule says false (shown to a role after all)", () => {
    expect(isHidden([{ ...hide("menu:/a"), value: false }], "menu:/a")).toBe(false);
  });
  it("never hides or renames a protected part, whatever a rule says", () => {
    expect(isHidden([hide("menu:/activity")], "menu:/activity")).toBe(false);
    expect(isHidden([hide("menu-group:operations")], "menu-group:operations")).toBe(false);
    expect(renamed([rename("menu:/customise", { en: "X" })], "menu:/customise", "en")).toBeUndefined();
    expect(renamed([rename("menu-group:operations", { en: "Ops" })], "menu-group:operations", "en")).toBe("Ops");
  });
  it.each([
    "menu:/login",
    "menu:/setup-second-factor",
    "menu:/change-password",
    "menu:/account",
    "menu:/activity",
    "menu:/customise",
    "menu:/licence",
  ])("keeps %s (signing in, account security, audit, Customise, licence) shown and named", (id) => {
    expect(isHidden([hide(id)], id)).toBe(false);
    expect(renamed([rename(id, { en: "X" })], id, "en")).toBeUndefined();
  });
  it.each(["menu-group:operations", "menu-group:administration"])("never hides the group %s", (id) => {
    expect(isHidden([hide(id)], id)).toBe(false);
  });
  it("renames in the language shown, else keeps the original name", () => {
    const rules = [rename("menu:/p", { en: "Clients", ar: "العملاء" }), rename("menu:/q", { ar: "طلبات" })];
    expect(renamed(rules, "menu:/p", "ar")).toBe("العملاء");
    expect(renamed(rules, "menu:/q", "en")).toBeUndefined();
  });
});

describe("arranging an area", () => {
  const ids = ["overview:summary", "overview:projects", "overview:attention", "overview:server"];
  it("keeps the default order without a rule", () => expect(arrange(ids, "area:overview", [])).toEqual(ids));
  it("puts the parts named first, in that order, and the others after in their own order", () => {
    const rules = [order("area:overview", ["overview:server", "overview:projects", "overview:gone"])];
    expect(arrange(ids, "area:overview", rules)).toEqual([
      "overview:server",
      "overview:projects",
      "overview:summary",
      "overview:attention",
    ]);
  });
  it("leaves out hidden parts, but keeps those asked for (the tab that is open)", () => {
    const rules = [hide("overview:projects"), hide("overview:server")];
    expect(shown(ids, "area:overview", rules)).toEqual(["overview:summary", "overview:attention"]);
    expect(shown(ids, "area:overview", rules, ["overview:server"])).toEqual([
      "overview:summary",
      "overview:attention",
      "overview:server",
    ]);
  });
});

describe("moving a part", () => {
  const ids = ["a", "b", "c"];
  it("moves one place earlier or later and stops at the ends", () => {
    expect(moved(ids, "b", -1)).toEqual(["b", "a", "c"]);
    expect(moved(ids, "b", 1)).toEqual(["a", "c", "b"]);
    expect(moved(ids, "a", -1)).toEqual(ids);
    expect(moved(ids, "c", 1)).toEqual(ids);
    expect(moved(ids, "x", 1)).toEqual(ids);
  });
  it("moves before another part (dropped on it)", () => {
    expect(moveBefore(ids, "c", "a")).toEqual(["c", "a", "b"]);
    expect(moveBefore(ids, "a", "c")).toEqual(["b", "a", "c"]);
    expect(moveBefore(ids, "a", "a")).toEqual(ids);
    expect(moveBefore(ids, "a", "x")).toEqual(ids);
  });
});

describe("editing the rules", () => {
  it("hides and shows again for everyone", () => {
    const hidden = setHidden([], "menu:/a", true, "everyone");
    expect(hidden).toEqual([hide("menu:/a")]);
    expect(setHidden(hidden, "menu:/a", false, "everyone")).toEqual([]);
  });
  it("hides for one role only, and shows to a role what everyone else has hidden", () => {
    expect(setHidden([], "menu:/a", true, "viewer")).toEqual([hide("menu:/a", ["viewer"])]);
    const shownToAdmins = setHidden([hide("menu:/a")], "menu:/a", false, "admin");
    expect(shownToAdmins).toEqual([hide("menu:/a"), { ...hide("menu:/a", ["admin"]), value: false }]);
    // as everyone already has it: no rule of its own
    expect(setHidden([hide("menu:/a")], "menu:/a", true, "admin")).toEqual([hide("menu:/a")]);
    expect(setHidden(shownToAdmins, "menu:/a", true, "admin")).toEqual([hide("menu:/a")]);
  });
  it("leaves the rules of other roles alone", () => {
    const rules = [hide("menu:/a", ["viewer"]), hide("menu:/a", ["viewer", "admin"])];
    expect(setHidden(rules, "menu:/a", false, "viewer")).toEqual([hide("menu:/a", ["viewer", "admin"])]);
    expect(setHidden([hide("menu:/a", ["admin"])], "menu:/a", true, "viewer")).toEqual([
      hide("menu:/a", ["admin"]),
      hide("menu:/a", ["viewer"]),
    ]);
    expect(setHidden([hide("menu:/a", ["viewer"])], "menu:/a", false, "everyone")).toEqual([
      hide("menu:/a", ["viewer"]),
    ]);
  });
  it("leaves the other rules of the part, and the rules of other parts, alone", () => {
    const rules = [rename("menu:/a", { en: "A" }), hide("menu:/b")];
    expect(setHidden(rules, "menu:/a", false, "everyone")).toEqual(rules);
  });
  it("renames, trims, and goes back to the original with empty names", () => {
    expect(setNames([], "menu:/a", { en: " Work ", ar: "" }, "everyone")).toEqual([rename("menu:/a", { en: "Work" })]);
    expect(setNames([rename("menu:/a", { en: "W" })], "menu:/a", { en: "  " }, "everyone")).toEqual([]);
    expect(setNames([], "menu:/a", { ar: "عمل" }, "viewer")).toEqual([rename("menu:/a", { ar: "عمل" }, ["viewer"])]);
  });
  it("orders an area, and the default order removes the rule", () => {
    expect(setOrder([], "area:x", ["b", "a"], ["a", "b"], "everyone")).toEqual([order("area:x", ["b", "a"])]);
    expect(setOrder([order("area:x", ["b", "a"])], "area:x", ["a", "b"], ["a", "b"], "everyone")).toEqual([]);
    expect(setOrder([], "area:x", ["a"], ["a", "b"], "everyone")).toEqual([order("area:x", ["a"])]);
  });
});

describe("columns of a list", () => {
  const ids = ["status", "address", "deploy", "branches"];
  it("shows every column without rules", () => expect(columnsShown("projects", ids, [])).toEqual(ids));
  it("follows the layout's hidden columns and order", () => {
    const rules = [hide("column:projects.address"), order("area:column.projects", ["column:projects.branches"])];
    expect(columnsShown("projects", ids, rules)).toEqual(["branches", "status", "deploy"]);
  });
  it("lets the person's own choice win: shows what the layout hid, hides what it showed", () => {
    const rules = [hide("column:projects.address")];
    expect(columnsShown("projects", ids, rules, { shown: ["address"], hidden: ["deploy"] })).toEqual([
      "status",
      "address",
      "branches",
    ]);
  });
});

describe("rules for parts this version does not know", () => {
  it("lists them (a part removed by an update), areas and parts alike", () => {
    const known = new Set(["menu:/a", "area:overview"]);
    const rules = [hide("menu:/a"), hide("menu:/gone"), order("area:overview", []), order("area:old", [])];
    expect(unknownRules(rules, known)).toEqual([hide("menu:/gone"), order("area:old", [])]);
  });
});
