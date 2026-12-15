// The interface layout in the demo (src/sudoo/web/v1/ui_layout.py): rules kept in the browser for the visit, with
// versions, export and a checked import. Nothing leaves the browser.

import type { Permission } from "@/api/types";
import type { LayoutDocument, LayoutVersion } from "@/api/ui-layout";
import { effective, PROTECTED, UNHIDEABLE, type Rule } from "@/lib/ui-layout";
import { ok, route } from "./api";
import { confirmed } from "./confirm";
import { ME, record, roleInfo, session, setting } from "./state";
import { Problem } from "./util";

const ROLES = ["super_admin", "admin", "maintainer", "developer", "viewer", "member", "client"];
const TARGET = /^[a-z][a-z0-9.-]{0,39}:[A-Za-z0-9/_.-]{0,120}$/;
const UNSAFE = /[<>\u0000-\u001f\u007f]/;
const KIND = "sudoo-ui-layout";

let current: LayoutDocument = { version: 0, updated_by: null, updated_at: null, rules: [] };
let history: (LayoutDocument & { change: string })[] = [];

const enabled = () => setting("ui_customisation") !== false;
const nameMax = () => Number(setting("ui_customisation_name_max") ?? 60);
const maxBytes = () => Number(setting("ui_customisation_max_kb") ?? 64) * 1024;

function need() {
  if (!roleInfo(session.role).permissions.includes("ui.customise" as Permission)) {
    record(ME, "refused: /ui-layout", { ok: false });
    throw new Problem(403, "Your role cannot customise the interface.");
  }
}

function checkRule(given: unknown, n: number): Rule {
  const where = `Rule ${n}`;
  const rule = given as Partial<Rule> & Record<string, unknown>;
  if (typeof rule !== "object" || rule === null || !rule.target || !rule.action || !rule.roles)
    throw new Problem(400, `${where}: a rule is an object with target, action, roles and, for some, value.`);
  if (typeof rule.target !== "string" || !TARGET.test(rule.target))
    throw new Problem(400, `${where}: the target must be a part's id such as menu:/projects.`);
  if (!["hide", "rename", "order"].includes(rule.action))
    throw new Problem(400, `${where}: the action must be one of hide, rename, order.`);
  if (rule.target.startsWith("area:") !== (rule.action === "order"))
    throw new Problem(400, `${where}: only an area (area:...) is ordered, and an area is only ordered.`);
  if (
    rule.roles !== "everyone" &&
    (!Array.isArray(rule.roles) || !rule.roles.length || rule.roles.some((r) => !ROLES.includes(r)))
  )
    throw new Problem(400, `${where}: roles must be "everyone" or a list of roles.`);
  const checked: Rule = { target: rule.target, action: rule.action, roles: rule.roles };
  if (rule.action === "hide" && rule.value === false) checked.value = false;
  if (rule.action === "rename") {
    const names = rule.value as Record<string, unknown>;
    const out: Record<string, string> = {};
    for (const [locale, text] of Object.entries(names ?? {})) {
      if (!["en", "ar"].includes(locale) || typeof text !== "string" || !text.trim())
        throw new Problem(400, `${where}: a new name is an object with en and/or ar.`);
      if (text.trim().length > nameMax())
        throw new Problem(400, `${where}: a new name has at most ${nameMax()} characters.`);
      if (UNSAFE.test(text)) throw new Problem(400, `${where}: a new name is plain text (no < or >).`);
      out[locale] = text.trim();
    }
    if (!Object.keys(out).length) throw new Problem(400, `${where}: a new name is an object with en and/or ar.`);
    checked.value = out;
  }
  if (rule.action === "order") {
    if (!Array.isArray(rule.value) || rule.value.some((id) => typeof id !== "string" || !TARGET.test(id)))
      throw new Problem(400, `${where}: an order is a list of parts' ids.`);
    checked.value = [...new Set(rule.value as string[])];
  }
  return checked;
}

