// The interface layout (src/sudoo/ui_layout.py): rules a super admin sets so menus, list columns, page sections and
// tabs are hidden, renamed or ordered, for everyone or chosen roles. Presentation only: what a role may open is
// still decided by its permissions and checked by the server. These pure functions are the whole logic; the parts
// the app declares are listed in ui-layout-registry.ts, and components/Customise.tsx applies them.

import type { Locale } from "@/i18n";

export type Who = "everyone" | string[];
export type Names = Partial<Record<Locale, string>>;

export interface Rule {
  target: string;
  action: "hide" | "rename" | "order";
  /** hide: none, or false (shown to these roles after all); rename: the names; order: the parts' ids */
  value?: boolean | Names | string[];
  roles: Who;
}

export const EVERYONE = "everyone";

/** Never hidden, never renamed (the server drops such rules too: ui_layout.PROTECTED). */
export const PROTECTED: ReadonlySet<string> = new Set([
  "menu:/login",
  "menu:/setup-second-factor",
  "menu:/change-password",
  "menu:/account",
  "menu:/activity",
  "menu:/customise",
  "menu:/licence",
]);
/** Never hidden (they hold a protected item), renamed and moved freely (ui_layout.UNHIDEABLE). */
export const UNHIDEABLE: ReadonlySet<string> = new Set(["menu-group:operations", "menu-group:administration"]);

export const mayHide = (id: string) => !PROTECTED.has(id) && !UNHIDEABLE.has(id);
export const mayRename = (id: string) => !PROTECTED.has(id);

const mine = (rule: Rule, role: string) => rule.roles !== EVERYONE && rule.roles.includes(role);

/** The rules that apply to `role` ("" for none: only the rules for everyone): for each target and action, the one
 *  naming the role, else the one for everyone. */
export function effective(rules: readonly Rule[], role: string): Rule[] {
  const chosen = new Map<string, Rule>();
  for (const rule of rules) {
    const own = mine(rule, role);
    if (!own && rule.roles !== EVERYONE) continue;
    const key = `${rule.action} ${rule.target}`;
    if (own || chosen.get(key)?.roles === EVERYONE || !chosen.has(key)) chosen.set(key, rule);
  }
  return [...chosen.values()];
}

const find = (rules: readonly Rule[], target: string, action: Rule["action"]) =>
  rules.find((rule) => rule.target === target && rule.action === action);

/** Whether the (effective) rules hide `id`; a protected part never is. */
export function isHidden(rules: readonly Rule[], id: string): boolean {
  if (!mayHide(id)) return false;
  const rule = find(rules, id, "hide");
  return rule !== undefined && rule.value !== false;
}

/** The part's new name in `locale`, if the (effective) rules give one. */
export function renamed(rules: readonly Rule[], id: string, locale: Locale): string | undefined {
  if (!mayRename(id)) return undefined;
  const value = find(rules, id, "rename")?.value as Names | undefined;
  return value?.[locale] || undefined;
}

/** The ids of an area in the order the rules give: those named first, the others after in their own order (so a part
 *  added by an update always shows). */
export function arrange(ids: readonly string[], area: string, rules: readonly Rule[]): string[] {
  const named = (find(rules, area, "order")?.value as string[] | undefined) ?? [];
  const first = named.filter((id) => ids.includes(id));
  return [...first, ...ids.filter((id) => !first.includes(id))];
}

/** The ids shown: arranged, without the hidden ones (except those in `keep`, such as the tab that is open). */
export function shown(ids: readonly string[], area: string, rules: readonly Rule[], keep: readonly string[] = []) {
  return arrange(ids, area, rules).filter((id) => keep.includes(id) || !isHidden(rules, id));
}

/** `ids` with `id` moved `delta` places (stops at the ends). */
export function moved(ids: readonly string[], id: string, delta: number): string[] {
  const from = ids.indexOf(id);
  const to = from + delta;
  if (from < 0 || to < 0 || to >= ids.length) return [...ids];
  const next = ids.filter((item) => item !== id);
  next.splice(to, 0, id);
  return next;
}

