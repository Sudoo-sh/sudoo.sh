// The demo's Open Odoo settings (src/sudoo/instances/open_odoo.py, src/sudoo/layered.py): the Odoo user Open Odoo
// signs in as and what production asks first, on the server (its settings), each project and each branch. A lower
// level wins unless a lock above it asks for more; a weaker value under a lock is refused, a stricter one allowed.

import type { OpenConfirmation, OpenOdooChange, OpenOdooSettings, SettingLevel, Stage } from "@/api/types";
import { CONFIRMATIONS, permitted } from "@/lib/open-odoo";
import { setting } from "./state";
import { iso, Problem } from "./util";

interface Own {
  default_user?: string;
  production_confirmation?: OpenConfirmation;
  production_confirmation_locked?: boolean;
  changed_by?: string;
  changed_at?: number;
}

const own = new Map<string, Own>(); // "<project>" or "<project>\n<branch>"
const keyOf = (project: string, branch?: string) => (branch ? `${project}\n${branch}` : project);

export function seedOpenOdoo() {
  own.clear();
}

interface Resolved {
  value: string;
  source: SettingLevel;
  floor: OpenConfirmation | null;
  locked_by: SettingLevel | null;
  ignored: SettingLevel[];
}

/** layered.resolve: from the server down, a lower value wins unless a lock above allows only stricter ones. */
function resolve(
  levels: [SettingLevel, string | undefined][],
  locks: Partial<Record<SettingLevel, boolean>> = {},
  ordered = false,
): Resolved {
  let value = String(levels[0]![1]);
  let source = levels[0]![0];
  let floor: string | null = null;
  let lockedBy: SettingLevel | null = null;
  const ignored: SettingLevel[] = [];
  const allowed = (v: string) =>
    floor == null || (ordered ? permitted(v as OpenConfirmation, floor as OpenConfirmation) : v === floor);
  levels.forEach(([name, mine], index) => {
    if (index && mine) {
      if (allowed(mine)) [value, source] = [mine, name];
      else ignored.push(name);
    }
    if (locks[name] && (floor == null || (value !== floor && allowed(value)))) [floor, lockedBy] = [value, name];
  });
  return { value, source, floor: floor as OpenConfirmation | null, locked_by: lockedBy, ignored };
}

const server = () => ({
  default_user: String(setting("open_odoo_default_user") ?? "admin"),
  production_confirmation: String(setting("open_production_confirmation") ?? "any_second_factor") as OpenConfirmation,
  production_confirmation_locked: setting("open_production_confirmation_locked") === true,
  confirm_non_production: setting("open_odoo_confirm_non_production") === true,
});

function levels(key: "default_user" | "production_confirmation", project?: string, branch?: string) {
  const found: [SettingLevel, string | undefined][] = [["server", server()[key]]];
  if (project) found.push(["project", own.get(keyOf(project))?.[key]]);
  if (project && branch) found.push(["branch", own.get(keyOf(project, branch))?.[key]]);
  return found;
}
const locks = (project?: string) => ({
  server: server().production_confirmation_locked,
  project: Boolean(project && own.get(keyOf(project))?.production_confirmation_locked),
});
const defaultUser = (project?: string, branch?: string) => resolve(levels("default_user", project, branch));
const confirmation = (project?: string, branch?: string) =>
  resolve(levels("production_confirmation", project, branch), locks(project), true);
/** The bound on a level from the levels above it. */
const bound = (project: string, branch?: string) => (branch ? confirmation(project) : confirmation());

/** What Open Odoo does for an instance of `project`'s `branch` in `stage`. */
export function forInstance(project: string | undefined, branch: string | undefined, stage: Stage) {
  const user = defaultUser(project, branch);
  const production = confirmation(project, branch);
  return {
    default_user: user.value,
    default_user_source: user.source,
    stage,
    confirmation:
      stage === "production" ? production.value : server().confirm_non_production ? "any_second_factor" : "off",
    confirmation_source: stage === "production" ? production.source : "server",
  };
}