function checkRules(rules: unknown) {
  if (!Array.isArray(rules)) throw new Problem(400, "The rules must be a list.");
  const kept: Rule[] = [];
  const dropped: { rule: Rule; reason: string }[] = [];
  rules.forEach((given, i) => {
    const rule = checkRule(given, i + 1);
    const locked =
      (rule.action !== "order" && PROTECTED.has(rule.target)) ||
      (rule.action === "hide" && UNHIDEABLE.has(rule.target));
    if (locked) dropped.push({ rule, reason: `${rule.target} is protected: it cannot be hidden or renamed.` });
    else kept.push(rule);
  });
  if (JSON.stringify(kept).length > maxBytes())
    throw new Problem(413, `The interface layout may take at most ${setting("ui_customisation_max_kb")} KB.`);
  return { kept, dropped };
}

function keep(rules: Rule[], change: string): LayoutDocument {
  current = { version: current.version + 1, updated_by: ME, updated_at: new Date().toISOString(), rules };
  history = [{ ...current, change }, ...history].slice(0, Number(setting("ui_customisation_versions") ?? 50));
  return current;
}

function meta(dropped?: unknown[]) {
  return {
    protected: [...PROTECTED],
    unhideable: [...UNHIDEABLE],
    actions: ["hide", "rename", "order"],
    roles: ROLES,
    name_max: nameMax(),
    max_bytes: maxBytes(),
    import_confirm: setting("ui_customisation_import_confirm") !== false,
    ...(dropped ? { dropped } : {}),
  };
}

function readImport(document: unknown) {
  const file = document as { kind?: unknown; schema?: unknown; rules?: unknown } | null;
  if (!file || typeof file !== "object" || file.kind !== KIND)
    throw new Problem(400, "This is not an interface layout exported from Sudoo.sh.");
  if (file.schema !== 1)
    throw new Problem(400, `This file's schema (${String(file.schema)}) is not one this panel reads (1).`);
  if (!("rules" in file)) throw new Problem(400, "This file has no rules.");
  return checkRules(file.rules);
}

route("GET", "/ui-layout", () =>
  ok({
    version: current.version,
    rules: enabled() ? effective(current.rules, session.role) : [],
    enabled: enabled(),
  }),
);
route("GET", "/ui-layout/document", () => {
  need();
  return ok(current, meta());
});
route("PUT", "/ui-layout", ({ body }) => {
  need();
  if (body.version !== current.version)
    throw new Problem(409, "Someone changed the layout meanwhile. Reload it and make your changes again.");
  const { kept, dropped } = checkRules(body.rules);
  const saved = keep(kept, "save");
  record(ME, "interface layout saved", { detail: `version ${saved.version}` });
  return ok(saved, meta(dropped));
});
route("DELETE", "/ui-layout", () => {
  need();
  const saved = keep([], "reset");
  record(ME, "interface layout reset", { detail: `version ${saved.version}` });
  return ok(saved, meta());
});
route("GET", "/ui-layout/versions", () => {
  need();
  const listed: LayoutVersion[] = history.map((v) => ({
    version: v.version,
    updated_by: v.updated_by,
    updated_at: v.updated_at,
    change: v.change,
    rules: v.rules.length,
  }));
  return ok(listed);
});
route("POST", "/ui-layout/versions/:n/revert", ({ params }) => {
  need();
  const found = history.find((v) => v.version === Number(params.n));
  if (!found) throw new Problem(404, `Version ${params.n} is not kept any more.`);
  const saved = keep(checkRules(found.rules).kept, `revert:${found.version}`);
  record(ME, "interface layout reverted", { detail: `to version ${found.version}` });
  return ok(saved, meta());
});
route("GET", "/ui-layout/export", () => {
  need();
  record(ME, "interface layout exported", { detail: `version ${current.version}` });
  return { status: 200, body: { kind: KIND, schema: 1, version: current.version, rules: current.rules } };
});
route("POST", "/ui-layout/import", ({ body }) => {
  need();
  const { kept, dropped } = readImport(body.document);
  if (body.dry_run === true) return ok({ rules: kept, dropped });
  if (setting("ui_customisation_import_confirm") !== false) confirmed();
  const saved = keep(kept, "import");
  record(ME, "interface layout imported", { detail: `version ${saved.version}` });
  return ok(saved, meta(dropped));
});

/** Forget the visit's layout (tests). */
export function resetLayout() {
  current = { version: 0, updated_by: null, updated_at: null, rules: [] };
  history = [];
}