/** `ids` with `id` moved to just before `before` (a drop on it). */
export function moveBefore(ids: readonly string[], id: string, before: string): string[] {
  if (id === before || !ids.includes(id) || !ids.includes(before)) return [...ids];
  const next = ids.filter((item) => item !== id);
  next.splice(next.indexOf(before), 0, id);
  return next;
}

// ---------------------------------------------------------------- editing (the draft of Customise mode)

const whoOf = (scope: string): Who => (scope === EVERYONE ? EVERYONE : [scope]);
const sameWho = (rule: Rule, scope: string) =>
  scope === EVERYONE
    ? rule.roles === EVERYONE
    : rule.roles !== EVERYONE && rule.roles.length === 1 && rule.roles[0] === scope;
const without = (rules: readonly Rule[], target: string, action: Rule["action"], scope: string) =>
  rules.filter((rule) => !(rule.target === target && rule.action === action && sameWho(rule, scope)));

/** The rules with `id` hidden or shown for `scope` ("everyone" or one role). For a role, a rule is kept only where
 *  it differs from what everyone gets. */
export function setHidden(rules: readonly Rule[], id: string, hide: boolean, scope: string): Rule[] {
  const rest = without(rules, id, "hide", scope);
  if (scope === EVERYONE) return hide ? [...rest, { target: id, action: "hide", roles: EVERYONE }] : rest;
  if (isHidden(effective(rest, ""), id) === hide) return rest;
  return [...rest, { target: id, action: "hide", ...(hide ? {} : { value: false }), roles: whoOf(scope) }];
}

/** The rules with `id` renamed for `scope`; names left empty fall back to the original (all empty: no rule). */
export function setNames(rules: readonly Rule[], id: string, names: Names | null, scope: string): Rule[] {
  const rest = without(rules, id, "rename", scope);
  const value: Names = {};
  for (const [locale, text] of Object.entries(names ?? {}) as [Locale, string | undefined][]) {
    if (text?.trim()) value[locale] = text.trim();
  }
  return Object.keys(value).length ? [...rest, { target: id, action: "rename", value, roles: whoOf(scope) }] : rest;
}

/** The rules with `area` ordered as `ids` for `scope`; the default order (`defaults`) needs no rule. */
export function setOrder(
  rules: readonly Rule[],
  area: string,
  ids: readonly string[],
  defaults: readonly string[],
  scope: string,
): Rule[] {
  const rest = without(rules, area, "order", scope);
  const same = ids.length === defaults.length && ids.every((id, i) => id === defaults[i]);
  return same ? rest : [...rest, { target: area, action: "order", value: [...ids], roles: whoOf(scope) }];
}

// ---------------------------------------------------------------- list columns

export interface OwnColumns {
  hidden?: string[];
  shown?: string[];
}

/** The columns of list `list` shown, in order: the layout's default ("column:<list>.<id>", "area:column.<list>"),
 *  then the person's own choice (their "columns" preference) on top of it. */
export function columnsShown(
  list: string,
  ids: readonly string[],
  rules: readonly Rule[],
  own: OwnColumns = {},
): string[] {
  const full = (id: string) => `column:${list}.${id}`;
  const arranged = arrange(ids.map(full), `area:column.${list}`, rules).map((id) => id.slice(full("").length));
  return arranged.filter((id) => {
    if (own.shown?.includes(id)) return true;
    if (own.hidden?.includes(id)) return false;
    return !isHidden(rules, full(id));
  });
}

/** The rules about parts and areas this version of the app does not declare (removed by an update, or from another
 *  server's file): ignored, and listed on the Customise page. */
export function unknownRules(rules: readonly Rule[], known: ReadonlySet<string>): Rule[] {
  return rules.filter((rule) => !known.has(rule.target));
}