export function view(
  project: string,
  branch: string | undefined,
  stage: Stage | undefined,
  can: { change: boolean; production: boolean },
): OpenOdooSettings {
  const mine = own.get(keyOf(project, branch)) ?? {};
  const pc = confirmation(project, branch);
  const limit = bound(project, branch);
  const inherited = branch
    ? { user: defaultUser(project), pc: confirmation(project) }
    : { user: defaultUser(), pc: confirmation() };
  return {
    project,
    ...(branch ? { branch, stage } : {}),
    server: server(),
    own: {
      default_user: mine.default_user ?? null,
      production_confirmation: mine.production_confirmation ?? null,
      ...(branch ? {} : { production_confirmation_locked: Boolean(mine.production_confirmation_locked) }),
    },
    default_user: { value: defaultUser(project, branch).value, source: defaultUser(project, branch).source },
    production_confirmation: {
      value: pc.value as OpenConfirmation,
      source: pc.source,
      ignored: pc.ignored,
      floor: limit.floor,
      locked_by: limit.locked_by,
    },
    inherited: {
      default_user: { value: inherited.user.value, source: inherited.user.source },
      production_confirmation: { value: inherited.pc.value as OpenConfirmation, source: inherited.pc.source },
    },
    order: CONFIRMATIONS,
    can_change: can.change,
    can_change_production: can.change && can.production,
    changed_by: mine.changed_by ?? null,
    changed_at: mine.changed_at ? iso(mine.changed_at) : null,
    links: { self: `/api/v1/projects/${project}${branch ? `/branches/${branch}` : ""}/open-odoo` },
  };
}

/** PUT: check the values, refuse a weaker one under a lock, keep the rest. Returns "key=old->new" for the log. */
export function change(project: string, branch: string | undefined, body: OpenOdooChange, user: string): string {
  const allowed = branch
    ? ["default_user", "production_confirmation"]
    : ["default_user", "production_confirmation", "production_confirmation_locked"];
  const sent = Object.keys(body);
  if (!sent.length || sent.some((k) => !allowed.includes(k)))
    throw new Problem(400, `Send one or more of: ${allowed.join(", ")}.`);
  const next: Own = { ...(own.get(keyOf(project, branch)) ?? {}) };
  const before = { ...next };
  if ("default_user" in body) {
    const login = typeof body.default_user === "string" ? body.default_user.trim() : "";
    if (body.default_user != null && typeof body.default_user !== "string")
      throw new Problem(400, "default_user: the login of an Odoo user (at most 200 characters), or empty.");
    if (login.length > 200 || /[\u0000-\u001f\u007f]/.test(login))
      throw new Problem(400, "default_user: the login of an Odoo user (at most 200 characters), or empty.");
    if (login) next.default_user = login;
    else delete next.default_user;
  }
  if ("production_confirmation" in body) {
    const value = body.production_confirmation;
    if (value != null && !CONFIRMATIONS.includes(value))
      throw new Problem(400, `production_confirmation: ${CONFIRMATIONS.join(", ")}, or null to inherit.`);
    const limit = bound(project, branch);
    if (value && !permitted(value, limit.floor)) {
      const who = limit.locked_by === "server" ? "the server's setting" : "the project";
      throw new Problem(
        400,
        `production_confirmation: ${who} requires at least ${limit.floor} and locks it. Choose it or a stricter value.`,
      );
    }
    if (value) next.production_confirmation = value;
    else delete next.production_confirmation;
  }
  if ("production_confirmation_locked" in body) {
    if (typeof body.production_confirmation_locked !== "boolean")
      throw new Problem(400, "production_confirmation_locked: true or false.");
    if (body.production_confirmation_locked) next.production_confirmation_locked = true;
    else delete next.production_confirmation_locked;
  }
  own.set(keyOf(project, branch), { ...next, changed_by: user, changed_at: Date.now() });
  return sent
    .sort()
    .map((k) => `${k}=${String(before[k as keyof Own] ?? null)}->${String(body[k as keyof OpenOdooChange] ?? null)}`)
    .join(", ");
}
