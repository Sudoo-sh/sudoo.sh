// The demo's /api/v1: a router over method and path that answers like the real backend (src/sudoo/web/v1): the
// same envelopes ({"data", "meta"}), 202 + the job for background work, 204 for deletions, RFC 9457 problem details
// for errors, and the same permission checks per role. It changes the in-memory state and starts simulated jobs.

import { SITE_PARTS, sitePart, type SitePart } from "@/lib/site-files";
import { chosePicture, detailsOf, droppedPicture, pictureOf } from "./people-art";
import type {
  AccessLevel,
  Account,
  AccountRequest,
  Alert,
  Backup,
  BranchCreateAccess,
  BuildFixOffer,
  CatalogPlugin,
  GitHubRepository,
  HistoryEntry,
  Instance,
  Invitation,
  Job,
  Permission,
  ProjectCode,
  ProjectOptions,
  Session,
  Stage,
  Upgrade,
  UpgradeMethod,
  UpgradeRehearsal,
  UpgradeReport,
  User,
} from "@/api/types";
import { browserLocale, getLocale, isLocale, storedLocale, type Locale } from "@/i18n";
import { cleanName, friendlyName, hasHiddenCharacters, normalName } from "@/lib/naming";
import { applicationOf, runsOdoo, versionOf } from "@/lib/runs";
import { publish } from "./bus";
import { docPage, DOCS } from "./docs";
import { addDomain, checkName, checkNow, domainsOf, findDomain, makePrimary, removeDomain } from "./domains";
import { announce, full, reference, startJob } from "./jobs";
import { deployStatus, restartReason, SEAMLESS_SECONDS, SEAMLESS_STEPS, seamlessFor, seamlessHooks } from "./seamless";
import {
  APPLY_SECONDS,
  APPLY_STEPS,
  applyHooks,
  forget,
  pendingOf,
  REHEARSAL_SECONDS,
  REHEARSAL_STEPS,
  rehearsalHooks,
  schedule,
  upgradeFor,
  upgradeStatus,
} from "./seamless-upgrade";
import { NEWER } from "./odoo-updates";
import {
  capacity,
  currentMetrics,
  history,
  isRange,
  listed,
  mayShowFigures,
  metricRanges,
  newProfile,
  rangeHistory,
  setFiguresRule,
} from "./metrics";
import {
  applied,
  cleanLimits,
  creationRefusal,
  markPending,
  planFor,
  resourcesOf,
  rightSizeOf,
  setOwn,
  stageDefaults as stageLimits,
  warningsOf,
} from "./resources";
import * as sizing from "./project-resources";
import * as promotion from "./promotion";
import * as flows from "./branch-flows";
import * as mail from "./mail";
import * as caught from "./caught-mail";
import * as askAi from "./ask-ai";
import * as appBranches from "./app-branches";
import * as erpnext from "./erpnext";
import * as centre from "./notifications";
import * as offsite from "./offsite";
import * as statusPages from "./status";
import * as accessRules from "./access-rules";
import * as productionMail from "./production-mail";
import * as guard from "./repo-guard";
import { projectHealth } from "./health";
import { branchBuilds, branchHistory, findEntry, recordStageChange } from "./builds";
import {
  branchOptions,
  changeBranchOptions,
  clean as cleanOption,
  problem as optionsProblem,
  statusesAvailable,
} from "./build-options";
import {
  branchList,
  membersOf,
  productionInstance,
  pins,
  plainProject,
  projectResource,
  projects,
  stageOf,
  type DemoProject,
} from "./projects";
import {
  CLIENT_ME,
  described,
  EDITABLE_LEVELS,
  elevations,
  levelIn,
  LEVELS,
  matrixOf,
  mayUnlock,
  needIn,
  openAccess,
  permissionsIn,
  PROJECT_RIGHTS,
  ROLE_DEFAULTS,
  seesProject,
  setLocks,
  STAGE_RIGHTS,
  STAGES,
  teamResource,
  teams,
  type DemoAccess,
  type Scope,
} from "./access";
import { acceptLicence, LICENCE, licencePending, licenceStatus } from "./licence";
import { PLUGIN_ICONS } from "./plugin-icons";
import { colourItems, COLOURS, coloursSummary, coloursTurnedOn, configureColours } from "./colours";
import { configureEffect, currentEffect, effectItems, EFFECTS, effectSummary, turnedOn } from "./visual-effects";
import { catalog, categories, marketplace, recommendations } from "./marketplace";
import { currentPlan, ENTITLEMENTS, gatedBy, needPremium, premiumOverview } from "./premium";
import * as fleet from "./servers";
import * as projectMove from "./projectMove";
import * as odooshMove from "./odoosh-move";
import { checkModules, maxModules, odooApps, odooAppsFor, repositoryModules } from "./modules";
import { odooLogText, page as logPage, running as runningLogs } from "./odoo-log";
import { keepDataOffer, noteDeleted } from "./keep-data";
import { keepPolicy, targets as restoreTargets } from "./restore-to-new";
import * as support from "./support";
import { installCatalog } from "./catalog";
import { installPasskeys, passkeyCount, passkeyStatus, startStepUp, takeStepUp } from "./passkeys";
import { ConfirmRequired, confirmBySignIn, confirmed, installConfirm, lockConfirmation } from "./confirm";
import { endShell, issueTicket, recordingOf, shellOptions, shellSessions } from "./shell";
import { deleteProfile, profileOf, profilerState, startProfiler, stopProfiler } from "./profiler";
import {
  addBackup,
  alerts,
  ASLEEP,
  audit,
  backups,
  commitsOf,
  ageText,
  CREATE_STEPS,
  deployKeys,
  pushAddress,
  pushRepositories,
  withStatus,
  pushRepository,
  findRepo,
  github,
  PROJECT_NAMES,
  projectReference,
  instances,
  instanceUrl,
  adminPasswordDefault,
  jobs,
  MANAGED_BASE,
  MANAGED_COMPANY,
  managedName,
  ME,
  odooOf,
  OWNER,
  PERMISSIONS,
  plugins,
  profiles,
  record,
  REPOS,
  repoUrl,
  roleInfo,
  ROLES,
  session,
  setAdminPasswordDefault,
  setting,
  settings,
  tokens,
  UPDATE_STEPS,
  users,
} from "./state";
import { DAY, hash, hex, HOUR, iso, MINUTE, OPENED, Problem, slug } from "./util";
import * as openOdoo from "./open-odoo";
import * as deploy from "./deploy-windows";
import * as deployQueue from "./deploy-queue";
import * as backupSchedule from "./backup-schedule";
import * as protection from "./backup-protection";
import * as checks from "./checks";
import * as subAddress from "./sub-address";
import { normalise } from "./sub-address";

export interface Answer {
  status: number;
  body?: unknown;
  headers?: Record<string, string>;
}

interface Request {
  method: string;
  params: Record<string, string>;
  query: URLSearchParams;
  body: Record<string, unknown>;
}

type Handler = (request: Request) => Answer | Promise<Answer>;

const routes: { method: string; pattern: RegExp; names: string[]; handler: Handler }[] = [];

function route(method: string, path: string, handler: Handler) {
  const names: string[] = [];
  const pattern = new RegExp(
    "^" +
      path.replace(/\/:(\*?)(\w+)/g, (_, rest: string, name: string) => {
        names.push(name);
        return rest ? "/(.+)" : "/([^/]+)";
      }) +
      "$",
  );
  routes.push({ method, pattern, names, handler });
}

const ok = (data: unknown, meta?: Record<string, unknown>, status = 200): Answer => ({
  status,
  body: { data, ...(meta ? { meta } : {}) },
});
const created = (data: unknown) => ok(data, undefined, 201);
const none = (): Answer => ({ status: 204 });
const accepted = (job: Job): Answer => ({
  status: 202,
  body: { data: job },
  headers: { Location: `/api/v1/jobs/${job.id}` },
});

const CONTACT = "Please contact the administrator, Operations team (ops@example.com).";
/** The role's permissions and, under project roles, what some project gives (access.reach_permissions). */
const can = (permission: Permission) =>
  roleInfo(session.role).permissions.includes(permission) ||
  [...projects.values()].some(
    (p) => p.access.model === "project_roles" && permissionsIn(p.access).includes(permission),
  );
function need(permission: Permission, path = "") {
  if (!can(permission)) {
    record(ME, `refused: ${path}`, { ok: false });
    throw new Problem(403, `Your role cannot do this (${PERMISSIONS[permission].toLowerCase()}). ${CONTACT}`);
  }
}

/** `permission` in an instance: the role, then the access of its project and branch (src/sudoo/projects/access.py). */
function needOn(name: string, permission: Permission, path = "", role = true) {
  if (role) need(permission, path);
  const instance = instances.get(name);
  const project = instance?.project ? projects.get(instance.project.id) : undefined;
  if (role && !project && !roleInfo(session.role).permissions.includes(permission))
    // outside every project: the role alone
    throw new Problem(403, `Your role cannot do this (${PERMISSIONS[permission].toLowerCase()}). ${CONTACT}`);
  if (instance && project) {
    try {
      needIn(project.access, permission, instance.name, instance.git.branch);
    } catch (error) {
      record(ME, `refused: ${path || permission}`, { ok: false, instance: name });
      if (error instanceof Problem && error.status === 404) throw new Problem(404, "This instance does not exist.");
      throw error;
    }
  }
}

/** The instances the visitor may see (a restricted project or branch hides its own). */
function visible(instance: Instance): boolean {
  const project = instance.project ? projects.get(instance.project.id) : undefined;
  if (!project) return roleInfo(session.role).permissions.includes("instances.view");
  if (project.access.model === "project_roles")
    return permissionsIn(project.access, instance.git.branch).includes("instances.view");
  return levelIn(project.access, instance.git.branch) !== "none";
}

/** Things that would leave the demo or touch the real world are refused with a short explanation. */
const offline = (what: string) =>
  new Problem(
    409,
    `${what} is not available in the demo: nothing here is real. Install Sudoo.sh on your own server to try it.`,
  );

// ---------------------------------------------------------------- session and account

export function me(): Session {
  // in the "Client" perspective the visitor is the client CLIENT_ME (Maya, of Acme Retail)
  const user = users.find((u) => u.name === (session.role === "client" ? CLIENT_ME : ME))!;
  const role = roleInfo(session.role);
  return {
    user: user.name,
    display_name: user.display_name,
    first_name: user.first_name,
    last_name: user.last_name,
    email: user.email,
    phone: user.phone,
    role: role.name,
    role_label: role.label,
    // as the panel: the role's, and what some project gives (project roles)
    permissions: [
      ...new Set([...role.permissions, ...[...projects.values()].flatMap((p) => permissionsIn(p.access))]),
    ].sort(),
    csrf_token: session.csrf,
    // SUPER_ADMIN_REQUIRES_AUTHENTICATOR: a super admin without the app may only set it up
    restricted: appNeeded() ? "second_factor" : null,
    must_set_up_second_factor: appNeeded(),
    must_set_up_authenticator: appNeeded(),
    recovery_codes_needed: users.find((u) => u.name === ME)!.second_factors.includes("totp") && recovery.left === 0,
    brand_color: String(setting("brand_color") ?? "#714B67"),
    text_selection: setting("panel_text_selection") === true,
    context_menu: setting("panel_context_menu") !== false,
    effects: { on: setting("panel_effects") !== false },
    visual_effects: role.name === "client" ? null : effectSummary(setting),
    colours: role.name === "client" ? null : coloursSummary(setting),
    account_pictures: setting("account_pictures") !== false,
    odoo: { offered: setting("odoo_enabled") !== false, shown: true }, // the samples are Odoo projects
    app_projects: erpnext.offered(),
    project_list: {
      pins: setting("project_pins") !== false,
      tags: Number(setting("project_tags_max") ?? 8) > 0,
      tags_max: Number(setting("project_tags_max") ?? 8),
      people: Number(setting("project_card_people") ?? 4),
      health: setting("project_health_dot") !== false,
      quick_actions: setting("project_quick_actions") !== false,
    },
    language: language(),
    tours: toursState(),
    licence_required: role.name === "super_admin" && licencePending(),
    address: "panel",
    confirm_by_typing: setting("confirm_by_typing") !== false,
    confirm_by_typing_actions: String(
      setting("confirm_by_typing_actions") ?? "delete,upgrade,restore,rollback,rebuild,import",
    )
      .split(",")
      .filter(Boolean),
    confirm_production_restart: setting("confirm_production_restart") !== false,
    restore_to_new_instance: setting("restore_to_new_instance") !== false,
    search_history: {
      enabled: setting("search_history_enabled") !== false,
      default: setting("search_history_default") !== false,
    },
  };
}

/** The banner's role switcher: the signed-in account takes another role, as an administrator would give it. */
export function switchRole(role: Session["role"]) {
  session.role = role;
  if (role === "client") return; // the visitor becomes the client Maya; Sara keeps her role
  const user = users.find((u) => u.name === ME)!;
  user.role = role;
  user.role_label = roleInfo(role).label;
}

function signedIn() {
  if (!session.signedIn) throw new Problem(401, "Your session has ended. Please sign in again.");
}

/** The visitor's recovery codes (made 41 days ago with the app; three used since) and sign-in e-mail choice. */
const recovery = { left: 7, total: 10, created_at: iso(OPENED - 41 * DAY) };
/** SUPER_ADMIN_REQUIRES_AUTHENTICATOR (src/sudoo/auth/__init__.py needs_authenticator): the visitor viewing as a super
 *  admin must have the authenticator app. */
const appRequired = () => session.role === "super_admin" && setting("super_admin_requires_authenticator") !== false;
const appNeeded = () => appRequired() && !users.find((u) => u.name === ME)!.second_factors.includes("totp");
let signInEmail: boolean | null = null;
let expiryEmail: boolean | null = null;
/** The visitor's own language, kept in this browser like the panel's own; none: the visitor's browser, then the
 *  demo's DEFAULT_LANGUAGE. */
let ownLanguage: Locale | null = storedLocale();
const defaultLanguage = (): Locale =>
  isLocale(setting("default_language")) ? (setting("default_language") as Locale) : "en";
/** What this visitor has seen of the guided tours: kept for the visit, like the rest of the demo's accounts. */
let tourSeen: string[] = [];
let tourTips = true;
const toursState = () => ({ seen: tourSeen, tips: tourTips, enabled: setting("tours_enabled") !== false });
const language = (): Locale => ownLanguage ?? browserLocale() ?? defaultLanguage();
const RECOVERY_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz";
const newRecoveryCodes = () => {
  const codes = Array.from({ length: 10 }, () => {
    const raw = Array.from(
      { length: 10 },
      () => RECOVERY_ALPHABET[Math.floor(Math.random() * RECOVERY_ALPHABET.length)],
    ).join("");
    return `${raw.slice(0, 5)}-${raw.slice(5)}`;
  });
  Object.assign(recovery, { left: codes.length, total: codes.length, created_at: iso(Date.now()) });
  return codes;
};

const factors = () => {
  const user = users.find((u) => u.name === ME)!;
  return [
    {
      name: "totp",
      label: "Authenticator app",
      enrolled: user.second_factors.includes("totp"),
      added_at: iso(OPENED - 41 * DAY),
    },
    {
      name: "email",
      label: "E-mail",
      enrolled: user.second_factors.includes("email"),
      added_at: user.second_factors.includes("email") ? iso(OPENED - 10 * DAY) : null,
    },
  ];
};

function account(): Account {
  const user = users.find((u) => u.name === (session.role === "client" ? CLIENT_ME : ME))!;
  return {
    name: user.name,
    display_name: user.display_name,
    first_name: user.first_name,
    last_name: user.last_name,
    email: user.email,
    phone: user.phone,
    role: user.role,
    role_label: user.role_label,
    password_managed_here: true,
    second_factors: factors(),
    passkeys: passkeyStatus(),
    has_password: user.has_password,
    second_factor_required: ["super_admin", "admin"].includes(user.role),
    authenticator_required: appRequired(),
    authenticator_needed: appNeeded(),
    require_second_factor: "admins",
    recovery_codes: user.second_factors.includes("totp") ? { ...recovery } : null,
    recovery_codes_needed: user.second_factors.includes("totp") && recovery.left === 0,
    expiry_email: expiryEmail,
    sign_in_email: {
      enabled: signInEmail ?? Boolean(setting("sign_in_email") ?? true),
      own_choice: signInEmail,
      default: Boolean(setting("sign_in_email") ?? true),
      can_turn_off: Boolean(setting("sign_in_email_opt_out") ?? true),
      mail_ready: true,
    },
    sign_in_methods: {
      methods: user.sign_in_methods,
      own_choice: user.sign_in_methods_chosen,
      usable: user.sign_in_methods.filter((m) => m !== "password" || user.has_password),
      offered: signInOptions(),
      github: user.github,
      github_login: user.github_login,
    },
    language: { value: language(), own_choice: ownLanguage, default: defaultLanguage() },
    tours: toursState(),
  };
}

/** What the sign-in page offers: in the demo, every way (the settings can turn GitHub and e-mail codes off). */
const signInOptions = () => ({
  password: true,
  email_code: setting("email_code_sign_in") !== false,
  github: setting("github_sign_in") !== false,
});
let linkingGitHub = false; // the demo's "GitHub" sends back here: linking from the account page, or signing in

// first-run setup can be tried by opening /setup: the demo then answers as a panel without accounts, once
let setUp = false;
route("GET", "/setup", () =>
  ok({ needed: !setUp && location.pathname === "/setup", contact: CONTACT, default_language: defaultLanguage() }),
);
// who to contact: the sign-in page's contact card opens with it, so it follows the demo's Settings page
route("GET", "/contact", () => {
  const [name, phone, email] = ["name", "phone", "email"].map((key) => String(setting(`admin_contact_${key}`) ?? ""));
  return ok({ sentence: CONTACT, name, phone, email, default_language: defaultLanguage() });
});
// the setup wizard (web/v1/setup_wizard.py): a 16 GB virtual machine with Ubuntu, so the engine step recommends
// Kubernetes (beta) while Docker stays pre-selected; the draft lives in memory until the final confirm
const setupDraft: Record<string, unknown> = {
  step: "welcome",
  language: defaultLanguage(),
  runs: "odoo",
  engine: "docker",
  needs: { grow: null, separation: null, team: null },
  exposure: "direct",
  name: { kind: "server", domain: "" },
  mail: { enabled: false, host: "", port: 587, security: "starttls", username: "", sender: "", password_set: false },
  github: { connect: false },
  account: { link: false, link_code: "", company_label: "", from_install_code: false },
  admin: { first_name: "", last_name: "", email: "", phone: "" },
};
route("GET", "/setup/server-check", ({ query }) => {
  const answer = (key: string) => (query.get(key) === "yes" ? true : query.get(key) === "no" ? false : null);
  const needs = { grow: answer("grow"), separation: answer("separation"), team: answer("team") };
  const recommended = needs.grow || needs.separation ? "kubernetes" : "docker";
  const reason = needs.grow
    ? "you plan to add servers, and Kubernetes makes growing to more servers easier"
    : needs.separation
      ? "you need stronger separation between clients or teams, and Kubernetes isolates them more"
      : needs.team === null
        ? "Docker unless you say otherwise: it is simpler to run, and Kubernetes is beta"
        : needs.team
          ? "one server run by a team is well served by Docker, which is simpler to run"
          : "one server run by one person is well served by Docker, which is simpler to run";
  return ok({
    memory_mb: 16012,
    docker_networking: { live_restore: false, address_pools: "built_in" },
    processors: 4,
    disk_free_gb: 142,
    system: { name: "Ubuntu 24.04.3 LTS", id: "ubuntu", version: "24.04" },
    virtualisation: { name: "kvm", kind: "vm", from_installer: true },
    ports: { "80": { free: true, sudoo: false }, "443": { free: true, sudoo: false } },
    needs,
    recommendation: {
      fits: true,
      recommended,
      default: "docker",
      reason,
      reasons: [],
      beta: true,
      reason_code: needs.grow
        ? "grow"
        : needs.separation
          ? "separation"
          : needs.team === null
            ? "unanswered"
            : needs.team
              ? "team"
              : "one",
    },
    figures: {
      min_cpus: 2,
      min_memory_mb: 3072,
      k3s_min_memory_mb: 2048,
      odoo_room_memory_mb: 1024,
      measured: false,
      source: "https://docs.k3s.io/installation/requirements",
    },
    engine: {
      current: "docker",
      wanted: null,
      available: ["docker"],
      switch_command: "sudo sudoo-install engine {engine}",
    },
    checked_at: Date.now() / 1000,
  });
});
route("GET", "/setup/draft", () => {
  if (setUp) throw new Problem(409, "The panel is set up already. Sign in instead.");
  return ok(setupDraft);
});
route("PUT", "/setup/draft", ({ body }) => {
  for (const [key, value] of Object.entries(body)) {
    if (!(key in setupDraft)) throw new Problem(400, `Unknown part of the setup: ${key}.`);
    const current = setupDraft[key];
    if (key === "mail" && value && typeof value === "object") {
      const { password, ...rest } = value as Record<string, unknown>;
      setupDraft.mail = {
        ...(current as object),
        ...rest,
        password_set: !!password || (current as { password_set: boolean }).password_set,
      };
    } else
      setupDraft[key] =
        current && typeof current === "object" && value && typeof value === "object" ? { ...current, ...value } : value;
  }
  return ok(setupDraft);
});
route("POST", "/setup/test-email", ({ body }) => {
  const to = String(body.to ?? "");
  if (!to.includes("@")) throw new Problem(400, "Enter the e-mail address to send the test to.");
  return ok({ sent_to: to });
});
route("POST", "/setup", ({ body }) => {
  if (setUp) throw new Problem(409, "This panel is set up already.");
  if (!String(body.setup_code ?? "").trim())
    throw new Problem(403, "The setup code is not correct. Show it again with: sudoo.sh setup-code");
  if (!String(body.first_name ?? "").trim() || !String(body.email ?? "").includes("@"))
    throw new Problem(400, "Enter at least your first name and your e-mail address.");
  switchRole("super_admin");
  acceptLicence(
    body.licence,
    { user: ME, display_name: String(body.first_name), email: String(body.email) },
    "panel_setup",
  );
  setUp = true;
  session.signedIn = true;
  confirmBySignIn(false);
  remember();
  record(ME, "first-run setup: super admin account created");
  record(ME, "accepted the Sudoo.sh Licence Agreement", { detail: `version ${LICENCE.version}` });
  const draft = setupDraft as {
    engine: string;
    exposure: string;
    github: { connect: boolean };
    account: { link: boolean };
  };
  return created({
    ...me(),
    setup: {
      settings: ["default_language"],
      restart_needed: draft.exposure !== "direct",
      linked: draft.account.link ? { account_name: "Acme Trading" } : null,
      link_error: null,
      github: draft.github.connect,
      engine: {
        chosen: draft.engine,
        current: "docker",
        command: draft.engine === "docker" ? null : `sudo sudoo-install engine ${draft.engine}`,
      },
    },
  });
});
// Premium features (src/sudoo/premium): those the demo's plan includes run when the demo was built with their web
// files (premium.ts); the others show their plan card, and their API paths answer 402 (dispatching, below).
route("GET", "/premium", () => ok(premiumOverview(can("settings.manage"))));
route("POST", "/premium/sync", () => {
  throw offline("Installing premium features");
});
route("GET", "/licence/text", () => ok(LICENCE));
route("GET", "/licence", () => {
  signedIn();
  return ok(licenceStatus(can("settings.manage")));
});
route("POST", "/licence/acceptances", ({ body }) => {
  signedIn();
  if (session.role !== "super_admin")
    throw new Problem(403, "Only a super admin can accept the Sudoo.sh Licence Agreement for this panel.");
  const self = me();
  acceptLicence(body, { user: self.user, display_name: self.display_name, email: self.email }, "panel");
  record(ME, "accepted the Sudoo.sh Licence Agreement", { detail: `version ${LICENCE.version}` });
  return created(licenceStatus(true));
});
route("GET", "/session", () => {
  signedIn();
  return ok(me());
});
route("POST", "/session", ({ body }) => {
  if (!String(body.username ?? "").trim() || !String(body.password ?? ""))
    throw new Problem(400, "Enter your e-mail address and password.");
  session.signedIn = true;
  confirmBySignIn(false);
  remember();
  record(ME, "signed in");
  return created(me());
});
route("POST", "/session/second-factor", () => {
  session.signedIn = true;
  confirmBySignIn(true);
  remember();
  return created(me());
});
route("POST", "/session/second-factor/:method", () => ok({ sent_to: "s***@example.com" }));
route("GET", "/session/options", () => ok({ ...signInOptions(), passkey: true }));
route("POST", "/session/email-code", ({ body }) => {
  const email = String(body.email ?? "").trim();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) throw new Problem(400, "Enter a valid e-mail address.");
  return ok({ sent_to: `${email[0]}***@${email.split("@")[1]}` });
});
route("POST", "/session/email-code/verify", ({ body }) => {
  if (!/^\d{6}$/.test(String(body.code ?? ""))) throw new Problem(401, "The code is not correct, or it has expired.");
  session.signedIn = true;
  remember();
  record(ME, "signed in with an e-mail code");
  return created(me());
});
// the demo has no GitHub: its "authorize" page is the panel's own return page, as if GitHub had answered at once
route("POST", "/session/github", () => {
  linkingGitHub = false;
  return ok({ url: "/login/github?code=demo-code-from-github&state=demo" });
});
route("POST", "/session/github/callback", () => {
  const user = users.find((u) => u.name === ME)!;
  if (linkingGitHub && session.signedIn) {
    linkingGitHub = false;
    user.github = { id: 5101, login: "sara-nassar", email: user.email, linked_at: iso(Date.now()) };
    record(ME, "GitHub account linked", { detail: "sara-nassar (GitHub id 5101)" });
    return ok({ linked: "sara-nassar" });
  }
  session.signedIn = true;
  remember();
  record(ME, "signed in with GitHub");
  return created(me());
});
route("POST", "/account/github", () => {
  linkingGitHub = true;
  return ok({ url: "/login/github?code=demo-code-from-github&state=demo" });
});
route("DELETE", "/account/github", () => {
  confirmed();
  const user = users.find((u) => u.name === ME)!;
  if (!user.github) throw new Problem(404, "No GitHub account is linked.");
  record(ME, "GitHub account unlinked", { detail: user.github.login });
  user.github = null;
  return none();
});
route("DELETE", "/session", () => {
  session.signedIn = false;
  lockConfirmation();
  remember();
  return none();
});
route("PUT", "/session/password", () => {
  signedIn();
  lockConfirmation();
  record(ME, "password changed");
  return none();
});
route("GET", "/account", () => {
  signedIn();
  return ok(account());
});
// ---- profile pictures (src/sudoo/web/v1/account_pictures.py): the visitor's own, kept in memory
const pictureOwner = () => (session.role === "client" ? CLIENT_ME : ME);
const picturesOn = () => {
  if (setting("account_pictures") === false) throw new Problem(404, "Profile pictures are turned off on this panel.");
};
route("GET", "/accounts/me/picture/limits", () => {
  signedIn();
  const name = pictureOwner();
  return ok({
    enabled: setting("account_pictures") !== false,
    max_kb: Number(setting("account_picture_max_kb") ?? 512),
    min_px: Number(setting("account_picture_min_px") ?? 64),
    max_px: Number(setting("account_picture_max_px") ?? 1024),
    picture_url: pictureOf(name),
    picture: detailsOf(name),
  });
});
route("PUT", "/accounts/me/picture", ({ body }) => {
  signedIn();
  picturesOn();
  if (session.role === "client") throw new Problem(403, "Client accounts have no profile picture.");
  const name = pictureOwner();
  const sent = body as { size?: number; type?: string; url?: string };
  if (!sent.url || !/^data:image\/(png|jpeg|webp|svg\+xml);/.test(sent.url))
    throw new Problem(400, "The picture must be a PNG, JPEG, WebP or SVG file.");
  chosePicture(name, sent.url, sent.size ?? 0, sent.type ?? "image/webp");
  record(name, "profile picture changed");
  return ok({ picture_url: pictureOf(name), picture: detailsOf(name) });
});
route("DELETE", "/accounts/me/picture", () => {
  signedIn();
  const name = pictureOwner();
  if (!droppedPicture(name)) throw new Problem(404, "You have no picture of your own.");
  record(name, "profile picture removed");
  return none();
});
route("PATCH", "/account", ({ body }) => {
  signedIn();
  const user = users.find((u) => u.name === ME)!;
  if ("sign_in_email" in body) {
    const choice = body.sign_in_email;
    if (choice === false && !setting("sign_in_email_opt_out"))
      throw new Problem(403, `The sign-in e-mail cannot be turned off on this panel. ${CONTACT}`);
    signInEmail = typeof choice === "boolean" ? choice : null;
    record(ME, `sign-in e-mail ${choice ? "turned on" : choice === false ? "turned off" : "back to the default"}`);
  }
  if ("expiry_email" in body) {
    const choice = body.expiry_email;
    if (choice !== null && typeof choice !== "boolean")
      throw new Problem(400, "expiry_email must be true, false or null.");
    expiryEmail = choice;
    record(ME, `expiry e-mails ${choice ? "turned on" : choice === false ? "turned off" : "back to the default"}`);
  }
  if ("language" in body) {
    const choice = body.language;
    if (choice !== null && !isLocale(choice)) throw new Problem(400, "language must be one of en, ar, or null.");
    ownLanguage = choice;
    record(ME, choice ? `language set to ${choice}` : "language back to the default");
  }
  if ("tours" in body) {
    const tours = body.tours as { mark?: unknown; seen?: unknown; tips?: unknown } | null;
    const names = (value: unknown) =>
      Array.isArray(value) &&
      value.length <= 50 &&
      value.every((v) => typeof v === "string" && /^[a-z0-9][a-z0-9-]{0,39}$/.test(v));
    if (
      !tours ||
      typeof tours !== "object" ||
      Array.isArray(tours) ||
      !("mark" in tours || "seen" in tours || "tips" in tours)
    )
      throw new Problem(400, 'tours must be an object with "mark", "seen" and/or "tips".');
    if ("tips" in tours && typeof tours.tips !== "boolean") throw new Problem(400, "tips must be true or false.");
    if ("seen" in tours && !(Array.isArray(tours.seen) && tours.seen.length === 0))
      throw new Problem(400, 'seen can only be [] (show every tour again); use "mark" to add tours seen.');
    if ("mark" in tours && !names(tours.mark)) throw new Problem(400, "mark must be a list of at most 50 tour names.");
    if ("seen" in tours) tourSeen = [];
    if ("mark" in tours) tourSeen = [...tourSeen, ...(tours.mark as string[]).filter((n) => !tourSeen.includes(n))];
    if ("tips" in tours) tourTips = tours.tips as boolean;
    record(ME, "tours changed");
  }
  const email = String(body.email ?? "").trim();
  const newEmail = "email" in body && !!email && email.toLowerCase() !== (user.email ?? "").toLowerCase();
  if (newEmail) subAddress.screen(email, "own e-mail change", user.name, user.name);
  for (const key of ["first_name", "last_name", "email", "phone"] as const) {
    if (key in body) user[key] = String(body[key] ?? "") || null;
  }
  if (newEmail) subAddress.mark(user);
  user.display_name = [user.first_name, user.last_name].filter(Boolean).join(" ") || user.name;
  return ok(account());
});
route("POST", "/account/second-factors/:name", ({ params, body }) => {
  confirmed();
  if (params.name === "totp")
    return ok({
      secret: "DEMODEMODEMODEMO",
      otpauth_uri: "otpauth://totp/Sudoo.sh%20demo:sara%40example.com?secret=DEMODEMODEMODEMO&issuer=Sudoo.sh%20demo",
    });
  const to = String(body.email || users.find((u) => u.name === ME)!.email || "sara@example.com");
  return ok({ sent_to: `${to.slice(0, 1)}***@${to.split("@")[1] ?? ""}` });
});
route("PUT", "/account/second-factors/:name", ({ params }) => {
  const user = users.find((u) => u.name === ME)!;
  const added = !user.second_factors.includes(params.name!);
  if (added) user.second_factors.push(params.name!);
  if (params.name === "totp" && added) return ok(factors(), { recovery_codes: newRecoveryCodes() });
  return ok(factors());
});
route("POST", "/account/recovery-codes", () => {
  signedIn();
  if (!users.find((u) => u.name === ME)!.second_factors.includes("totp"))
    throw new Problem(400, "Recovery codes are for the authenticator app: set it up first.");
  confirmed();
  const codes = newRecoveryCodes();
  record(ME, "recovery codes made", { detail: `${codes.length} codes, the earlier ones no longer work` });
  return created({ codes, ...recovery });
});
// the devices an account signed in from (Task 123): the demo remembers the browser of the signed-in person
const knownDevices: { id: string; browser: string; system: string; last_seen: number; current: boolean }[] = [
  {
    id: "a1b2c3d4e5f60718",
    browser: "Firefox",
    system: "macOS",
    last_seen: Math.floor(Date.now() / 1000) - 3600,
    current: true,
  },
  {
    id: "9f8e7d6c5b4a3921",
    browser: "Chrome",
    system: "Android",
    last_seen: Math.floor(Date.now() / 1000) - 5 * 86400,
    current: false,
  },
];
const devicesView = (name?: string) => ({
  devices: name && name !== ME ? [] : knownDevices,
  when: String(setting("sign_in_email_when") ?? "new_device"),
  limit: Number(setting("sign_in_known_devices") ?? 20),
});
route("GET", "/account/devices", () => {
  signedIn();
  return ok(devicesView());
});
route("DELETE", "/account/devices/:id", ({ params }) => {
  signedIn();
  const at = knownDevices.findIndex((d) => d.id === params.id);
  if (at < 0) throw new Problem(404, "No such device.");
  knownDevices.splice(at, 1);
  record(ME, "known device forgotten", { detail: params.id });
  return none();
});
route("DELETE", "/account/devices", () => {
  signedIn();
  record(ME, "known devices forgotten", { detail: `${knownDevices.length} devices` });
  knownDevices.length = 0;
  return none();
});
route("GET", "/users/:name/devices", ({ params }) => {
  signedIn();
  return ok(devicesView(params.name));
});
route("DELETE", "/account/sessions", () => {
  signedIn();
  lockConfirmation();
  record(ME, "signed out every other session");
  return none();
});
route("DELETE", "/account/second-factors/:name", ({ params }) => {
  confirmed();
  if (params.name === "totp" && appRequired())
    throw new Problem(
      400,
      "Super admins must keep an authenticator app: it cannot be removed while SUPER_ADMIN_REQUIRES_AUTHENTICATOR is on.",
    );
  const user = users.find((u) => u.name === ME)!;
  user.second_factors = user.second_factors.filter((f) => f !== params.name);
  if (params.name === "totp") recovery.left = 0;
  return none();
});

// ---------------------------------------------------------------- instances

function instanceOf(name: string): Instance {
  const instance = instances.get(name);
  if (!instance) throw new Problem(404, "This instance does not exist.");
  return instance;
}

route("GET", "/instances", ({ query }) => {
  need("instances.view", "/api/v1/instances");
  const list = [...instances.values()]
    .filter(visible)
    .sort((a, b) => a.name.localeCompare(b.name))
    .map(listed);
  const limit = Number(query.get("limit") ?? 100);
  return ok(list.slice(0, limit), { total: list.length, count: Math.min(limit, list.length), limit, offset: 0 });
});
route("GET", "/deleted-instances", () => {
  need("instances.view", "/api/v1/deleted-instances");
  const at = (hours: number) => new Date(Date.now() - hours * 3600_000).toISOString();
  const sample = [
    {
      name: "acme-demo-2",
      project: { id: "acme", name: "Acme" },
      branch: "feat/demo",
      stage: "development",
      deleted_at: at(5),
      deleted_by: "layla",
      expired: false,
    },
    {
      name: "acme-pr-41",
      project: { id: "acme", name: "Acme" },
      branch: "feat/invoices",
      stage: "staging",
      deleted_at: at(30),
      deleted_by: null,
      expired: true,
    },
    {
      name: "scratch-7",
      project: null,
      branch: null,
      stage: "development",
      deleted_at: at(96),
      deleted_by: "yousef",
      expired: false,
    },
  ];
  return ok(sample.map((d) => ({ ...d, created_at: at(24 * 20) })));
});
route("GET", "/instances/:name", ({ params }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  const project = instance.project ? projects.get(instance.project.id) : undefined;
  const permissions = (
    project ? permissionsIn(project.access, instance.git.branch) : roleInfo(session.role).permissions
  )
    .slice()
    .sort();
  const named = permissions.includes("instances.shell") || permissions.includes("instances.credentials");
  const containers = {
    odoo: `odoo-${instance.name}-odoo-1`,
    db: `odoo-${instance.name}-db-1`,
    db_user: "odoo",
    host: "odoo.example.com",
  };
  return ok({ ...full(instance), ...(named ? { containers } : {}) }, { permissions });
});
route("GET", "/instances/:name/credentials", ({ params }) => {
  needOn(params.name!, "instances.credentials", `/api/v1/instances/${params.name}/credentials`);
  const instance = instanceOf(params.name!);
  record(ME, "credentials viewed", { instance: instance.name });
  const n = hash(instance.name);
  return ok({
    login: loginOf(instance),
    admin_password_state: "own",
    secrets_read_by: "post",
    ports: { gateway: 8069 + (n % 40), [runsOdoo(instance) ? "odoo" : "frappe"]: 28069 + (n % 40) },
  });
});
route("POST", "/credential-step-up", ({ body }) => {
  const given = body as { password?: string; code?: string };
  if (!given.password || given.code !== "123456") throw new Problem(400, "The code is not correct, or it has expired.");
  return ok({ fresh_for_seconds: 300, expires_at: Math.floor(Date.now() / 1000) + 300 });
});
/** Who has the admin password: Frappe calls its first user Administrator. */
const loginOf = (instance: Instance) => (runsOdoo(instance) ? "admin" : "Administrator");
const passwords = new Map<string, number>(); // how often each admin password was changed in this demo
const passwordOf = (name: string) => `demo-${hash(name + (passwords.get(name) ?? "")).toString(36)}-not-real`;
route("POST", "/instances/:name/admin-password/reveal", ({ params }) => {
  needOn(params.name!, "instances.credentials", `/api/v1/instances/${params.name}/admin-password/reveal`);
  confirmed();
  const instance = instanceOf(params.name!);
  record(ME, "admin password revealed", { instance: instance.name });
  return ok({ login: loginOf(instance), admin_password: passwordOf(instance.name) });
});
route("POST", "/instances/:name/admin-password/rotate", ({ params }) => {
  needOn(params.name!, "instances.credentials", `/api/v1/instances/${params.name}/admin-password/rotate`);
  confirmed();
  const instance = instanceOf(params.name!);
  if (instance.current_job)
    throw new Problem(409, "This instance is busy. Try again when its current work has finished.");
  passwords.set(instance.name, (passwords.get(instance.name) ?? 0) + 1);
  return accepted(
    startJob({
      instance: instance.name,
      action: "Change the admin password",
      kind: "credentials",
      steps: ["Setting the admin password"],
      status: instance.status,
    }),
  );
});
route("POST", "/instances/:name/master-password/reveal", ({ params }) => {
  needOn(params.name!, "instances.credentials", `/api/v1/instances/${params.name}/master-password/reveal`);
  confirmed();
  const instance = instanceOf(params.name!);
  record(ME, "master password revealed", { instance: instance.name });
  return ok({ master_password: `demo-master-${(hash(instance.name) >>> 7).toString(36)}` });
});
route("GET", "/instances/:name/deploy", ({ params }) => {
  need("instances.view");
  const instance = instanceOf(params.name!);
  dispatchQueue();
  const waiting = deployQueue.itemOf(instance.name);
  return ok({
    queue: waiting ? deployQueue.view(waiting, instance) : null,
    ...deployStatus(
      instance,
      jobs.find((j) => j.instance === instance.name && j.status === "running"),
    ),
    ...upgradeStatus(instance),
  });
});
route("POST", "/instances/:name/stop-installing", ({ params }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.operate", `/api/v1/instances/${instance.name}/stop-installing`);
  if (!instance.installing) throw new Problem(409, "No installation of modules runs in this instance.");
  instance.installing = { ...instance.installing, stopping: true };
  return none();
});
// POST /instances/<name>/deploy/apply: Apply now (no "at"), Apply at ({at}) or cancel the time ({at: null})
route("POST", "/instances/:name/deploy/apply", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.update", `/api/v1/instances/${instance.name}/deploy/apply`);
  if (instance.stage === "production" && !body.confirm_production)
    throw new Problem(400, `${instance.name} is a production instance: confirm with "confirm_production": true.`);
  const found = pendingOf(instance.name);
  if (!found) throw new Problem(409, `${instance.name} has no rehearsed upgrade waiting for approval.`);
  if ("at" in body) {
    if (body.at === null) {
      schedule(instance.name, null, ME);
      return ok(upgradeStatus(instance));
    }
    const at = Date.parse(String(body.at));
    if (!Number.isFinite(at) || at <= Date.now())
      throw new Problem(400, "Give a time in the future, with its time zone (ISO 8601).");
    schedule(instance.name, at / 1000, ME);
    record(ME, "upgrade scheduled", { instance: instance.name });
    return ok(upgradeStatus(instance));
  }
  if (instance.current_job)
    throw new Problem(
      409,
      `${instance.name} is busy with "${instance.current_job.action}". Try again when it has finished.`,
    );
  const rehearsal = jobs.find((j) => j.id === found.job);
  forget(instance.name);
  record(ME, "upgrade approved", { instance: instance.name });
  return accepted(applyUpgrade(instance, rehearsal));
});
route("GET", "/instances/:name/resources", ({ params }) => {
  need("instances.view");
  const instance = instanceOf(params.name!);
  const advised = can("instances.resources") && mayShowFigures();
  const right_size = advised ? rightSizeOf(instance) : null;
  return ok(runsOdoo(instance) ? { ...resourcesOf(instance), right_size } : { right_size });
});
route("PUT", "/instances/:name/resources", ({ params, body }) => {
  needOn(params.name!, "instances.resources", `/api/v1/instances/${params.name}/resources`);
  const instance = instanceOf(params.name!);
  const limits = cleanLimits(body.limits);
  const plan = planFor(instance, limits);
  if (body.preview === true) {
    // checked as it is typed: nothing is saved or applied
    const after = { ...stageLimits(instance.stage), ...limits };
    return ok({ plan, limits: after, warnings: warningsOf(after) });
  }
  const production = instance.stage === "production";
  if (production && body.confirm_production !== true)
    throw new Problem(
      400,
      `${instance.name} is a production instance: applying resources restarts it. Confirm ("confirm_production": true).`,
    );
  if (plan.refusal) throw new Problem(409, plan.refusal);
  if (instance.status === "creating")
    throw new Problem(409, "This instance is still being created. Try again when its creation has finished.");
  if (instance.current_job)
    throw new Problem(
      409,
      `${instance.name} is busy with "${instance.current_job.action}". Try again when it has finished.`,
    );
  setOwn(instance, limits);
  record(ME, "instance resources changed", {
    instance: instance.name,
    detail:
      Object.entries(limits)
        .map(([k, v]) => `${k}=${v}`)
        .join(", ") || "stage defaults",
  });
  if (ASLEEP.includes(instance.status)) {
    applied(instance.name);
    return accepted(
      startJob({
        instance: instance.name,
        action: "Apply resources",
        kind: "restart",
        steps: ["Writing the new resources"],
        seconds: 1.5,
      }),
    );
  }
  return accepted(
    startJob({
      instance: instance.name,
      action: "Apply resources",
      kind: "restart",
      steps: [
        ...(production ? ["Backing up the database and files before the change"] : []),
        "Applying the new resources",
        "Waiting for Odoo to be ready",
      ],
      status: "starting",
      onStart: production ? () => addBackup(instance, "before-update", Date.now()) : undefined,
      onDone: () => wake(instance),
    }),
  );
});
route("GET", "/instances/:name/logs", ({ params, query }) => {
  needOn(params.name!, "instances.logs");
  const instance = instanceOf(params.name!);
  return ok({
    text: ASLEEP.includes(instance.status)
      ? ""
      : odooLogText(instance, Math.min(Number(query.get("lines") ?? 300), 3000)),
  });
});
// ---------------------------------------------------------------- logs, Connect as, Import database

// jobs' technical logs are server logs: never listed or served; Odoo's own log is, and Odoo's own output of the
// latest module installs and updates (backend/odoo-log.ts)
route("GET", "/instances/:name/logs/files", ({ params }) => {
  needOn(params.name!, "instances.logs");
  const instance = instanceOf(params.name!);
  const at = (hours: number) => new Date(Date.now() - hours * HOUR).toISOString().slice(0, 19) + "Z";
  const jobLogs = runsOdoo(instance)
    ? [
        { name: "install.log", job: null, status: null, started_at: at(26) },
        { name: "update.log", job: null, status: null, started_at: at(3) },
      ]
    : [];
  return ok(
    [...runningLogs(instance).map((name) => ({ name, job: null, status: null, started_at: null })), ...jobLogs],
    {
      view_lines: Number(setting("log_view_lines") ?? 500),
      refresh_seconds: String(setting("log_view_refresh_seconds") ?? "5,30,60")
        .split(",")
        .map(Number),
    },
  );
});
route("GET", "/instances/:name/logs/entries", ({ params, query }) => {
  needOn(params.name!, "instances.logs");
  const instance = instanceOf(params.name!);
  const found = logPage(instance, query.get("log") ?? runningLogs(instance)[0]!, query);
  return ok(found.data, found.meta);
});

const DEMO_USERS = [
  { id: 2, login: "admin", name: "Mitchell Admin" },
  { id: 6, login: "lena@acme.example", name: "Lena Hoffmann" },
  { id: 7, login: "karim@acme.example", name: "Karim Nasser" },
  { id: 9, login: "sales@acme.example", name: "Sales Desk" },
  { id: 12, login: "warehouse@acme.example", name: "Warehouse Tablet" },
];

route("GET", "/instances/:name/odoo-users", ({ params }) => {
  needOn(params.name!, "instances.connect");
  const instance = instanceOf(params.name!);
  if (ASLEEP.includes(instance.status))
    throw new Problem(409, "The database is not running. Start the instance first.");
  return ok(DEMO_USERS);
});

/** A refusal with the problem's extension members, as the real API adds them (web/v1/connect.py). */
class ProblemWith extends Problem {
  constructor(
    status: number,
    detail: string,
    readonly extra: Record<string, unknown>,
  ) {
    super(status, detail);
  }
}

const openPlan = (instance: Instance) =>
  openOdoo.forInstance(instance.project?.id, instance.git.branch ?? undefined, instance.stage);

route("GET", "/instances/:name/open-odoo", ({ params }) => {
  needOn(params.name!, "instances.connect");
  return ok(openPlan(instanceOf(params.name!)));
});

route("POST", "/instances/:name/connect", ({ params, body }) => {
  needOn(params.name!, "instances.connect");
  const instance = instanceOf(params.name!);
  let user: (typeof DEMO_USERS)[number] | undefined;
  let how = "Connect as";
  if (body.default === true) {
    // Open Odoo: the default user, and only what the setting asks first (instances/open_odoo.py)
    const plan = openPlan(instance);
    if (plan.confirmation !== "off") confirmed();
    if (ASLEEP.includes(instance.status))
      throw new Problem(409, "The database is not running. Start the instance first.");
    user =
      DEMO_USERS.find((u) => u.login === plan.default_user) ??
      DEMO_USERS.find((u) => u.login.toLowerCase() === plan.default_user.toLowerCase());
    if (!user) {
      record(ME, "open odoo: default user not found", { instance: instance.name, ok: false });
      throw new ProblemWith(
        409,
        `The Odoo user "${plan.default_user}" does not exist here or is not an active internal user. Choose the user to sign in as.`,
        { code: "default_user_missing", login: plan.default_user },
      );
    }
    how = `Open Odoo, default user from the ${plan.default_user_source} setting`;
  } else {
    user = DEMO_USERS.find((u) => u.id === body.uid);
    if (typeof body.uid !== "number") throw new Problem(400, "Choose the Odoo user to connect as.");
    if (instance.stage === "production" && body.confirm_stage !== "production")
      throw new Problem(400, 'This is a production instance: type "production" to confirm.');
    if (!user) throw new Problem(404, "This Odoo user does not exist or is not an active internal user.");
  }
  record(ME, "connect as link given" + (instance.stage === "production" ? " (production)" : ""), {
    instance: instance.name,
    detail: `${user.login} (id ${user.id}); ${how}`,
  });
  const connect = `/__sudoo/connect?token=${hex(43)}`;
  const url =
    instance.stage === "production" && accessRules.hasRules(instance.name)
      ? `${instance.url}/__sudoo/pass?token=${hex(64)}&next=${encodeURIComponent(connect)}`
      : `${instance.url}${connect}`;
  return created({ url, expires_at: iso(Date.now() + 60 * 1000), login: user.login });
});

interface DemoUpload {
  id: string;
  instance: string;
  file_name: string;
  format: string;
  size: number;
  received: number;
}
const uploads = new Map<string, DemoUpload>();
const CHUNK = 4 * 1024 * 1024;
const uploadOf = (name: string, id: string) => {
  const found = uploads.get(id);
  if (!found || found.instance !== name)
    throw new Problem(404, "This upload does not exist (any more). Upload the file again.");
  return found;
};
const shownUpload = (u: DemoUpload) => ({ ...u, complete: u.received === u.size, chunk_size: CHUNK });

route("POST", "/instances/:name/imports", ({ params, body }) => {
  needOn(params.name!, "instances.restore");
  const instance = instanceOf(params.name!);
  const fileName = String(body.file_name ?? "");
  const site = !instance.odoo; // the files of a backup, each a part of it (lib/site-files.ts)
  const format = site
    ? (sitePart(fileName) ?? "")
    : /\.sql\.gz$/i.test(fileName)
      ? "sql.gz"
      : (/\.(zip|dump|sql)$/i.exec(fileName)?.[1]?.toLowerCase() ?? "");
  if (!format && site)
    throw new Problem(
      400,
      "Upload the files that bench backup --with-files makes: the database (.sql.gz), the public and the private files (.tar or .tgz) and the site_config backup (.json).",
    );
  if (!format) throw new Problem(400, "Upload a .zip (Odoo backup with its filestore), .dump, .sql or .sql.gz file.");
  const size = Number(body.size);
  if (!(size > 0)) throw new Problem(400, "The file is empty.");
  if (size > Number(setting("import_max_gb")) * 1024 ** 3)
    throw new Problem(413, `The file is larger than the ${setting("import_max_gb")} GB this panel accepts.`);
  const upload: DemoUpload = { id: hex(24), instance: instance.name, file_name: fileName, format, size, received: 0 };
  uploads.set(upload.id, upload);
  record(ME, "database import upload started", { instance: instance.name, detail: `${fileName} (${size} bytes)` });
  return created(shownUpload(upload));
});
route("GET", "/instances/:name/imports/:id", ({ params }) => {
  needOn(params.name!, "instances.restore");
  return ok(shownUpload(uploadOf(params.name!, params.id!)));
});
route("PUT", "/instances/:name/imports/:id", ({ params, query, body }) => {
  needOn(params.name!, "instances.restore");
  const upload = uploadOf(params.name!, params.id!);
  const offset = Number(query.get("offset"));
  if (offset !== upload.received)
    return ok({ detail: `Expected the piece at ${upload.received}.` }, { received: upload.received }, 409);
  upload.received = Math.min(upload.size, upload.received + Number(body.size ?? 0));
  return ok(shownUpload(upload));
});
route("DELETE", "/instances/:name/imports/:id", ({ params }) => {
  needOn(params.name!, "instances.restore");
  uploads.delete(uploadOf(params.name!, params.id!).id);
  return none();
});
/** Something a site's backup is without, as the panel says it (frameworks/frappe/incoming.py). */
const LACKING: Partial<Record<SitePart, [code: string, text: string]>> = {
  "site_config.json": [
    "config",
    "The site_config backup was not given. Without the key, passwords saved in the site (of e-mail accounts and other services) cannot be read and have to be entered again. People's own passwords are not affected.",
  ],
  "files.tar": [
    "public_files",
    "The archive of the public files was not given: attachments and pictures kept there will be missing.",
  ],
  "private-files.tar": [
    "private_files",
    "The archive of the private files was not given: attachments and pictures kept there will be missing.",
  ],
};
function importSite(instance: Instance, upload: DemoUpload, body: Record<string, unknown>, production: boolean) {
  const given = [upload, ...((body.uploads as string[] | undefined) ?? []).map((id) => uploadOf(instance.name, id))];
  const parts = given.map((one) => one.format);
  if (!parts.includes("database.sql.gz"))
    throw new Problem(400, "The database is missing. Add the file that ends in -database.sql.gz.");
  const missing = SITE_PARTS.filter((part) => !parts.includes(part)).map((part) => {
    const [code, text] = LACKING[part]!;
    return { code: code === "config" && !production ? "config_only" : code, text };
  });
  if (missing.length && body.accept_missing !== true)
    throw new ProblemWith(409, missing.map((one) => one.text).join(" "), { code: "incomplete_backup", missing });
  given.forEach((one) => uploads.delete(one.id));
  record(ME, "import started" + (production ? " (production)" : ""), {
    instance: instance.name,
    detail: `${upload.file_name} with ${given.length - 1} more`,
  });
  return accepted(
    startJob({
      instance: instance.name,
      action: "Import a database",
      kind: "restore",
      steps: erpnext.STEPS.importing(production),
      seconds: 2.2,
      status: "busy",
      notes: [
        {
          text: production
            ? "Nothing in the imported data was switched off: it sends e-mail, and runs its timed jobs when they were on."
            : "What reaches out was switched off before the instance started, as in a copy of production.",
          level: "info",
        },
      ],
      onDone: () => {
        keepBefore(instance);
        wake(instance);
      },
    }),
  );
}
route("POST", "/instances/:name/imports/:id/restore", ({ params, body }) => {
  needOn(params.name!, "instances.restore");
  const instance = instanceOf(params.name!);
  const upload = uploadOf(params.name!, params.id!);
  const production = instance.stage === "production";
  if (production && (body.confirm_production !== true || body.confirm_stage !== "production"))
    throw new Problem(400, 'This is a production instance: confirm, and type "production", to replace its database.');
  if (upload.received !== upload.size) throw new Problem(400, "The upload is not complete yet.");
  if (!instance.odoo) return importSite(instance, upload, body, production);
  if (/odoo-?1[0-6]/i.test(upload.file_name))
    throw new Problem(
      400,
      `This dump is of an older Odoo, and this instance runs Odoo ${odooOf(instance).version}. Import it into an instance of that version, then upgrade it.`,
    );
  const neutralize = body.neutralize === undefined ? !production : body.neutralize === true;
  uploads.delete(upload.id);
  record(ME, "database import started" + (production ? " (production)" : ""), {
    instance: instance.name,
    detail: `${upload.file_name}, neutralise: ${neutralize ? "yes" : "no"}`,
  });
  return accepted(
    startJob({
      instance: instance.name,
      action: "Import a database",
      kind: "restore",
      steps: [
        "Checking the file",
        "Stopping Odoo",
        "Saving the current state first",
        `Importing ${upload.file_name}`,
        ...(neutralize ? ["Neutralising the imported data"] : []),
        "Starting Odoo",
      ],
      seconds: 2.2,
      status: "busy",
      notes: [
        { text: `The dump is of Odoo ${odooOf(instance).version}.`, level: "info" },
        ...(neutralize
          ? []
          : [
              {
                text: "The imported data was not neutralised: it may send e-mail and run scheduled actions.",
                level: "warning" as const,
              },
            ]),
        { text: "Users keep their passwords from the dump. Use Connect as to sign in as any of them.", level: "info" },
      ],
      onDone: () => {
        const now = Date.now();
        const before = addBackup(instance, "before-restore", now);
        for (const old of backups.filter(
          (b) => b.instance === instance.name && b.kind === "before-restore" && b.file !== before.file,
        ))
          backups.splice(backups.indexOf(old), 1);
        instance.rollback = {
          backups: [before.file],
          taken_at: iso(now)!,
          until: iso(now + Number(setting("rollback_hours")) * HOUR)!,
        };
        wake(instance);
      },
    }),
  );
});

// The guided move from Odoo.sh (odoosh-move.ts): the file is an upload of the branch's instance (above), the import a
// simulated job. Everything needs instances.restore in the project, and in the branch for a step on a branch.
const moveOf = (id: string, permission: Permission = "instances.restore", branch?: string) => {
  const project = projectOf(id);
  needInProject(project, permission, branch);
  return project;
};
route("GET", "/projects/:id/odoosh-move", ({ params }) => {
  const project = moveOf(params.id!);
  return ok(odooshMove.listMoves(project), { checklist: odooshMove.CHECKLIST });
});
route("POST", "/projects/:id/odoosh-move", ({ params }) => created(odooshMove.plan(moveOf(params.id!))));
route("GET", "/projects/:id/odoosh-move/:move", ({ params }) => ok(odooshMove.find(moveOf(params.id!), params.move!)));
route("POST", "/projects/:id/odoosh-move/:move/step", ({ params, body }) => {
  const project = moveOf(params.id!);
  const branch = String(body.branch ?? "");
  const found = odooshMove.find(project, params.move!);
  const step = found.steps.find((s) => s.branch === branch);
  if (!step) throw new Problem(404, "This project has no such branch in the move.");
  needInProject(project, "instances.restore", branch);
  const id = params.move!;
  switch (body.action) {
    case "file": {
      const upload = uploads.get(String(body.upload ?? ""));
      if (!upload || upload.instance !== step.instance)
        throw new Problem(404, "This upload does not exist (any more). Upload the file again.");
      if (upload.received !== upload.size) throw new Problem(400, "The upload is not complete yet.");
      return ok(
        odooshMove.attachFile(project, id, branch, { upload: upload.id, name: upload.file_name, size: upload.size }),
      );
    }
    case "stage":
      return ok(odooshMove.setStage(project, id, branch, String(body.stage ?? "")));
    case "skip":
      return ok(odooshMove.skip(project, id, branch));
    case "recheck":
      return ok(odooshMove.recheck(project, id, branch));
    case "import": {
      const started = odooshMove.beginImport(project, id, branch, body.neutralize);
      const file = started.file!;
      uploads.delete(file.upload);
      startJob({
        instance: step.instance!,
        action: "Import a database",
        kind: "restore",
        steps: [
          "Checking the file",
          "Saving the current state first",
          "Stopping Odoo",
          `Importing ${file.name}`,
          ...(started.neutralize ? ["Neutralising the imported data"] : []),
          "Starting Odoo",
        ],
        seconds: 2.2,
        status: "busy",
        onDone: () => odooshMove.importDone(started),
      });
      return ok(odooshMove.find(project, id));
    }
    default:
      throw new Problem(400, "The action is one of: file, stage, skip, import, recheck.");
  }
});
route("POST", "/projects/:id/odoosh-move/:move/enterprise-check", ({ params }) =>
  ok(odooshMove.checkEnterprise(moveOf(params.id!), params.move!)),
);
route("POST", "/projects/:id/odoosh-move/:move/confirm-production", ({ params, body }) =>
  ok(odooshMove.confirmProduction(moveOf(params.id!), params.move!, body.confirm_stage)),
);
route("POST", "/projects/:id/odoosh-move/:move/checklist", ({ params, body }) =>
  ok(odooshMove.tick(moveOf(params.id!), params.move!, body.item, body.done)),
);
route("POST", "/projects/:id/odoosh-move/:move/finish", ({ params }) =>
  ok(odooshMove.finish(moveOf(params.id!), params.move!)),
);
route("POST", "/projects/:id/odoosh-move/:move/cancel", ({ params }) =>
  ok(odooshMove.cancel(moveOf(params.id!), params.move!)),
);

route("GET", "/instances/:name/metrics", ({ params }) => {
  need("instances.view");
  needFigures();
  instanceOf(params.name!);
  return ok({ latest: currentMetrics().instances[params.name!], history: history().instances[params.name!] });
});

route("GET", "/instances/:name/metrics/history", ({ params, query }) => {
  need("instances.view");
  needFigures();
  const code = query.get("range") ?? "1h";
  if (!isRange(code)) throw new Problem(400, "range must be one of 1h, 6h, 24h, 2d, 7d, 30d.");
  instanceOf(params.name!);
  return ok(rangeHistory(params.name!, code));
});

const DEFAULTS = (stage: Stage) => ({
  delete_after_days:
    stage === "production"
      ? 0
      : stage === "staging"
        ? Number(setting("staging_delete_after_days"))
        : Number(setting("delete_after_days")),
  auto_update: stage === "production" ? Boolean(setting("production_auto_update")) : Boolean(setting("auto_update")),
  auto_upgrade: Boolean(setting("auto_upgrade")),
  auto_pause: stage === "production" ? false : Boolean(setting("auto_pause")),
});

function productionInfo() {
  const limit = Number(setting("max_production_instances") ?? 0);
  const names = [...instances.values()].filter((i) => i.stage === "production").map((i) => i.name);
  return {
    limit,
    instances: names,
    refusal:
      limit && names.length >= limit
        ? `At most ${limit} production instances: ${names.join(", ")} ${names.length === 1 ? "is" : "are"} in production already. Move one out of production first, or raise the limit in Settings.`
        : null,
  };
}

const NOT_OFFERED = "This panel does not offer that framework for new instances. GET /frameworks lists what it offers.";

function planName(repo: string, branch: string, custom: string, version: string, edition: string, runs = "odoo") {
  let base: string;
  if (custom) base = slug(custom);
  else if (!repo && version) base = [runs, slug(version), slug(edition), hex(4)].filter(Boolean).join("-");
  else
    base = [
      slug(
        findRepo(repo)?.name ??
          repo
            .split("/")
            .pop()
            ?.replace(/\.git$/, "") ??
          "",
      ),
      slug(branch),
    ]
      .filter(Boolean)
      .join("-");
  base = base.slice(0, 28).replace(/-+$/, "") || runs;
  let name = base;
  for (let n = 2; instances.has(name); n++) name = `${base.slice(0, 26).replace(/-+$/, "")}-${n}`;
  return name;
}

route("GET", "/instance-plan", ({ query }) => {
  need("instances.create");
  const stage = (query.get("stage") as Stage) || "development";
  const other = query.get("framework") === erpnext.FRAPPE;
  if (other && !erpnext.offered()) throw new Problem(400, NOT_OFFERED);
  const name = planName(
    query.get("repo") ?? "",
    query.get("branch") ?? "",
    query.get("name") ?? "",
    query.get("version") ?? "",
    query.get("edition") ?? "",
    other ? (query.get("apps")?.split(",").includes("erpnext") === false ? "frappe" : "erpnext") : "odoo",
  );
  return ok({
    name,
    database: other ? "" : name.replace(/-/g, "_"),
    login: "admin",
    defaults: DEFAULTS(stage),
    stage_defaults: {
      development: DEFAULTS("development"),
      staging: DEFAULTS("staging"),
      production: DEFAULTS("production"),
    },
    production: productionInfo(),
    ...(fleet.choices() ? { servers: fleet.choices() } : {}),
    engines: ["docker", "kubernetes"],
  });
});
/** Whether the new instance `name` may keep the data of `source`'s backup (keep-data.ts), in the project it goes to. */
function mayKeepData(source: string, name: string, repo: string, project: string, stage: Stage) {
  const known = findRepo(repo);
  const id = known && PROJECT_NAMES[known.name] ? known.name : project || null;
  const found = id ? projects.get(id) : undefined;
  const masked = found ? maskingView(found).enabled : setting("staging_mask_personal_data") === true;
  return keepDataOffer(source, name, id, stage, masked);
}
route("GET", "/instance-plan/keep-data", ({ query }) => {
  need("instances.restore");
  need("backups.manage");
  const backup = backups.find((b) => b.file === query.get("file"));
  if (!backup) throw new Problem(404, "This backup does not exist.");
  const repo = query.get("repo") ?? "";
  const name =
    query.get("name") ||
    planName(repo, query.get("branch") ?? "", "", query.get("version") ?? "", query.get("edition") ?? "");
  const stage = (query.get("stage") as Stage) || "development";
  return ok(mayKeepData(backup.instance, name, repo, query.get("project") ?? "", stage));
});
route("GET", "/instance-quota", () => {
  need("instances.view");
  return ok({
    instances: instances.size,
    max_instances: null,
    own_instances: [...instances.values()].filter((i) => i.created_by === ME).length,
    max_instances_per_user: null,
    running: [...instances.values()].filter((i) => !ASLEEP.includes(i.status) && i.status !== "creating").length,
    running_production: [...instances.values()].filter(
      (i) => !ASLEEP.includes(i.status) && i.status !== "creating" && i.stage === "production",
    ).length,
    running_own: [...instances.values()].filter(
      (i) => i.created_by === ME && i.stage !== "production" && !ASLEEP.includes(i.status) && i.status !== "creating",
    ).length,
    max_running: Number(setting("max_running_instances")) || null,
    max_running_own: Number(setting("max_running_non_production_per_user")) || null,
    cooldown_minutes: null,
    next_creation_at: null,
  });
});
route("GET", "/frameworks", () => {
  need("instances.view");
  return ok(erpnext.frameworks(DEMO_VERSIONS));
});
route("GET", "/frameworks/:id/apps", ({ params, query }) => {
  need("instances.create");
  return ok(erpnext.offeredApps(params.id!, query.get("version") ?? ""));
});
route("GET", "/instances/:name/releases", ({ params }) => {
  needOn(params.name!, "instances.update");
  return ok(erpnext.newerReleases(instanceOf(params.name!)));
});
route("GET", "/versions", () => ok(DEMO_VERSIONS.map((version) => ({ version, enterprise: true }))));

route("GET", "/repositories/modules", ({ query }) => {
  need("instances.create");
  return ok(repositoryModules(query.get("url") ?? "", query.get("branch") || "main"));
});
route("GET", "/odoo-apps", ({ query }) => {
  need("instances.create");
  const versions = [
    ...new Set(
      query
        .getAll("version")
        .flatMap((v) => v.split(","))
        .map((v) => v.trim())
        .filter(Boolean),
    ),
  ];
  const max = Number(setting("apps_max_versions") ?? 10);
  if (versions.length > max) throw new Problem(400, `Name at most ${max} Odoo versions (APPS_MAX_VERSIONS).`);
  const edition = query.get("edition") ?? "community";
  const shown = versions.length > 1 ? odooAppsFor(versions, edition) : odooApps(versions[0] ?? "", edition);
  return ok(shown, { max_modules: maxModules(), max_versions: max });
});

// ---------------------------------------------------------------- restore to a new instance (web/v1/restore_copy.py)
route("GET", "/instances/:name/restore-to-new", ({ params }) => {
  needOn(params.name!, "instances.restore");
  return ok(restoreTargets(instanceOf(params.name!)));
});
route("POST", "/instances/:name/restore-to-new", ({ params, body }) => {
  needOn(params.name!, "instances.restore");
  const source = instanceOf(params.name!);
  const found = restoreTargets(source);
  if (!found.available) throw new Problem(409, found.reason ?? "Not available.");
  const file = String(body.file ?? "");
  if (!file) throw new Problem(400, "Choose the backup to restore.");
  if (!backups.some((b) => b.file === file)) throw new Problem(404, "This backup does not exist.");
  const branch = String(body.branch ?? "") || found.branch;
  const target = found.branches.find((b) => b.name === branch);
  if (!target)
    throw new Problem(
      400,
      `${branch}: a backup goes into a new instance of the instance's own branch, or of a branch whose stage RESTORE_TO_NEW_STAGES names.`,
    );
  if (target.problem) throw new Problem(409, target.problem);
  if (target.stage === "production" && body.confirm_production !== true)
    throw new Problem(
      400,
      `The new instance would be a production instance of ${branch}: confirm it ("confirm_production": true).`,
    );
  need("instances.create");
  const answer = createInstance(
    {
      repo: source.git.repository ?? "",
      branch,
      version: odooOf(source).version,
      edition: odooOf(source).edition,
      stage: target.stage,
      name: String(body.name ?? "").trim() || found.name,
      from_backup: file,
      install_modules: false,
    },
    { project: source.project?.id },
  );
  record(ME, "Restore to a new instance", { instance: source.name, detail: `${file} -> ${branch} (${target.stage})` });
  return answer;
});

route("POST", "/instances", ({ body }) => {
  need("instances.create", "/api/v1/instances");
  return body.framework && body.framework !== "odoo" ? createWithApps(body) : createInstance(body);
});

/** Why a new instance cannot run now: it waits in the queue for capacity (CAPACITY_QUEUE), or is refused. */
function overCapacity(name: string, stage: Stage): Answer | null {
  if (stage === "production") return null;
  // MAX_RUNNING_INSTANCES and MAX_RUNNING_NON_PRODUCTION_PER_USER (production is never refused)
  const runs = (i: Instance) => !ASLEEP.includes(i.status) && i.status !== "creating";
  const total = [...instances.values()].filter(runs).length;
  const limit = Number(setting("max_running_instances")) || 0;
  if (limit && total >= limit && queueOn()) return queued("create", name, stage);
  if (limit && total >= limit)
    throw new Problem(
      403,
      `This server runs at most ${limit} ${limit === 1 ? "instance" : "instances"} at once and ${total} ${total === 1 ? "is" : "are"} running or starting. Pause one first.`,
    );
  const own = Number(setting("max_running_non_production_per_user")) || 0;
  const mine = [...instances.values()].filter((i) => runs(i) && i.created_by === ME && i.stage !== "production").length;
  if (own && mine >= own && queueOn()) return queued("create", name, stage);
  if (own && mine >= own)
    throw new Problem(
      403,
      `You have ${mine} of your ${own} ${own === 1 ? "running instance" : "running instances"} (not counting production) running or starting. Pause one of yours first.`,
    );
  return null;
}

/** What every new instance is checked for: its name, the memory it reserves and the production limit. */
function refuseNew(custom: string, stage: Stage) {
  if (custom && !/^[a-z][a-z0-9-]{1,39}$/.test(custom))
    throw new Problem(400, "A name has 2 to 40 lower-case letters, digits and dashes, and starts with a letter.");
  if (custom && instances.has(custom)) throw new Problem(409, `An instance named ${custom} exists already.`);
  const overMemory = creationRefusal(stage); // the memory it reserves (RESOURCES_RESERVATION_CHECK)
  if (overMemory) throw new Problem(409, overMemory);
  if (stage === "production" && productionInfo().refusal) throw new Problem(409, productionInfo().refusal!);
}

/** The project of a new instance without a repository: one that exists and runs the same, or a new one. */
function projectForNew(body: Record<string, unknown>, custom: string, framework?: string): string {
  const chosen = String(body.project ?? "");
  if (chosen) {
    const found = projects.get(chosen);
    if (!found?.plain || found.framework !== framework)
      throw new Problem(404, "Choose one of your projects without a repository, or give a name to make a new one.");
    return chosen;
  }
  const wanted = String(body.new_project ?? "").trim() || custom || "New project";
  if ([...projects.values()].some((p) => p.name.toLowerCase() === wanted.toLowerCase()))
    throw new Problem(409, `Another project is already called \u201c${wanted}\u201d. Choose another name.`);
  const id = slug(wanted) || "project";
  PROJECT_NAMES[id] = wanted;
  projects.set(id, plainProject(id, wanted, framework));
  return id;
}

type AppProject = DemoProject & { code: ProjectCode };

/** A new ERPNext instance (web/v1/instances.py _create_with_apps): from its apps, or a safe copy of a production one. */
function createWithApps(body: Record<string, unknown>, of?: { project: AppProject; branch: string }): Answer {
  if (body.framework !== erpnext.FRAPPE || !erpnext.offered()) throw new Problem(400, NOT_OFFERED);
  const given = ["repo", "branch", "edition", "demo", "install_modules", "modules", "starter_data", "from_backup"];
  const wrong = given.filter((key) => body[key]);
  if (wrong.length) throw new Problem(400, `A new ERPNext instance cannot be given: ${wrong.join(", ")}.`);
  const stage = (body.stage ?? "development") as Stage;
  let source: Instance | null = null;
  if (body.copy_of) {
    source = instanceOf(String(body.copy_of));
    needOn(source.name, "instances.restore");
    if (body.apps || body.version)
      throw new Problem(400, "A copy has the version and the apps of production: leave out version and apps.");
    if (runsOdoo(source)) throw new Problem(409, `${source.name} runs something else.`);
    if (source.stage !== "production")
      throw new Problem(409, `${source.name} is not a production instance: only production is copied.`);
    if (stage === "production") throw new Problem(400, "A copy of production is a staging or a development instance.");
  }
  const version = source ? versionOf(source) : String(body.version ?? "");
  if (!erpnext.VERSIONS.includes(version)) throw new Problem(400, "Choose a version of ERPNext from the list.");
  if (body.auto_update || body.auto_upgrade)
    throw new Problem(
      400,
      `Instances of ERPNext do not update by themselves yet: send ${body.auto_update ? "auto_update" : "auto_upgrade"} false or leave it out.`,
    );
  if (body.server && body.server !== "main") throw new Problem(400, "ERPNext instances run on the main server only.");
  const apps = of
    ? appBranches.appsFor(of.project, of.branch, source)
    : source
      ? (source.apps ?? [])
      : erpnext.chosenApps(body.apps, version);
  const custom = String(body.name ?? "").trim();
  const name =
    custom || planName(of ? repoUrl(of.project.repo!.name) : "", of?.branch ?? "", "", version, "", "erpnext");
  const waits = overCapacity(name, stage);
  if (waits) return waits;
  refuseNew(custom, stage);
  const project = of
    ? of.project.id
    : source?.project && !body.project && !body.new_project
      ? source.project.id
      : projectForNew(body, custom, erpnext.FRAPPE);
  if (of && stage === "production") {
    const limit = Number(setting("project_production_branches") ?? 1);
    const others = branchList(of.project).filter((b) => b.stage === "production" && b.name !== of.branch);
    if (limit && others.length >= limit)
      throw new Problem(409, `${of.project.name} has a production branch already: ${others[0]!.name}.`);
  }
  const defaults = DEFAULTS(stage);
  const now = Date.now();
  const production = stage === "production";
  const instance = erpnext.blank(name, version, stage, project, ME, now, {
    auto_pause: !production && Boolean(body.auto_pause ?? defaults.auto_pause),
    delete_after_days: production ? 0 : Number(body.delete_after_days ?? defaults.delete_after_days),
  });
  if (of) erpnext.onBranch(instance, repoUrl(of.project.repo!.name), of.branch);
  fleet.placeNew(instance, undefined);
  instances.set(name, instance);
  profiles.set(name, newProfile(name, production));
  const disk = source?.disk ?? { database_bytes: 277 * 1024 ** 2, files_bytes: 6 * 1024 ** 2 };
  const job = startJob({
    instance: name,
    action: "Create instance",
    kind: "create",
    steps: source ? erpnext.STEPS.copy(source.name, !!of) : erpnext.STEPS.create,
    seconds: 2.6,
    status: "creating",
    notes: [...(source ? [erpnext.copyNote(source.name)] : []), erpnext.codeNote(apps)].map((text) => ({
      text,
      level: "info",
    })),
    onDone: () => {
      erpnext.ready(instance, apps, of?.branch);
      instance.disk = { ...disk };
      if (source) erpnext.markCopy(instance, source.name, now);
      const days = instance.settings.delete_after_days;
      instance.expires_at = days ? iso(now + days * DAY) : null;
      wake(instance);
    },
  });
  instance.current_job = { ...reference(job), steps: [] };
  announce(instance);
  return {
    status: 202,
    body: { data: job },
    headers: { Location: `/api/v1/jobs/${job.id}`, "Content-Location": `/api/v1/instances/${name}` },
  };
}

/** A new instance as POST /instances makes it; `extra` for an instance of a project's branch (the project, the
 *  production instance a staging one copies). */
function createInstance(
  body: Record<string, unknown>,
  extra: {
    project?: string;
    fromProduction?: Instance | null;
    upgradeOf?: { source: Instance; target: string; method: UpgradeMethod; onDone: () => void };
  } = {},
): Answer {
  const repo = String(body.repo ?? "").trim();
  const branch = String(body.branch ?? "main") || "main";
  const version = String(body.version ?? "19.0");
  const edition = body.edition === "enterprise" ? "enterprise" : "community";
  const stage = (
    ["production", "staging", "development"].includes(String(body.stage)) ? body.stage : "development"
  ) as Stage;
  const custom = String(body.name ?? "").trim();
  const waits = overCapacity(custom || `odoo-${version.replace(".0", "")}-${edition}-new`, stage);
  if (waits) return waits;
  refuseNew(custom, stage);
  const chosenModules = checkModules(body.modules) ?? []; // Odoo apps and others, with the repository's (install_modules)
  const fromBackup = body.from_backup ? backups.find((b) => b.file === body.from_backup) : null;
  if (body.from_backup && !fromBackup) throw new Problem(404, "This backup does not exist.");
  const name = custom || planName(repo, branch, "", version, edition);
  const keepData = body.keep_data === true;
  if (keepData && !fromBackup) throw new Problem(400, '"keep_data" goes with "from_backup".');
  if (keepData) {
    const offer = mayKeepData(fromBackup!.instance, name, repo, String(body.project ?? ""), stage);
    if (!offer.offered) throw new Problem(409, offer.reason!);
  }
  const known = findRepo(repo);
  const defaults = DEFAULTS(stage);
  const now = Date.now();
  const deleteAfter = stage === "production" ? 0 : Number(body.delete_after_days ?? defaults.delete_after_days);
  let projectId = extra.project ?? (known && PROJECT_NAMES[known.name] ? known.name : null);
  if (!repo && !projectId) {
    // plain Odoo lives in a plain project: one that exists, or a new one made with the instance
    projectId = projectForNew(body, custom);
    Object.assign(projects.get(projectId)!, body.project ? {} : { version, edition });
  }
  if (stage === "production" && projectId) {
    const found = projects.get(projectId);
    const limit = Number(setting("project_production_branches") ?? 1);
    const others = found ? branchList(found).filter((b) => b.stage === "production" && b.name !== branch) : [];
    if (found && limit && others.length >= limit)
      throw new Problem(
        409,
        `${found.name} may have ${limit} production ${limit === 1 ? "branch" : "branches"}, and ${others.map((b) => b.name).join(", ")} is in production already.`,
      );
  }
  const instance: Instance = {
    name,
    status: "creating",
    stage,
    project: projectId ? projectReference(projectId) : null,
    url: null,
    odoo: { version, edition, database: name.replace(/-/g, "_") },
    source: repo ? "repository" : "plain",
    git: {
      repository: repo ? (known ? repoUrl(known.name) : repo) : null,
      branch: repo ? branch : null,
      branch_deleted_on_github: false,
      commit: null,
    },
    settings: {
      auto_update: !!repo && Boolean(body.auto_update ?? defaults.auto_update),
      auto_upgrade: !!repo && defaults.auto_upgrade,
      auto_pause: stage !== "production" && Boolean(body.auto_pause ?? defaults.auto_pause),
      delete_after_days: deleteAfter,
    },
    usage: { cpu_percent: 0, memory_bytes: 0 },
    uptime: null,
    gateway_error: null,
    drift: null,
    update_failure: null,
    created_at: iso(now),
    last_visit_at: null,
    pauses_at: null,
    expires_at: null,
    current_job: null,
    created_by: ME,
    from_backup: fromBackup
      ? { file: fromBackup.file, instance: fromBackup.instance, taken_at: iso(fromBackup.created * 1000) }
      : null,
    disk: { database_bytes: null, files_bytes: null },
    recent_commits: [],
    submodules: [],
    rollback: null,
  };
  fleet.placeNew(instance, body.server);
  instances.set(name, instance);
  profiles.set(name, newProfile(name, stage === "production"));
  const withRepository = body.install_modules !== false;
  let steps = CREATE_STEPS(instance, withRepository && !chosenModules.length);
  if (chosenModules.length) {
    // one run: the repository's modules and the chosen ones
    const own = repo && withRepository ? (known?.modules ?? []) : [];
    const count = new Set([...own, ...chosenModules]).size;
    const at = steps.findIndex((s) => s.startsWith("Creating the Odoo")) + 1;
    steps = [...steps.slice(0, at), `Installing the chosen modules (${count})`, ...steps.slice(at)];
  }
  if (extra.fromProduction) {
    const at = steps.findIndex((s) => s.startsWith("Creating the Odoo"));
    steps = [
      `Copying the data of ${extra.fromProduction.name} (production)`,
      ...steps.slice(0, at),
      `Loading the backup of ${extra.fromProduction.name} into database ${odooOf(instance).database}`,
      "Neutralising the copied data",
      "Setting the admin password",
      ...steps.slice(at + 1),
    ];
    addBackup(extra.fromProduction, "staging-copy", Date.now());
  }
  if (extra.upgradeOf) {
    const { source, target, method } = extra.upgradeOf;
    const at = steps.findIndex((s) => s.startsWith("Creating the Odoo"));
    steps = [
      `Backing up ${source.name}`,
      ...steps.slice(0, at),
      `Loading the backup of ${source.name} into database ${odooOf(instance).database}`,
      `Upgrading the copy to Odoo ${target} (${method === "enterprise" ? "Odoo's upgrade service" : "OpenUpgrade"})`,
      "Neutralising the copied data",
      "Setting the admin password",
      ...steps.slice(at + 1),
    ];
    addBackup(source, "staging-copy", Date.now());
  }
  if (fromBackup) {
    const at = steps.findIndex((s) => s.startsWith("Creating the Odoo"));
    steps = [
      ...steps.slice(0, at),
      `Loading the backup of ${fromBackup.instance} into database ${odooOf(instance).database}`,
      ...(keepData ? [] : ["Neutralising the copied data"]),
      ...steps.slice(at + 1),
    ];
  }
  const job = startJob({
    instance: name,
    action: "Create instance",
    kind: "create",
    steps,
    seconds: steps.map((s) =>
      s.startsWith("Upgrading the copy")
        ? 7
        : s.startsWith("Creating the Odoo") || s.startsWith("Loading the backup")
          ? 4.5
          : s.startsWith("Installing")
            ? 3.5
            : 2,
    ),
    status: "creating",
    notes: extra.upgradeOf
      ? [
          {
            text: `${name} runs a neutralised copy of ${extra.upgradeOf.source.name} upgraded to Odoo ${extra.upgradeOf.target}. Test it; then upgrade production from ${extra.upgradeOf.source.name}'s Upgrade tab.`,
            level: "info",
          },
        ]
      : extra.fromProduction
        ? [
            {
              text: `The data comes from ${extra.fromProduction.name} (production) and was neutralised: it sends no e-mail and runs no scheduled actions; payment providers are off.`,
              level: "info",
            },
          ]
        : fromBackup && keepData
          ? [
              {
                text: `The data of ${name} was kept as it is, as asked: its scheduled actions and integrations work as they did.${stage === "production" ? " Its e-mail goes out." : ""}`,
                level: "warning",
              },
            ]
          : fromBackup
            ? [
                {
                  text: `The backup of ${fromBackup.instance} was neutralised: outgoing mail, scheduled actions and integrations are off.`,
                  level: "info",
                },
              ]
            : [],
    onDone: () => {
      const commits = known ? commitsOf(known, known.branches.includes(branch) ? branch : known.defaultBranch) : [];
      const head = commits[0];
      instance.status = "online";
      instance.managed_name = managedName(name, repo ? branch : null, instance.stage);
      instance.url = instance.managed_name?.url ?? instanceUrl(name);
      instance.git.commit = head
        ? { sha: head.sha, subject: head.subject, author: head.author, age: ageText(Date.parse(head.when)) }
        : repo
          ? { sha: hex(7), subject: "Initial commit", author: "you", age: "1 minute ago" }
          : null;
      instance.recent_commits = commits;
      instance.last_visit_at = iso(Date.now());
      instance.pauses_at = instance.settings.auto_pause ? iso(Date.now() + Number(setting("idle_hours")) * HOUR) : null;
      instance.expires_at = deleteAfter ? iso(now + deleteAfter * DAY) : null;
      instance.disk = { database_bytes: 96 * 1024 ** 2, files_bytes: 12 * 1024 ** 2 };
      profiles.get(name)!.since = Date.now();
      extra.upgradeOf?.onDone();
    },
  });
  instance.current_job = { ...reference(job), steps: [] };
  announce(instance);
  return {
    status: 202,
    body: { data: job },
    headers: { Location: `/api/v1/jobs/${job.id}`, "Content-Location": `/api/v1/instances/${name}` },
  };
}

route("PATCH", "/instances/:name", ({ params, body }) => {
  needOn(params.name!, "instances.operate");
  const instance = instanceOf(params.name!);
  if (instance.status === "creating")
    throw new Problem(409, "This instance is still being created. Try again when its creation has finished.");
  const s = instance.settings;
  if (body.stage && body.stage !== instance.stage) {
    needOn(instance.name, "projects.manage"); // as moving its branch
    const stage = body.stage as Stage;
    if (instance.stage === "production" && !body.confirm_production)
      throw new Problem(400, 'Moving an instance out of production needs "confirm_production": true.');
    if (stage === "production") {
      const refusal = productionInfo().refusal;
      if (refusal) throw new Problem(409, refusal);
      s.delete_after_days = 0;
      s.auto_pause = false;
      instance.expires_at = null;
      instance.pauses_at = null;
    }
    record(ME, "instance stage changed", { instance: instance.name, detail: `${instance.stage} -> ${stage}` });
    instance.stage = stage;
    markPending(instance.name); // its containers keep the old weights until it restarts
  }
  for (const key of ["auto_update", "auto_upgrade", "auto_pause"] as const) {
    if (typeof body[key] === "boolean") {
      if (key === "auto_pause" && body[key] && instance.stage === "production")
        throw new Problem(409, "A production instance is never paused automatically.");
      if (key !== "auto_pause" && body[key] && instance.source === "plain")
        throw new Problem(
          409,
          runsOdoo(instance)
            ? `${instance.name} runs plain Odoo without a GitHub repository: it has no code to update. Connect a repository to it first.`
            : `${instance.name} runs ERPNext: it does not update by itself yet.`,
        );
      s[key] = body[key] as boolean;
    }
  }
  if (typeof body.delete_after_days === "number") {
    if (body.delete_after_days && instance.stage === "production")
      throw new Problem(409, "A production instance is never deleted automatically.");
    s.delete_after_days = body.delete_after_days;
    instance.expires_at = s.delete_after_days
      ? iso(Date.parse(instance.created_at!) + s.delete_after_days * DAY)
      : null;
  }
  instance.pauses_at =
    s.auto_pause && instance.status === "online" ? iso(Date.now() + Number(setting("idle_hours")) * HOUR) : null;
  record(ME, "instance settings changed", {
    instance: instance.name,
    detail: Object.keys(body)
      .filter((k) => k !== "confirm_production")
      .map((k) => `${k}: ${String(body[k])}`)
      .join(", "),
  });
  announce(instance);
  // an instance stopped at the end of its lifetime stays stopped when the server cannot run one more: the answer says why
  // (the demo's one stopped instance is that case; every other instance answers as before)
  if (typeof body.delete_after_days === "number" && instance.expired_at && body.delete_after_days)
    return ok(full(instance), {
      restart: `The lifetime was extended, but ${instance.name} stays stopped. This server runs at most 8 instances at once and 8 are running or starting. Pause one first.`,
    });
  return ok(full(instance));
});

const ACTIONS: Record<string, [title: string, kind: string, permission: Permission]> = {
  update: ["Get latest code", "update", "instances.update"],
  "update-submodules": ["Update submodules", "update", "instances.update"],
  "refresh-copy": ["Refresh from production", "restore", "instances.restore"],
  restart: ["Restart", "restart", "instances.update"],
  start: ["Start", "wake", "instances.update"],
  "add-submodule": ["Add submodule", "submodule", "instances.update"],
  pause: ["Pause", "pause", "instances.operate"],
  "switch-off": ["Switch off", "stop", "instances.operate"],
  upgrade: ["Upgrade modules", "upgrade", "instances.operate"],
  "remove-submodule": ["Remove submodule", "submodule", "instances.operate"],
  "switch-branch": ["Switch branch", "update", "instances.operate"],
  "connect-repository": ["Connect a repository", "update", "instances.operate"],
  backup: ["Back up", "backup", "instances.operate"],
  "update-images": ["Update Odoo", "update", "instances.operate"],
  repair: ["Restore the panel's configuration", "repair", "instances.operate"],
  restore: ["Restore a backup", "restore", "instances.restore"],
  rollback: ["Roll back the restore", "restore", "instances.restore"],
  "restore-from-storage": ["Restore from backup storage", "restore", "instances.restore"],
  delete: ["Delete instance", "delete", "instances.delete"],
  "change-release": ["Change the release", "update", "instances.update"],
  unblock: ["Get it answering again", "restart", "instances.operate"],
  "install-modules": ["Install modules", "install", "instances.operate"],
};
const REPOSITORY_ACTIONS = ["update", "update-submodules", "switch-branch", "add-submodule", "remove-submodule"];
const PRODUCTION_CONFIRMED = [
  "pause",
  "switch-off",
  "restore",
  "restore-from-storage",
  "rollback",
  "switch-branch",
  "change-release",
  "unblock",
  "install-modules",
];

/** Apply now: the hold, the snapshot, the upgrade and the start; the instance then runs the new code. */
function applyUpgrade(instance: Instance, rehearsal: Job | undefined): Job {
  return startJob({
    instance: instance.name,
    action: "Apply the upgrade",
    kind: "update",
    steps: APPLY_STEPS,
    seconds: APPLY_SECONDS,
    status: "busy",
    ...applyHooks(rehearsal),
    onDone: () => {
      newCommit(instance);
      instance.update_failure = null;
      wake(instance);
    },
  });
}

function newCommit(instance: Instance) {
  const repo = findRepo(instance.git.repository);
  const pool = repo?.commits ?? [["Small fixes", "Karim"]];
  const [subject, author] = pool[Math.floor(Math.random() * pool.length)]!;
  const commit = {
    sha: hex(7),
    subject: subject.startsWith("Merge") ? subject : `${subject} (follow-up)`,
    author,
    when: iso(Date.now())!,
  };
  instance.recent_commits = [commit, ...(instance.recent_commits ?? [])].slice(0, 10);
  instance.git.commit = { sha: commit.sha, subject: commit.subject, author, age: "just now" };
}

/** The instance gets what is new on its branch: the commit it did not have yet, and one pushed just now. */
function newAppCommit(instance: Instance, project: AppProject, app: string) {
  const branch = instance.git.branch!;
  const waiting = commitsOf(project.repo!, branch).filter((c) => c.when > (instance.recent_commits?.[0]?.when ?? ""));
  instance.recent_commits = [...waiting, ...(instance.recent_commits ?? [])];
  newCommit(instance);
  appBranches.moveTo(instance, app, branch, instance.git.commit!.sha);
}

function wake(instance: Instance) {
  applied(instance.name);
  instance.unfinished_copy = null; // a rebuild or a restore finished it
  instance.status = "online";
  instance.last_visit_at = iso(Date.now());
  instance.pauses_at = instance.settings.auto_pause ? iso(Date.now() + Number(setting("idle_hours")) * HOUR) : null;
  const profile = profiles.get(instance.name)!;
  if (!Number.isFinite(profile.since) || profile.since > Date.now()) profile.since = Date.now();
}

function sleep(instance: Instance, status: "paused" | "switched_off") {
  instance.status = status;
  instance.pauses_at = null;
  profiles.get(instance.name)!.since = Number.POSITIVE_INFINITY;
}

/** The actions that are the same whatever the instance runs. */
function runCommon(
  instance: Instance,
  action: string,
  body: Record<string, unknown>,
  base: { instance: string; action: string; kind: string },
): Job {
  switch (action) {
    case "pause":
      return startJob({
        ...base,
        steps: ["Pausing to free server resources"],
        seconds: 2.5,
        status: "busy",
        onDone: () => sleep(instance, "paused"),
      });
    case "switch-off":
      return startJob({
        ...base,
        steps: ["Switching off"],
        seconds: 2.5,
        status: "busy",
        onDone: () => sleep(instance, "switched_off"),
      });
    case "backup":
      return startJob({
        ...base,
        steps: ["Backing up the database and files"],
        seconds: 4,
        status: instance.status,
        onDone: () =>
          offsite.backupTaken(
            addBackup(
              instance,
              "manual",
              Date.now(),
              undefined,
              typeof body.comment === "string" ? body.comment.slice(0, 200) : undefined,
            ),
          ),
      });
    case "repair":
      return startJob({
        ...base,
        steps: ["Comparing the instance with the panel's configuration", "Putting the panel's configuration back"],
        status: "busy",
        onDone: () => {
          instance.drift = null;
          wake(instance);
        },
      });
    case "delete":
      return deleteInstance(instance, body);
  }
  throw new Problem(404, `Unknown action ${action}.`);
}

/** The snapshot a restore leaves behind, which Roll back puts back while it is kept (ROLLBACK_HOURS). */
function keepBefore(instance: Instance): string {
  const now = Date.now();
  const before = addBackup(instance, "before-restore", now);
  for (const old of backups.filter(
    (b) => b.instance === instance.name && b.kind === "before-restore" && b.file !== before.file,
  ))
    backups.splice(backups.indexOf(old), 1);
  instance.rollback = {
    backups: [before.file],
    taken_at: iso(now)!,
    until: iso(now + Number(setting("rollback_hours")) * HOUR)!,
  };
  return before.file;
}

/** The actions of an ERPNext instance that differ from Odoo's (instances/built_code.py). */
function runForApps(
  instance: Instance,
  action: string,
  body: Record<string, unknown>,
  base: { instance: string; action: string; kind: string },
  was: Instance["status"],
): Job {
  const note = (job: Job, text: string) => job.notes.push({ text, level: "info" });
  const awake = () => {
    wake(instance);
    if (was !== "online") sleep(instance, was as "paused");
  };
  switch (action) {
    case "restart":
      return startJob({ ...base, steps: erpnext.STEPS.restart, status: "starting", onDone: () => wake(instance) });
    case "start":
      if (capacity().blocked) throw new Problem(403, "This server runs as many instances as it may. Pause one first.");
      return startJob({ ...base, steps: erpnext.STEPS.start, status: "starting", onDone: () => wake(instance) });
    case "update": {
      const project = instance.project && projects.get(instance.project.id);
      if (project && appBranches.isAppProject(project) && instance.git.branch) {
        const { app } = project.code;
        return startJob({
          ...base,
          steps: erpnext.STEPS.latest,
          status: "busy",
          notes: [{ text: `New code: ${app} (${instance.git.branch}).`, level: "info" }],
          onStep: (_job, index) => {
            if (index === 1) addBackup(instance, "before-update", Date.now());
          },
          onDone: () => {
            newAppCommit(instance, project, app);
            instance.update_failure = null;
            awake();
          },
        });
      }
      // its apps are at releases, which do not move
      return startJob({
        ...base,
        steps: ["Building the newest code"],
        seconds: 3,
        status: instance.status,
        notes: [{ text: "Already up to date: there is nothing new.", level: "info" }],
      });
    }
    case "change-release": {
      const before = instance.apps ?? [];
      const apps = erpnext.moved(instance, body.releases);
      return startJob({
        ...base,
        steps: erpnext.STEPS.release,
        status: "busy",
        notes: [{ text: erpnext.changedNote(before, apps), level: "info" }],
        onStep: (_job, index) => {
          if (index === 1) addBackup(instance, "before-update", Date.now());
        },
        onDone: () => {
          instance.apps = apps;
          instance.update_failure = null;
          awake();
        },
      });
    }
    case "restore": {
      const file = body.file ? String(body.file) : full(instance).restorable_backup;
      const backup = backups.find((b) => b.file === file && b.instance === instance.name);
      if (!backup) throw new Problem(409, "There is no such backup of this instance to restore.");
      return startJob({
        ...base,
        steps: erpnext.STEPS.restore(backup.file),
        status: "busy",
        onFinish: (job) => {
          // what a restore saves first can be put back by Roll back; restoring that is a rollback itself
          if (backup.kind === "before-restore") instance.rollback = null;
          const kept =
            backup.kind === "before-restore"
              ? addBackup(instance, "before-rollback", Date.now()).file
              : keepBefore(instance);
          note(job, `The state before is kept as ${kept}`);
          note(job, `Restored ${backup.file}`);
        },
        onDone: () => wake(instance),
      });
    }
    case "refresh-copy": {
      const source = instances.get(erpnext.copyOf.get(instance.name) ?? "");
      if (!instance.safe_copy) throw new Problem(409, `${instance.name} is not a safe copy of a production instance.`);
      if (!source) throw new Problem(409, `The instance ${instance.name} is a copy of does not exist any more.`);
      const keeps = erpnext.keepsState();
      const project = instance.project && projects.get(instance.project.id);
      const app = project && appBranches.isAppProject(project) && instance.git.branch ? project : null;
      const own = app && instance.apps?.find((one) => one.name === app.code.app);
      const apps = (source.apps ?? []).map((one) => (own && one.name === own.name ? own : one));
      return startJob({
        ...base,
        steps: erpnext.STEPS.refresh(source.name, keeps, !!app),
        status: "busy",
        onFinish: (job) => {
          if (keeps) note(job, `The state before is kept as ${keepBefore(instance)}`);
          note(job, erpnext.copyNote(source.name));
          note(job, erpnext.codeNote(apps));
        },
        onDone: () => {
          instance.apps = apps.map((app) => ({ ...app }));
          if (source.disk) instance.disk = { ...source.disk };
          if (app) newAppCommit(instance, app, app.code.app);
          erpnext.markCopy(instance, source.name, Date.now());
          wake(instance);
        },
      });
    }
    case "rollback": {
      const file = instance.rollback?.backups[0];
      if (!file)
        throw new Problem(
          409,
          `There is nothing to roll back to: no restore in the last ${Number(setting("rollback_hours"))} hours, or the instance was rolled back already.`,
        );
      return startJob({
        ...base,
        steps: erpnext.STEPS.restore(file),
        status: "busy",
        onFinish: (job) => {
          note(job, `The state before is kept as ${addBackup(instance, "before-rollback", Date.now()).file}`);
          note(job, `Restored ${file}`);
        },
        onDone: () => {
          instance.rollback = null;
          wake(instance);
        },
      });
    }
  }
  return runCommon(instance, action, body, base);
}

function runAction(instance: Instance, action: string, body: Record<string, unknown>): Job {
  const [title, kind, permission] = ACTIONS[action] ?? [];
  if (!title) throw new Problem(404, `Unknown action ${action}.`);
  needOn(instance.name, permission!, `/api/v1/instances/${instance.name}/actions/${action}`);
  if (instance.status === "creating")
    throw new Problem(409, "This instance is still being created. Try again when its creation has finished.");
  if (instance.current_job)
    throw new Problem(
      409,
      `${instance.name} is busy with "${instance.current_job.action}". Try again when it has finished.`,
    );
  if (instance.unfinished_copy && ["start", "restart", "update"].includes(action))
    throw new Problem(409, `${instance.name} is not finished: restore a backup into it, or delete it.`);
  if (runsOdoo(instance) && instance.source === "plain" && REPOSITORY_ACTIONS.includes(action))
    throw new Problem(
      409,
      `${instance.name} runs plain Odoo without a GitHub repository: it has no code to update, no branch and no submodules. Connect a repository to it first.`,
    );
  // CONFIRM_PRODUCTION_RESTART (on by default): restarting production needs the flag too
  const asksProduction =
    PRODUCTION_CONFIRMED.includes(action) || (action === "restart" && setting("confirm_production_restart") !== false);
  if (instance.stage === "production" && asksProduction && !body.confirm_production)
    throw new Problem(400, `${instance.name} is a production instance: confirm with "confirm_production": true.`);
  const was = ASLEEP.includes(instance.status) ? instance.status : "online";
  const base = { instance: instance.name, action: title, kind: kind! };
  if (!runsOdoo(instance)) return runForApps(instance, action, body, base, was);
  // Get latest code on a production instance whose upgrades rehearse: the rehearsal, then Ready to apply
  if (action === "update" && upgradeFor(instance))
    return startJob({
      ...base,
      steps: REHEARSAL_STEPS,
      seconds: REHEARSAL_SECONDS,
      status: "online",
      ...rehearsalHooks(instance, () => applyUpgrade(instance, undefined)),
    });
  // Get latest code on an instance whose mode is seamless: the five phases instead of a restart
  if (action === "update" && seamlessFor(instance))
    return startJob({
      ...base,
      steps: SEAMLESS_STEPS,
      seconds: SEAMLESS_SECONDS,
      status: "online",
      ...seamlessHooks,
      onDone: () => {
        newCommit(instance);
        instance.update_failure = null;
        wake(instance);
      },
    });
  switch (action) {
    case "unblock":
    case "restart":
      return startJob({
        ...base,
        steps: ["Restarting Odoo", "Waiting for Odoo to be ready"],
        seconds: [2.5, 2],
        status: "starting",
        onDone: () => wake(instance),
      });
    case "start": {
      if (capacity().blocked) throw new Problem(403, "This server runs as many instances as it may. Pause one first.");
      return startJob({
        ...base,
        steps: ["Starting the database", "Starting Odoo", "Waiting for Odoo to be ready"],
        status: "starting",
        onDone: () => wake(instance),
      });
    }
    case "update":
    case "update-submodules":
      return startJob({
        ...base,
        switch: action === "update" ? restartReason(instance) : null,
        steps:
          action === "update"
            ? UPDATE_STEPS
            : [
                "Backing up the database and files before the update",
                "Moving the submodules to their latest version",
                "Upgrading modules: changed modules",
                "Restarting Odoo",
              ],
        status: "busy",
        onStart: () => addBackup(instance, "before-update", Date.now()),
        onDone: () => {
          newCommit(instance);
          instance.update_failure = null;
          wake(instance);
          if (was !== "online") sleep(instance, was as "paused");
        },
      });
    case "install-modules": {
      const modules = Array.isArray(body.modules) ? body.modules.map(String) : [];
      if (!modules.length) throw new Problem(400, "Choose at least one module.");
      instance.installing = { modules, stopping: false, backup: true };
      return startJob({
        ...base,
        steps: [
          "Checking which modules are installed",
          "Stopping Odoo",
          "Backing up the database and files before the installation",
          `Installing modules (${modules.length})`,
          "Starting Odoo",
        ],
        seconds: [1, 1.5, 3, 7, 2],
        status: "busy",
        onDone: () => {
          instance.installing = null;
          wake(instance);
        },
      });
    }
    case "upgrade": {
      const modules = String(body.modules ?? "all") || "all";
      return startJob({
        ...base,
        steps: [`Upgrading modules: ${modules}`, "Restarting Odoo"],
        seconds: [4, 2],
        status: "busy",
        onDone: () => wake(instance),
      });
    }
    case "switch-branch": {
      const branch = String(body.branch ?? "").trim();
      if (!branch) throw new Problem(400, "Choose a branch.");
      // production moved to another branch makes that branch production: as the production switch asks
      if (instance.stage === "production" && branch !== instance.git.branch) {
        if (instance.project) needInProject(projectOf(instance.project.id), "projects.manage", branch);
        confirmed();
      }
      return startJob({
        ...base,
        steps: [`Switching the code to branch ${branch}`, "Upgrading modules: changed modules", "Restarting Odoo"],
        status: "busy",
        context: { ...contextFor(instance), branch },
        onDone: () => {
          instance.git.branch = branch;
          instance.git.branch_deleted_on_github = false;
          const repo = findRepo(instance.git.repository);
          if (repo) instance.recent_commits = commitsOf(repo, branch);
          newCommit(instance);
          wake(instance);
        },
      });
    }
    case "connect-repository": {
      const repo = String(body.repo ?? "").trim();
      if (!repo) throw new Problem(400, "Enter the repository's address.");
      const branch = String(body.branch ?? "main") || "main";
      return startJob({
        ...base,
        steps: [
          `Downloading the code of ${repo.replace(/^https:\/\/github\.com\//, "")} (${branch})`,
          "Putting the code into the instance",
          ...(body.install_modules ? ["Installing the repository's modules (2)"] : []),
          "Restarting Odoo",
        ],
        status: "busy",
        onDone: () => {
          instance.source = "repository";
          instance.git.repository = repo;
          instance.git.branch = branch;
          const known = findRepo(repo);
          instance.recent_commits = known ? commitsOf(known, branch) : [];
          newCommit(instance);
          instance.settings.auto_update = true;
          instance.settings.auto_upgrade = true;
          wake(instance);
        },
      });
    }
    case "add-submodule": {
      const url = String(body.url ?? "").trim();
      if (!/^https:\/\/github\.com\/[\w.-]+\/[\w.-]+/.test(url))
        throw new Problem(400, "Enter a repository address, for example https://github.com/OCA/web.");
      const path =
        String(body.path ?? "").trim() ||
        `oca/${url
          .split("/")
          .pop()!
          .replace(/\.git$/, "")
          .toLowerCase()}`;
      return startJob({
        ...base,
        steps: [`Adding submodule ${path}`, "Saving the change to the repository", "Restarting Odoo"],
        status: "busy",
        onDone: () => {
          instance.submodules = [
            ...(instance.submodules ?? []).filter((s) => s.path !== path),
            { path, url, sha: hex(7) },
          ];
          wake(instance);
        },
      });
    }
    case "remove-submodule": {
      const path = String(body.path ?? "");
      return startJob({
        ...base,
        steps: [`Removing submodule ${path}`, "Saving the change to the repository", "Restarting Odoo"],
        status: "busy",
        onDone: () => {
          instance.submodules = (instance.submodules ?? []).filter((s) => s.path !== path);
          wake(instance);
        },
      });
    }
    case "update-images":
      return startJob({
        ...base,
        steps: ["Backing up first", "Preparing the new Odoo", "Starting the new Odoo", "Checking that Odoo answers"],
        seconds: [2, 2, 2.5, 1.5],
        status: "busy",
        onDone: () => {
          NEWER.delete(instance.name);
          wake(instance);
        },
      });
    case "restore": {
      const file = body.file ? String(body.file) : full(instance).restorable_backup;
      const backup = backups.find((b) => b.file === file);
      if (!backup)
        throw new Problem(
          body.file ? 404 : 409,
          body.file ? "This backup does not exist." : "There is no backup of this instance to restore.",
        );
      if (backup.instance !== instance.name) need("backups.manage");
      if (backup.series !== odooOf(instance).version)
        throw new Problem(
          400,
          `This backup is of Odoo ${backup.series}; ${instance.name} runs Odoo ${odooOf(instance).version}.`,
        );
      if (backup.edition === "enterprise" && odooOf(instance).edition !== "enterprise")
        throw new Problem(400, "An Enterprise backup only goes into an Enterprise instance.");
      const foreign = backup.instance !== instance.name;
      const taken = new Date(backup.created * 1000).toUTCString().slice(5, 22);
      return startJob({
        ...base,
        steps: [
          "Saving the current state first",
          "Stopping Odoo",
          `Restoring the backup of ${taken}` + (foreign ? ` from ${backup.instance}` : ""),
          ...(foreign ? ["Neutralising the copied data", "Setting the admin password"] : []),
          "Starting Odoo",
        ],
        seconds: 2.4,
        status: "busy",
        notes: foreign
          ? [
              {
                text: `The backup of ${backup.instance} was neutralised: outgoing mail, scheduled actions and integrations are off.`,
                level: "info",
              },
            ]
          : [],
        onDone: () => {
          keepBefore(instance);
          wake(instance);
        },
      });
    }
    case "restore-from-storage": {
      need("offsite.restore", `/api/v1/instances/${instance.name}/actions/restore-from-storage`);
      if (!ENTITLEMENTS[currentPlan()].features.offsite_backups) needPremium("offsite");
      const destination = backupSchedule.destinationOf(String(body.destination ?? ""));
      const copy = backupSchedule.copiesOf(destination).find((c) => c.file === String(body.file ?? ""));
      if (!copy) throw new Problem(400, "Choose a backup copy by its file name.");
      return startJob({
        ...base,
        steps: [
          `Fetching ${copy.file} from ${destination}`,
          "Saving the current state first",
          "Stopping Odoo",
          "Restoring the backup",
          "Starting Odoo",
        ],
        seconds: 2.4,
        status: "busy",
        onDone: () => wake(instance),
      });
    }
    case "rollback": {
      if (!instance.rollback) throw new Problem(409, "There is nothing to roll back to: no restore in the last hours.");
      return startJob({
        ...base,
        steps: [
          "Saving the current state first",
          "Stopping Odoo",
          "Rolling back to the state before the restore",
          "Starting Odoo",
        ],
        status: "busy",
        onDone: () => {
          addBackup(instance, "before-rollback", Date.now());
          instance.rollback = null;
          wake(instance);
        },
      });
    }
  }
  return runCommon(instance, action, body, base);
}

const contextFor = (instance: Instance) => ({
  name: instance.name,
  database: odooOf(instance).database,
  version: odooOf(instance).version,
  edition: odooOf(instance).edition,
  repository: instance.git.repository,
  branch: instance.git.branch,
});

function deleteInstance(instance: Instance, body: Record<string, unknown>): Job {
  needOn(instance.name, "instances.delete", `/api/v1/instances/${instance.name}`);
  if (body.without_backup) need("backups.manage");
  const typing =
    setting("confirm_by_typing") !== false &&
    String(setting("confirm_by_typing_actions") ?? "delete")
      .split(",")
      .includes("delete");
  if (typing) {
    if (body.confirm !== instance.name)
      throw new Problem(400, `Type the instance's name (${instance.name}) to confirm.`);
    if (instance.stage === "production" && body.confirm_stage !== "production")
      throw new Problem(400, 'This is a production instance: confirm with "confirm_stage": "production" as well.');
  } else {
    if (body.confirm !== true && body.confirm !== instance.name)
      throw new Problem(400, 'Confirm the deletion ("confirm": true, or the instance name).');
    if (instance.stage === "production" && body.confirm_stage !== "production" && body.confirm_production !== true)
      throw new Problem(400, 'This is a production instance: confirm that it is deleted ("confirm_production": true).');
  }
  if (instance.current_job)
    throw new Problem(
      409,
      `${instance.name} is busy with "${instance.current_job.action}". Try again when it has finished.`,
    );
  return startJob({
    instance: instance.name,
    action: "Delete instance",
    kind: "delete",
    steps: [
      "Backing up the database and files",
      `Removing ${applicationOf(instance)}, its database and its files`,
      "Removing the instance folder",
    ],
    seconds: [3, 2, 1],
    status: "busy",
    onDone: () => {
      addBackup(instance, "deletion", Date.now());
      noteDeleted(instance);
      for (const old of backups.filter(
        (b) => b.instance === instance.name && b.kind !== "manual" && b.kind !== "deletion",
      ))
        backups.splice(backups.indexOf(old), 1);
      instances.delete(instance.name);
      fleet.forget(instance.name);
      profiles.delete(instance.name);
      publish("instance.deleted", instance.name, { name: instance.name });
    },
  });
}

route("POST", "/instances/:name/actions/:action", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  if (params.action === "update" && runsOdoo(instance)) {
    if (deployQueue.itemOf(instance.name)?.reason === "settling") deployQueue.take(instance.name); // it takes the pushes
    // a seamless update waits in the deploy queue while another one runs or the instance is busy
    const why = deployWait(instance);
    if (why) {
      needOn(instance.name, "instances.update", `/api/v1/instances/${instance.name}/actions/update`);
      const item = deployQueue.enqueue(instance, why, ME);
      record(ME, "update waiting in the deploy queue (Get latest code)", { instance: instance.name });
      return {
        status: 202,
        body: { data: deployQueue.view(item, instance) },
        headers: { Location: `/api/v1/instances/${instance.name}/deploy` },
      };
    }
  }
  if (params.action === "start" && ASLEEP.includes(instance.status) && queueOn() && capacity().blocked) {
    needOn(instance.name, "instances.update", `/api/v1/instances/${instance.name}/actions/start`);
    return queued("start", instance.name, instance.stage);
  }
  return accepted(runAction(instance, params.action!, body));
});

// ---------------------------------------------------------------- deploy queue (instances/deploy_queue.py)

const SEAMLESS_TITLES = ["Get latest code"];
const seamlessRunning = () =>
  jobs.some(
    (j) =>
      (j.status === "running" || j.status === "queued") &&
      SEAMLESS_TITLES.includes(j.action) &&
      (j.switch?.mode === "seamless" || j.switch?.mode === "rehearse_then_hold"),
  );
/** Why Get latest code on this instance waits (null: it starts now). */
function deployWait(instance: Instance): "busy" | "parallel" | "turn" | null {
  if (!seamlessFor(instance) && !upgradeFor(instance)) return null;
  if (instance.current_job) return "busy";
  if (seamlessRunning()) return "parallel";
  const mine = deployQueue.itemOf(instance.name);
  return deployQueue.all().some((i) => i !== mine && i.reason !== "busy" && i.reason !== "settling") ? "turn" : null;
}
/** The demo's dispatcher: a waiting update whose blocker ended starts (the seeded room-waiters stay). */
function dispatchQueue() {
  deployQueue.seed((name) => instances.get(name));
  for (const item of deployQueue.all()) {
    const instance = instances.get(item.instance);
    if (!instance) {
      deployQueue.take(item.instance);
      continue;
    }
    if (item.id.startsWith(`dq-${item.instance}-`) && !instance.current_job && !seamlessRunning()) {
      deployQueue.take(item.instance);
      runAction(instance, "update", instance.stage === "production" ? { confirm_production: true } : {});
      return;
    }
  }
}
route("GET", "/deploy-queue", () => {
  need("instances.view");
  dispatchQueue();
  return ok(deployQueue.all().map((item) => deployQueue.view(item, instances.get(item.instance))));
});
route("POST", "/instances/:name/deploy/restart-now", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.update", `/api/v1/instances/${instance.name}/deploy/restart-now`);
  if (instance.stage === "production" && !body.confirm_production)
    throw new Problem(400, `${instance.name} is a production instance: confirm with "confirm_production": true.`);
  const item = deployQueue.itemOf(instance.name);
  if (!item) throw new Problem(409, `No update of ${instance.name} is waiting in the deploy queue.`);
  record(ME, "update now with a restart", { instance: instance.name });
  if (instance.current_job) {
    item.restart_now = true;
    return {
      status: 202,
      body: { data: deployQueue.view(item, instance) },
      headers: { Location: `/api/v1/instances/${instance.name}/deploy` },
    };
  }
  deployQueue.take(instance.name);
  return accepted(
    startJob({
      instance: instance.name,
      action: "Update now with a restart",
      kind: "update",
      switch: {
        mode: "restart",
        phase: null,
        phases: [],
        downtime_seconds: null,
        fallback_reason: `${ME} chose Update now with a restart.`,
      },
      steps: UPDATE_STEPS,
      status: "busy",
      onStart: () => addBackup(instance, "before-update", Date.now()),
      onDone: () => {
        newCommit(instance);
        instance.update_failure = null;
        wake(instance);
      },
    }),
  );
});
route("DELETE", "/instances/:name/deploy/queue", ({ params }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.update", `/api/v1/instances/${instance.name}/deploy/queue`);
  if (!deployQueue.take(instance.name))
    throw new Problem(404, `No update of ${instance.name} is waiting in the deploy queue.`);
  record(ME, "deploy queue: update cancelled", { instance: instance.name });
  return none();
});

// ---------------------------------------------------------------- capacity queue (CAPACITY_QUEUE)

type Waiting = { id: string; kind: "create" | "start"; instance: string; user: string; stage: Stage; at: number };
const waiting: Waiting[] = [];
let queueSeeded = false;
const queueOn = () => setting("capacity_queue") === true;
const waitingView = (item: Waiting) => ({
  id: item.id,
  kind: item.kind,
  instance: item.instance,
  user: item.user,
  charged: item.user,
  stage: item.stage,
  position: waiting.indexOf(item) + 1,
  created_at: item.at,
  status: `Waiting for capacity (position ${waiting.indexOf(item) + 1})`,
});
function queued(kind: "create" | "start", instance: string, stage: Stage): Answer {
  const found = waiting.find((w) => w.instance === instance);
  const item = found ?? {
    id: `q${Date.now().toString(36)}${waiting.length}`,
    kind,
    instance,
    user: ME,
    stage,
    at: Math.round(Date.now() / 1000),
  };
  if (!found) waiting.push(item);
  return { status: 202, body: { data: waitingView(item) }, headers: { Location: `/api/v1/capacity-queue/${item.id}` } };
}
function seedQueue() {
  // with the queue on, the demo shows what a busy panel looks like: two requests already in line
  if (queueSeeded || !queueOn()) return;
  queueSeeded = true;
  const at = Math.round(Date.now() / 1000);
  const asleep = [...instances.values()].filter((i) => ASLEEP.includes(i.status) && i.stage !== "production");
  if (asleep[0])
    waiting.push({
      id: "qdemo1",
      kind: "start",
      instance: asleep[0].name,
      user: ME,
      stage: asleep[0].stage,
      at: at - 240,
    });
  waiting.push({
    id: "qdemo2",
    kind: "create",
    instance: "odoo-19-community-4f2a",
    user: "ahmad",
    stage: "development",
    at: at - 90,
  });
}
route("GET", "/capacity-queue", () => {
  need("instances.view");
  seedQueue();
  const mine = can("capacity.manage") ? waiting : waiting.filter((w) => w.user === ME);
  return ok(mine.map(waitingView));
});
route("DELETE", "/capacity-queue/:id", ({ params }) => {
  const item = waiting.find((w) => w.id === params.id && (w.user === ME || can("capacity.manage")));
  if (!item) throw new Problem(404, "Nothing with that id is waiting. It may have started or been cancelled.");
  waiting.splice(waiting.indexOf(item), 1);
  record(ME, "left the capacity queue", { instance: item.instance });
  return none();
});
route("POST", "/capacity-queue/:id/front", ({ params }) => {
  need("capacity.manage", "/capacity-queue");
  const item = waiting.find((w) => w.id === params.id);
  if (!item) throw new Problem(404, "Nothing with that id is waiting. It may have started or been cancelled.");
  waiting.splice(waiting.indexOf(item), 1);
  waiting.unshift(item);
  record(ME, "moved to the front of the capacity queue", { instance: item.instance });
  return ok(waitingView(item));
});
route("DELETE", "/instances/:name", ({ params, body }) => accepted(deleteInstance(instanceOf(params.name!), body)));

// ---------------------------------------------------------------- custom domains

function confirmProduction(instance: Instance, body: Record<string, unknown>, what: string) {
  if (instance.stage === "production" && body.confirm_production !== true)
    throw new Problem(
      400,
      `${instance.name} is a production instance: confirm that you want to ${what} ("confirm_production": true). Its users reach it through its domains.`,
    );
}
function ownDomain(instance: Instance, name: string) {
  const found = findDomain(instance.name, name);
  if (!found) throw new Problem(404, "This instance has no such domain.");
  return found;
}

// ---------------------------------------------------------------- web shell (simulated: shell.ts)

route("GET", "/instances/:name/profiler", ({ params }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.profile", `/api/v1/instances/${instance.name}/profiler`);
  return ok(profilerState(instance));
});
route("POST", "/instances/:name/profiler", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.profile", `/api/v1/instances/${instance.name}/profiler`);
  return ok(startProfiler(instance, body), undefined, 202);
});
route("POST", "/instances/:name/profiler/stop", ({ params }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.profile", `/api/v1/instances/${instance.name}/profiler/stop`);
  return ok(stopProfiler(instance), undefined, 202);
});
route("GET", "/instances/:name/profiles/:id", ({ params }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.profile");
  return ok(profileOf(instance, params.id!));
});
route("DELETE", "/instances/:name/profiles/:id", ({ params }) => {
  const instance = instanceOf(params.name!);
  needOn(instance.name, "instances.profile", `/api/v1/instances/${instance.name}/profiles/${params.id}`);
  deleteProfile(instance, params.id!);
  return none();
});

route("GET", "/instances/:name/shell", ({ params }) => {
  need("instances.view");
  return ok(shellOptions(instanceOf(params.name!)));
});
route("POST", "/instances/:name/shell/tickets", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  needOn(
    instance.name,
    body.target === "psql" ? "instances.database_shell" : "instances.shell",
    `/api/v1/instances/${instance.name}/shell/tickets`,
    false,
  );
  if (setting("shell_requires_2fa") !== false) confirmed(); // as Connect as (SHELL_REQUIRES_2FA)
  try {
    return created(issueTicket(instance, body));
  } catch (error) {
    record(ME, "shell refused", {
      instance: instance.name,
      ok: false,
      detail: error instanceof Error ? error.message : "",
    });
    throw error;
  }
});
route("GET", "/shells", ({ query }) => {
  need("shells.supervise", "/shells");
  const name = query.get("instance");
  return ok(shellSessions(name ? instanceOf(name) : null));
});
route("DELETE", "/shells/:id", ({ params }) => {
  need("shells.supervise", "/shells");
  endShell(params.id!);
  return none();
});
route("GET", "/shells/:id/recording", ({ params }) => {
  need("shells.supervise", "/shells");
  return ok(recordingOf(params.id!));
});

// ---------------------------------------------------------------- production access rules (beta)
const mayChangeRules = () => session.role === "super_admin" || session.role === "admin";
route("GET", "/instances/:name/access-rules", ({ params }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  return ok(accessRules.accessState(instance.name, instance.stage === "production", mayChangeRules()));
});
route("POST", "/instances/:name/access-rules/preview", ({ params, body }) => {
  needOn(params.name!, "instances.view");
  instanceOf(params.name!);
  return ok(
    accessRules.preview(
      body.rules,
      typeof body.test_address === "string" && body.test_address ? body.test_address : undefined,
    ),
  );
});
route("POST", "/instances/:name/access-rules/code", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  if (!mayChangeRules())
    throw new Problem(
      403,
      "Only the project's administrators, super admins and the project's client can change production access rules, in the panel (not with an API token).",
    );
  if (instance.stage !== "production")
    throw new Problem(409, "Access rules are for production instances. Move this instance to production first.");
  record(ME, "access rules: confirmation code asked", { instance: instance.name, detail: String(body.method) });
  return ok(accessRules.sendCode(instance.name, body.method === "app" ? "app" : "email"));
});
route("PUT", "/instances/:name/access-rules", ({ params, body }) => {
  const instance = instanceOf(params.name!);
  if (!mayChangeRules())
    throw new Problem(
      403,
      "Only the project's administrators, super admins and the project's client can change production access rules, in the panel (not with an API token).",
    );
  const saved = accessRules.change(instance.name, body, ME);
  record(ME, "access rules changed", { instance: instance.name, detail: accessRules.summary(saved) });
  return ok(accessRules.accessState(instance.name, instance.stage === "production", true));
});
// ---------------------------------------------------------------- production outgoing mail switch
const mayMailSwitch = () => roleInfo(session.role).permissions.includes("instances.mail_switch");
function mailPress(name: string, body: Record<string, unknown>, what: string) {
  const instance = instanceOf(name);
  if (setting("production_mail_switch") === false || instance.stage !== "production")
    productionMail.checkPress(instance, body); // the 404 or 409, before the rights
  need("instances.mail_switch", `/api/v1/instances/${name}/production-mail`);
  needOn(name, "projects.manage", `/api/v1/instances/${name}/production-mail`);
  try {
    productionMail.checkPress(instance, body);
  } catch (error) {
    record(ME, `${what} refused`, { instance: name, ok: false });
    throw error;
  }
  confirmed();
  return instance;
}
route("GET", "/instances/:name/production-mail", ({ params }) => {
  needOn(params.name!, "instances.view");
  return ok(productionMail.mailState(instanceOf(params.name!), mayMailSwitch()));
});
route("POST", "/instances/:name/production-mail", ({ params, body }) => {
  const blocked = body.blocked === true;
  const what = `production outgoing mail ${blocked ? "block" : "allow"}`;
  const instance = mailPress(params.name!, body, what);
  const reason = String(body.reason).trim();
  const result = blocked
    ? productionMail.block(instance, ME, reason)
    : productionMail.allow(instance, body.discard_stale === true);
  record(ME, blocked ? "production outgoing mail blocked" : "production outgoing mail allowed", {
    instance: instance.name,
    detail: reason,
  });
  return ok({ ...productionMail.mailState(instance, true), result });
});
route("POST", "/instances/:name/production-mail/send-queue", ({ params, body }) => {
  const instance = mailPress(params.name!, body, "production mail queue send");
  if (body.confirm_send !== true)
    throw new Problem(400, 'Sending the queue reaches real recipients. Confirm it ("confirm_send": true).');
  const result = productionMail.sendQueue(instance);
  record(ME, "production mail queue sent now", { instance: instance.name, detail: String(body.reason).trim() });
  return ok({ ...productionMail.mailState(instance, true), result });
});
route("POST", "/instances/:name/open-link", ({ params, body }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  const target = typeof body.target === "string" && body.target.startsWith("/") ? body.target : "/odoo";
  if (instance.stage === "production" && accessRules.hasRules(instance.name)) {
    record(ME, "access rules: pass given", { instance: instance.name, detail: `to ${target}` });
    return ok({ url: `${instance.url}/__sudoo/pass?token=${hex(64)}&next=${encodeURIComponent(target)}`, pass: true });
  }
  return ok({ url: instance.url, pass: false });
});

route("GET", "/instances/:name/domains", ({ params }) => {
  need("instances.view");
  return ok(domainsOf(instanceOf(params.name!)));
});
route("POST", "/instances/:name/domains", ({ params, body }) => {
  needOn(params.name!, "domains.manage", `/api/v1/instances/${params.name}/domains`);
  const instance = instanceOf(params.name!);
  const value = String(body.domain ?? "");
  if (!value.trim()) throw new Problem(400, "Enter the domain, such as erp.example.com.");
  confirmProduction(instance, body, "add a domain to it");
  const limit = domainsOf(instance).limit;
  if (domainsOf(instance).domains.length >= limit)
    throw new Problem(409, `An instance may have ${limit} custom domains at most (DOMAINS_PER_INSTANCE).`);
  const checked = checkName(value, instance.name);
  if (typeof checked !== "string")
    throw new Problem(
      typeof checked.error === "string" && checked.error.includes("already") ? 409 : 400,
      checked.error,
    );
  const added = addDomain(instance, checked, ME);
  record(ME, "custom domain added", { instance: instance.name, detail: checked });
  return created(added);
});
route("PATCH", "/instances/:name/domains/:domain", ({ params, body }) => {
  needOn(params.name!, "domains.manage", `/api/v1/instances/${params.name}/domains/${params.domain}`);
  const instance = instanceOf(params.name!);
  const found = ownDomain(instance, params.domain!);
  if (body.primary !== true) throw new Problem(400, 'Send {"primary": true} to make this the primary domain.');
  if (!found.primary) {
    confirmProduction(instance, body, "change its primary domain");
    makePrimary(instance, found.domain);
    record(ME, "primary custom domain changed", { instance: instance.name, detail: found.domain });
  }
  return ok(found);
});
route("POST", "/instances/:name/domains/:domain/check", ({ params }) => {
  needOn(params.name!, "domains.manage", `/api/v1/instances/${params.name}/domains/${params.domain}/check`);
  const instance = instanceOf(params.name!);
  ownDomain(instance, params.domain!);
  return ok(checkNow(instance, params.domain!));
});
route("DELETE", "/instances/:name/domains/:domain", ({ params, body }) => {
  needOn(params.name!, "domains.manage", `/api/v1/instances/${params.name}/domains/${params.domain}`);
  const instance = instanceOf(params.name!);
  const found = ownDomain(instance, params.domain!);
  confirmProduction(instance, body, `remove ${found.domain}`);
  removeDomain(instance, found.domain);
  record(ME, "custom domain removed", { instance: instance.name, detail: found.domain });
  return none();
});

// ---------------------------------------------------------------- jobs

route("GET", "/jobs", ({ query }) => {
  need("instances.view");
  const name = query.get("instance");
  const limit = Number(query.get("limit") ?? 30);
  const list = jobs.filter((j) => !name || j.instance === name);
  return ok(list.slice(0, limit), { total: list.length, count: Math.min(limit, list.length), limit, offset: 0 });
});
route("GET", "/jobs/:id", ({ params }) => {
  need("instances.view");
  const job = jobs.find((j) => j.id === params.id);
  if (!job) throw new Problem(404, "This job does not exist.");
  return ok(job);
});

// ---------------------------------------------------------------- server, metrics, settings, alerts

// ---------------------------------------------------------------- the help panel and the mail catcher

route("GET", "/help", () => {
  need("instances.view");
  const email = String(setting("admin_contact_email") ?? "");
  const own = String(setting("support_url") ?? "");
  const support = own
    ? { kind: own.startsWith("mailto:") ? "email" : "link", url: own }
    : email
      ? { kind: "email", url: `mailto:${email}` }
      : { kind: "none", url: null, name: String(setting("admin_contact_name") ?? "the administrator") };
  return ok({ version: "3.0.0", docs_url: String(setting("docs_url") ?? "https://docs.sudoo.sh"), support });
});

function catching(name: string) {
  const instance = instanceOf(name);
  if (instance.stage === "production")
    throw new Problem(409, "A production instance sends its own e-mail: the mail catcher keeps nothing for it.");
  return instance;
}

route("GET", "/instances/:name/mail", ({ params, query }) => {
  needOn(params.name!, "caught_mail.view", `/api/v1/instances/${params.name}/mail`);
  const instance = catching(params.name!);
  const limit = Math.min(200, Number(query.get("limit") ?? 50));
  const found = caught.list(instance.name, query.get("q") ?? "", limit);
  return ok(found.items, {
    total: found.total,
    count: found.items.length,
    limit,
    offset: 0,
    catcher: { running: true, exists: true },
    usage: found.usage,
    limits: {
      retention_days: Number(setting("mail_catcher_retention_days") ?? 7),
      max_messages: Number(setting("mail_catcher_max_messages") ?? 500),
      max_mb: Number(setting("mail_catcher_max_mb") ?? 200),
      max_message_mb: Number(setting("mail_catcher_max_message_mb") ?? 25),
    },
    release: setting("mail_catcher_release") !== false,
  });
});
route("GET", "/instances/:name/mail/:id", ({ params }) => {
  needOn(params.name!, "caught_mail.view", `/api/v1/instances/${params.name}/mail`);
  const found = caught.detail(catching(params.name!).name, params.id!);
  if (!found)
    throw new Problem(
      404,
      "This e-mail does not exist (it may have been deleted, or removed after the retention period).",
    );
  return ok(found);
});
route("DELETE", "/instances/:name/mail/:id", ({ params }) => {
  needOn(params.name!, "caught_mail.manage", `/api/v1/instances/${params.name}/mail/${params.id}`);
  const instance = catching(params.name!);
  const subject = caught.detail(instance.name, params.id!)?.subject ?? "";
  if (!caught.remove(instance.name, params.id!)) throw new Problem(404, "This e-mail does not exist.");
  record(ME, "caught e-mail deleted", { instance: instance.name, detail: `${params.id}: ${subject}` });
  return none();
});
route("DELETE", "/instances/:name/mail", ({ params }) => {
  needOn(params.name!, "caught_mail.manage", `/api/v1/instances/${params.name}/mail`);
  const instance = catching(params.name!);
  record(ME, "caught e-mails deleted", {
    instance: instance.name,
    detail: `${caught.removeAll(instance.name)} e-mails`,
  });
  return none();
});
route("POST", "/instances/:name/mail/:id/release", ({ params, body }) => {
  needOn(params.name!, "caught_mail.manage", `/api/v1/instances/${params.name}/mail/${params.id}/release`);
  const instance = catching(params.name!);
  const to = String(body.to ?? "").trim();
  if (!/^[^@\s]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,63}$/.test(to))
    throw new Problem(400, "Type one e-mail address to send the copy to.");
  if (setting("mail_catcher_release") === false)
    throw new Problem(403, "Releasing caught e-mails is switched off on this panel (Settings, E-mail).");
  if (!caught.detail(instance.name, params.id!)) throw new Problem(404, "This e-mail does not exist.");
  throw offline("Sending a copy of a caught e-mail");
});

route("GET", "/server", () => {
  need("instances.view");
  // the server itself: those who manage the panel or its servers (web/v1/server.py SERVER_READERS)
  if (!can("settings.manage") && !can("servers.manage"))
    throw new Problem(403, "Only those who manage the panel or its servers can see the server's details.");
  return ok({
    version: "1.0.0",
    panel_url: "https://panel.demo.sudoo.sh",
    plugins: { exposure: "cloudflare-quick", enterprise_source: "folder", update_triggers: ["polling", "github-app"] },
    metrics: mayShowFigures() ? currentMetrics().server : null,
    figures: mayShowFigures(),
    live_clients: 1,
  });
});
route("GET", "/server/capacity", () => ok(capacity()));

function managedSubdomains() {
  const held = [...instances.values()].filter((i) => i.managed_name).length;
  return {
    setting: setting("managed_subdomains") !== false,
    linked: true,
    enabled: true,
    active: setting("managed_subdomains") !== false,
    base_domain: MANAGED_BASE,
    company: MANAGED_COMPANY,
    limit: 25,
    used: held,
    held,
    checked_at: Date.now() / 1000 - 4 * 60,
    error: null,
    pending_release: [],
    addresses: { public_ipv4: "203.0.113.24" },
    custom_domains: String(setting("custom_domains") ?? "off"),
  };
}
route("GET", "/server/managed-subdomains", () => ok(managedSubdomains()));

// the guided switch from the quick tunnel to the owner's own domain (src/sudoo/web/v1/settings.py)
let tunnelStep: "idle" | "started" | "confirmed" = "idle";
function tunnelSwitch() {
  const names = ["northwind-main", "northwind-staging", "demo-sales"];
  const label = (n: string) => n.replace(/-main$/, "");
  return {
    step: tunnelStep,
    exposure: tunnelStep === "confirmed" ? "cloudflare-tunnel" : "tunnel",
    token_set: true,
    token_problem: null,
    domain: "sudoo.cloud",
    domain_ok: true,
    panel: { current_address: "https://rapid-lotus-demo.trycloudflare.com", new_address: "https://panel.sudoo.cloud" },
    instances: names.map((n, i) => ({
      name: n,
      current_address: `https://quiet-river-${i + 1}.trycloudflare.com`,
      new_address: `https://${label(n)}.sudoo.cloud`,
    })),
    old_connectors:
      tunnelStep === "confirmed" ? [] : ["sudoo-connector-panel", ...names.map((n) => `sudoo-connector-${n}`)],
    connector_running: tunnelStep === "started",
    can_start: tunnelStep === "idle",
    can_confirm: tunnelStep === "started",
    can_cancel: tunnelStep === "started",
  };
}
route("GET", "/settings/tunnel-switch", () => ok(tunnelSwitch()));
route("POST", "/settings/tunnel-switch/start", () => {
  need("settings.manage");
  tunnelStep = "started";
  return ok(tunnelSwitch());
});
route("POST", "/settings/tunnel-switch/confirm", () => {
  need("settings.manage");
  tunnelStep = "confirmed";
  return ok(tunnelSwitch());
});
route("POST", "/settings/tunnel-switch/cancel", () => {
  need("settings.manage");
  tunnelStep = "idle";
  return ok(tunnelSwitch());
});

// the Kubernetes engine (beta): a small k3s cluster of two nodes (src/sudoo/web/v1/kubernetes.py)
const GIB = 1024 ** 3;
function kubernetes() {
  const node = (name: string, roles: string[], address: string, cpuUsed: number, memoryUsed: number) => ({
    name,
    roles,
    ready: true,
    schedulable: true,
    version: "v1.36.6+k3s1",
    address,
    cpu: 8,
    memory_bytes: 16 * GIB,
    cpu_used: cpuUsed,
    memory_used_bytes: memoryUsed,
    created: new Date(Date.now() - 40 * 86400_000).toISOString(),
  });
  return {
    enabled: true,
    engines: ["docker", "kubernetes"],
    reachable: true,
    problem: null,
    join: { url_set: true, minutes: 60 },
    nodes: [
      node("k3s-server-1", ["control-plane"], "10.0.0.2", 1.4, 6.2 * GIB),
      node("k3s-agent-1", ["agent"], "10.0.0.3", 0.8, 3.9 * GIB),
    ],
  };
}
route("GET", "/kubernetes", () => {
  need("settings.manage");
  return ok(kubernetes());
});
route("POST", "/kubernetes/join-command", () => {
  need("settings.manage");
  needPremium("servers");
  const token = "K10" + "5e3a".repeat(16) + "::demo01.0123456789abcdef";
  return ok({
    command: `curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION='v1.36.6+k3s1' K3S_URL='https://203.0.113.24:6443' K3S_TOKEN='${token}' sh -s - agent`,
    expires: Math.round(Date.now() / 1000) + 3600,
    version: "v1.36.6+k3s1",
  });
});
route("POST", "/server/managed-subdomains/sync", () => {
  need("settings.manage");
  return ok(managedSubdomains());
});
route("POST", "/server/restart", () => {
  need("settings.manage", "/api/v1/server/restart");
  if (jobs.some((j) => j.status === "running" || j.status === "queued"))
    throw new Problem(409, "Jobs are running. Restart the panel when they have finished.");
  for (const s of settings) s.pending_restart = false;
  record(ME, "panel restarted");
  return { status: 202, body: { data: { restarting: true } } };
});
// resource figures: administrators only, and only while SHOW_RESOURCE_FIGURES is on (as the real API)
setFiguresRule(
  () => (session.role === "super_admin" || session.role === "admin") && setting("show_resource_figures") !== false,
);
const needFigures = () => {
  if (!mayShowFigures())
    throw new Problem(
      403,
      "Resource figures are shown to administrators only, and only while the panel setting allows it.",
    );
};
route("GET", "/metrics", () => {
  need("instances.view");
  return ok(currentMetrics());
});
route("GET", "/metrics/history", ({ query }) => {
  need("instances.view");
  needFigures();
  return ok(history(Number(query.get("minutes") ?? 60)), { minutes: 60, interval_seconds: 3 });
});
route("GET", "/metrics/ranges", () => {
  need("instances.view");
  needFigures();
  return ok(metricRanges());
});
route("GET", "/settings", () => {
  need("settings.manage", "/api/v1/settings");
  return ok(settings);
});
/** The settings that need "Confirm it's you" (web/v1/settings.py SENSITIVE). */
const SECURITY_SETTINGS = new Set([
  "protect_instance_credentials",
  "confirm_window_minutes",
  "confirm_idle_minutes",
  "sign_in_pending_seconds",
  "sign_in_code_max_failures",
  "sign_in_code_window_minutes",
  "sign_in_confirms",
  "super_admin_requires_authenticator",
  "odoo_admin_password_per_instance",
  "second_factors",
  "require_second_factor",
  "sign_in_methods",
  "client_sign_in_methods",
  "email_code_sign_in",
  "sign_in_email",
  "sign_in_email_opt_out",
  "github_sign_in",
  "github_sign_in_orgs",
  "github_sign_in_role",
  "github_sign_in_skips_second_factor",
  "session_idle_minutes",
  "session_max_hours",
  "passkeys",
  "passkeys_max_per_account",
  "open_odoo_default_user",
  "open_odoo_confirm_non_production",
  "open_production_confirmation",
  "open_production_confirmation_locked",
  "submodules_of_other_projects",
  "project_delete_with_instances",
  "project_delete_with_instances_role",
  "checks_image",
  "checks_custom",
  "checks_fetch_network",
  "ui_customisation",
  "ui_customisation_roles",
  "ui_customisation_import_confirm",
]);
route("PATCH", "/settings", ({ body }) => {
  need("settings.manage", "/api/v1/settings");
  if (Object.keys(body).some((key) => key.startsWith("offsite_"))) need("offsite.configure");
  if (Object.keys(body).some((key) => SECURITY_SETTINGS.has(key))) confirmed();
  if (!["odoo_enabled", "frappe_enabled"].some((key) => body[key] ?? setting(key)))
    throw new Problem(400, "Odoo or ERPNext must stay on for new instances. Turn the other one on first.");
  for (const [key, value] of Object.entries(body)) {
    const s = settings.find((x) => x.key === key);
    if (!s) throw new Problem(400, `${key.toUpperCase()}: unknown setting.`);
    if (!s.editable) throw new Problem(400, `${key.toUpperCase()} can only be set in .env.`);
    if (s.minimum != null && typeof value === "number" && value < s.minimum)
      throw new Problem(400, `${key.toUpperCase()}: Input should be greater than or equal to ${s.minimum}.`);
    if (value === null) {
      s.value = s.env_value;
      s.changed_in_panel = false;
    } else {
      s.value = s.secret ? value !== "" : (value as typeof s.value);
      s.changed_in_panel = true;
    }
    if (s.applies === "restart") s.pending_restart = s.value !== s.env_value;
  }
  // the standing alert: a new password clears it, a reset back to the .env default brings it back
  if ("odoo_admin_password" in body) {
    const value = body.odoo_admin_password;
    setAdminPasswordDefault(value === null || value === "");
  }
  record(ME, "settings changed", {
    detail: Object.entries(body)
      .map(
        ([k, v]) =>
          `${k.toUpperCase()}=${settings.find((s) => s.key === k)?.secret ? "(set)" : v === null ? "(env)" : String(v)}`,
      )
      .join(", "),
  });
  publish("settings", "", { changed: Object.keys(body) });
  return ok(settings);
});
route("DELETE", "/settings/:key", ({ params }) => {
  need("settings.manage");
  if (SECURITY_SETTINGS.has(params.key!)) confirmed();
  const s = settings.find((x) => x.key === params.key);
  if (s) {
    s.value = s.env_value;
    s.changed_in_panel = false;
    s.pending_restart = false;
  }
  if (params.key === "odoo_admin_password") setAdminPasswordDefault(true);
  publish("settings", "", { changed: [params.key] });
  return none();
});
route("POST", "/settings/test-email", ({ body }) => {
  need("settings.manage");
  return ok({ sent_to: String(body.to ?? "") });
});
route("GET", "/mail-templates", () => {
  need("mail.manage", "/api/v1/mail-templates");
  return ok(mail.all(), { mail_ready: true });
});
const mailOf = (key: string) => {
  need("mail.manage", `/api/v1/mail-templates/${key}`);
  const found = mail.find(key);
  if (!found) throw new Problem(404, "No e-mail with this name.");
  return found;
};
const mailText = (key: string, body: Record<string, unknown>) => {
  const current = mail.resource(mailOf(key));
  const part = (name: "subject" | "title" | "body") =>
    typeof body[name] === "string" ? String(body[name]).trim() : current[name];
  return { subject: part("subject"), title: part("title"), body: part("body") };
};
route("GET", "/mail-templates/:key", ({ params }) => ok(mail.resource(mailOf(params.key!))));
route("PUT", "/mail-templates/:key", ({ params, body }) => {
  const message = mailOf(params.key!);
  const text = mailText(params.key!, body);
  const problems = mail.problems(message, text);
  if (problems.length) throw new Problem(400, problems.join(" "));
  mail.save(message, text, ME);
  record(ME, "e-mail template changed", { detail: message.name });
  return ok(mail.resource(message));
});
route("DELETE", "/mail-templates/:key", ({ params }) => {
  const message = mailOf(params.key!);
  if (mail.reset(message.key)) record(ME, "e-mail template reset to default", { detail: message.name });
  return none();
});
route("POST", "/mail-templates/:key/preview", ({ params, body }) =>
  ok(mail.preview(mailOf(params.key!), mailText(params.key!, body), String(setting("brand_color") ?? "#714B67"))),
);
route("POST", "/mail-templates/:key/test", ({ params, body }) => {
  const message = mailOf(params.key!);
  const problems = mail.problems(message, mailText(params.key!, body));
  if (problems.length) throw new Problem(400, problems.join(" "));
  throw offline("Sending e-mail");
});
route("GET", "/alerts", ({ query }) => {
  need("audit.view", "/api/v1/alerts");
  return ok(alertList().slice(0, Number(query.get("limit") ?? 50)));
});

/** The alerts as GET /alerts lists them, the standing one first. */
function alertList(): Alert[] {
  const list = [...alerts].sort((a, b) => b.last_at - a.last_at);
  // the standing alert while ODOO_ADMIN_PASSWORD is the well-known "admin" (admins only, never the password itself)
  if (adminPasswordDefault && ["super_admin", "admin"].includes(session.role)) {
    const manage = roleInfo(session.role).permissions.includes("settings.manage");
    const now = Date.now() / 1000;
    list.unshift({
      id: "default-admin-password",
      key: "default_admin_password",
      type: "default_admin_password",
      severity: "problem",
      title: 'The Odoo admin password is still "admin"',
      text: "New instances get the well-known Odoo login admin / admin: anyone with an instance's link can sign in as its administrator. Set another ODOO_ADMIN_PASSWORD in the panel's Settings page or in .env.",
      hint: null,
      details: [],
      instance: null,
      link: manage ? "/settings?tab=instances&focus=odoo_admin_password" : null,
      at: now,
      last_at: now,
      count: 1,
      resolved_at: null,
      delivery: [],
    });
  }
  return list;
}

// ---- the notification centre (web/v1/notification_centre.py) and personal preferences (web/v1/preferences.py)
const bellAlerts = () => (roleInfo(session.role).permissions.includes("audit.view") ? alertList() : []);
route("GET", "/notifications", ({ query }) => {
  const { data, meta } = centre.listNotifications(bellAlerts(), query);
  return ok(data, meta);
});
route("PUT", "/notifications/:id/seen", ({ params }) => {
  centre.markSeen(bellAlerts(), params.id!);
  return none();
});
route("DELETE", "/notifications/:id/seen", ({ params }) => {
  centre.markUnseen(bellAlerts(), params.id!);
  return none();
});
route("POST", "/notifications/seen", ({ body }) =>
  ok(centre.markAllSeen(bellAlerts(), typeof body.before === "number" ? body.before : undefined)),
);
route("DELETE", "/notifications/:id", ({ params }) => {
  centre.removeOne(bellAlerts(), params.id!);
  return none();
});
route("DELETE", "/notifications", ({ query }) => {
  if (query.get("state") !== "seen")
    throw new Problem(400, "Only seen notifications can be deleted together: add ?state=seen.");
  return ok(centre.removeSeen(bellAlerts()));
});
route("GET", "/account/preferences", () => ok(centre.preferences()));
route("PUT", "/account/preferences", ({ body }) => ok(centre.changePreferences(body)));
route("DELETE", "/account/preferences", () => {
  centre.resetPreferences();
  return none();
});
route("POST", "/alerts/test", ({ body }) => {
  need("settings.manage");
  const alert = {
    id: hex(12),
    key: "test",
    type: "test" as const,
    severity: "info" as const,
    title: "Test alert",
    text: "This is a test alert from the Sudoo.sh demo.",
    hint: null,
    details: [],
    instance: null,
    link: "/settings?tab=alerts",
    at: Date.now() / 1000,
    last_at: Date.now() / 1000,
    count: 1,
    resolved_at: null,
    delivery: [] as string[],
  };
  alerts.unshift(alert);
  publish("alert", alert.key, alert);
  return body.channel === "webhook"
    ? ok({ alert, webhook: body.webhook, status: 200 })
    : ok({ alert, sent_to: ["ops@example.com", "omar@example.com"] });
});

// ---------------------------------------------------------------- accounts, roles, audit

route("GET", "/roles", () => ok({ roles: ROLES, permissions: PERMISSIONS }));
route("GET", "/users", () => {
  need("accounts.manage", "/api/v1/users");
  const fallback = Number(setting("max_running_non_production_per_user")) || null;
  const rule = String(setting("require_second_factor") ?? "admins");
  const required = (u: User) => rule === "everyone" || (rule === "admins" && ["super_admin", "admin"].includes(u.role));
  return ok(
    users.map((u) => ({
      ...u,
      running_limit_default: fallback,
      second_factor_required: required(u),
      sub_address_of: u.sub_address_of ?? null,
      sub_address: subAddress.looksLikeOne(u),
    })),
  );
});
const superAdmins = () => users.filter((u) => u.role === "super_admin");
function userOf(name: string): User {
  const user = users.find((u) => u.name === name);
  if (!user) throw new Problem(404, "This account does not exist.");
  if (user.role === "super_admin" && session.role !== "super_admin")
    throw new Problem(403, "Only a super admin changes another super admin.");
  return user;
}
const generated = () =>
  `demo ${["green", "quiet", "early", "silver"][Math.floor(Math.random() * 4)]} ${["harbour", "lantern", "meadow", "comet"][Math.floor(Math.random() * 4)]} ${Math.floor(Math.random() * 90 + 10)}`;
route("POST", "/users", ({ body }) => {
  need("accounts.manage", "/api/v1/users");
  if (!passwordAllowed())
    throw new Problem(
      400,
      "Invite the person instead: they receive an e-mail and choose their own password (INVITATION_PASSWORD_FALLBACK).",
    );
  const email = String(body.email ?? "")
    .trim()
    .toLowerCase();
  if (!email) throw new Problem(400, "Enter the person's e-mail address: they sign in with it.");
  if (users.some((u) => u.email?.toLowerCase() === email))
    throw new Problem(400, "Another account already uses this e-mail address.");
  subAddress.screen(email, "account creation");
  const role = String(body.role ?? "") as User["role"];
  if (!ROLES.some((r) => r.name === role)) throw new Problem(400, "Choose a role from the list.");
  if (role === "super_admin" && session.role !== "super_admin")
    throw new Problem(403, "Only a super admin creates a super admin.");
  let name = String(body.name ?? "") || slug(email.split("@")[0]!).replace(/-/g, ".") || "user";
  for (let n = 2; users.some((u) => u.name === name); n++) name = `${name.replace(/-\d+$/, "")}-${n}`;
  const first = String(body.first_name ?? "") || null;
  const last = String(body.last_name ?? "") || null;
  const user: User = {
    name,
    display_name: [first, last].filter(Boolean).join(" ") || name,
    first_name: first,
    last_name: last,
    email,
    phone: String(body.phone ?? "") || null,
    role,
    role_label: roleInfo(role).label,
    last_sign_in_at: null,
    password_changed_at: iso(Date.now()),
    must_change_password: body.password ? body.must_change_password !== false : true,
    second_factors: [],
    sign_in_methods: ["password", "github"],
    sign_in_methods_chosen: false,
    github: null,
    github_login: null,
    has_password: true,
  };
  users.push(user);
  record(ME, "account created", { detail: `${name} (${roleInfo(role).label})`, target: name });
  subAddress.mark(user);
  return created({ ...user, password: String(body.password ?? "") || generated() });
});
route("PATCH", "/users/:name", ({ params, body }) => {
  need("accounts.manage");
  const user = userOf(params.name!);
  const before = user.role;
  const email = String(body.email ?? "").trim();
  const newEmail = "email" in body && !!email && email.toLowerCase() !== (user.email ?? "").toLowerCase();
  if (newEmail && users.some((u) => u !== user && u.email?.toLowerCase() === email.toLowerCase()))
    throw new Problem(400, "Another account already uses this e-mail address.");
  if (newEmail) subAddress.screen(email, "e-mail change", user.name, user.name);
  if (body.role && body.role !== user.role) {
    if (!ROLES.some((r) => r.name === body.role)) throw new Problem(400, "Choose a role from the list.");
    if (user.role === "client" || body.role === "client")
      throw new Problem(
        409,
        "A client account stays a client, and staff never become clients: create another account.",
      );
    if (user.role === "super_admin" && superAdmins().length === 1)
      throw new Problem(400, "The last super admin must stay a super admin.");
    if (body.role === "super_admin" && session.role !== "super_admin")
      throw new Problem(403, "Only a super admin makes someone a super admin.");
    user.role = body.role as User["role"];
    user.role_label = roleInfo(user.role).label;
    if (user.name === ME) session.role = user.role;
  }
  for (const key of ["first_name", "last_name", "email", "phone"] as const)
    if (key in body) user[key] = String(body[key] ?? "") || null;
  if ("running_limit" in body) {
    const own = body.running_limit;
    if (own !== null && (typeof own !== "number" || !Number.isInteger(own) || own < 0 || own > 1000))
      throw new Problem(400, "running_limit: a whole number from 0 (no limit) to 1000, or null for the setting.");
    user.running_limit = own as number | null;
  }
  if ("sign_in_methods" in body) {
    const chosen = body.sign_in_methods as User["sign_in_methods"] | null;
    const next = chosen ?? ["password", "github"];
    if (!next.length)
      throw new Problem(400, 'sign_in_methods: a list of one or more of "password", "email_code" and "github".');
    const keeps = users.some(
      (u) => u.role === "super_admin" && u.has_password && (u === user ? next : u.sign_in_methods).includes("password"),
    );
    if (!keeps)
      throw new Problem(
        400,
        "At least one super admin must keep signing in with a password, so the panel stays reachable when e-mail or GitHub does not work.",
      );
    user.sign_in_methods = next;
    user.sign_in_methods_chosen = chosen !== null;
  }
  if ("github_login" in body) user.github_login = String(body.github_login ?? "").replace(/^@/, "") || null;
  user.display_name = [user.first_name, user.last_name].filter(Boolean).join(" ") || user.name;
  const changed = Object.keys(body).sort().join(", ");
  const moved = before !== user.role ? ` (${roleInfo(before).label} to ${roleInfo(user.role).label})` : "";
  record(ME, "account changed", { detail: `${user.name}: ${changed}${moved}`, target: user.name });
  if (newEmail) subAddress.mark(user);
  return ok(user);
});
route("POST", "/users/:name/password", ({ params, body }) => {
  need("accounts.manage");
  const user = userOf(params.name!);
  if (user.name === ME) throw new Problem(400, "Change your own password on My account.");
  confirmed();
  user.must_change_password = body.password ? body.must_change_password !== false : true;
  user.password_changed_at = iso(Date.now());
  record(ME, "password reset", { detail: user.name, target: user.name });
  return ok({ password: String(body.password ?? "") || generated() });
});
route("DELETE", "/users/:name/github", ({ params }) => {
  need("accounts.manage");
  const user = userOf(params.name!);
  if (!user.github) throw new Problem(404, "No GitHub account is linked to this account.");
  confirmed();
  record(ME, "GitHub account unlinked", { detail: `${user.name}: ${user.github.login}`, target: user.name });
  user.github = null;
  return none();
});
route("DELETE", "/users/:name/second-factors", ({ params }) => {
  need("accounts.manage");
  confirmed();
  const user = userOf(params.name!);
  user.second_factors = [];
  record(ME, "second factors removed", { detail: user.name, target: user.name });
  return none();
});
route("DELETE", "/users/:name", ({ params }) => {
  need("accounts.manage");
  const user = userOf(params.name!);
  if (user.name === ME) throw new Problem(400, "You cannot delete your own account.");
  confirmed();
  if (user.role === "super_admin" && superAdmins().length === 1)
    throw new Problem(400, "The last super admin cannot be deleted.");
  users.splice(users.indexOf(user), 1);
  for (const team of teams.values()) team.members = team.members.filter((m) => m !== user.name);
  const keep = <T extends { type: string; id: string }>(entries: T[]) =>
    entries.filter((e) => !(e.type === "user" && e.id === user.name));
  for (const project of projects.values()) {
    project.access.grants = keep(project.access.grants);
    for (const rule of Object.values(project.access.branches)) rule.grants = keep(rule.grants);
    for (const lock of Object.values(project.access.locks)) lock.allow = keep(lock.allow);
  }
  record(ME, "account deleted", { detail: user.name, target: user.name });
  return none();
});
// ---------------------------------------------------------------- invitations
// The demo sends no e-mail: each invitation carries its link (the real API never shows it), and the menu of an
// invited person opens it. /invite#sample is the seeded invitation's link, for anyone who wants to see the page.

type DemoInvitation = Invitation & { token: string };
const invitations: DemoInvitation[] = [];
const MAIL_READY = true; // the demo's e-mail settings are filled in
const passwordAllowed = () => {
  const rule = String(setting("invitation_password_fallback") ?? "no_mail");
  return rule === "always" || (rule === "no_mail" && !MAIL_READY);
};
const invitationHours = () => Number(setting("invitation_hours") ?? 72);
function makeInvitation(
  email: string,
  role: User["role"],
  first: string | null,
  last: string | null,
  token = hex(24),
  sentAgo = 0,
  by = ME,
): DemoInvitation {
  const sent = Date.now() - sentAgo;
  return {
    id: hex(12),
    token,
    email,
    first_name: first,
    last_name: last,
    role,
    role_label: roleInfo(role).label,
    invited_by: by,
    sent_count: 1,
    expired: sent + invitationHours() * HOUR < Date.now(),
    invited_at: iso(sent)!,
    sent_at: iso(sent)!,
    expires_at: iso(sent + invitationHours() * HOUR)!,
    link: `/invite#${token}`,
  };
}
invitations.push(
  makeInvitation("huda.ali@example.com", "developer", "Huda", "Ali", "sample", 20 * HOUR),
  makeInvitation("k.mansour@example.com", "viewer", null, null, hex(24), 4 * DAY, "omar"),
);
const shownInvitation = ({ token: _t, ...rest }: DemoInvitation): Invitation => ({
  ...rest,
  expired: Date.parse(rest.expires_at) < Date.now(),
});
function invitationOf(id: string): DemoInvitation {
  const found = invitations.find((v) => v.id === id);
  if (!found) throw new Problem(404, "No such invitation.");
  if (found.role === "super_admin" && session.role !== "super_admin")
    throw new Problem(403, "Only a super admin can invite super admins.");
  return found;
}
function validInvitation(token: unknown): DemoInvitation {
  const found = invitations.find((v) => v.token === String(token ?? "").trim());
  if (!found || Date.parse(found.expires_at) < Date.now())
    throw new Problem(
      410,
      "This invitation link does not work: it was used, sent again, revoked or it expired. Ask for a new one.",
    );
  return found;
}
route("GET", "/invitations", () => {
  need("accounts.manage", "/api/v1/invitations");
  return ok(invitations.map(shownInvitation), {
    mail_ready: MAIL_READY,
    password_allowed: passwordAllowed(),
    invitation_hours: invitationHours(),
  });
});
route("POST", "/invitations", ({ body }) => {
  need("accounts.manage", "/api/v1/invitations");
  const email = String(body.email ?? "").trim();
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) throw new Problem(400, "Enter a valid e-mail address.");
  if (users.some((u) => u.email?.toLowerCase() === email.toLowerCase()))
    throw new Problem(400, "An account already uses this e-mail address.");
  if (invitations.some((v) => v.email.toLowerCase() === email.toLowerCase() && Date.parse(v.expires_at) > Date.now()))
    throw new Problem(400, "This address is already invited. Send the invitation again from the list instead.");
  subAddress.screen(email, "invitation");
  const role = String(body.role ?? "") as User["role"];
  if (!ROLES.some((r) => r.name === role)) throw new Problem(400, "Choose a role from the list.");
  if (role === "super_admin" && session.role !== "super_admin")
    throw new Problem(403, "Only a super admin can invite super admins.");
  const made = makeInvitation(email, role, String(body.first_name ?? "") || null, String(body.last_name ?? "") || null);
  invitations.unshift(made);
  record(ME, "invitation sent", { detail: `${email} (${roleInfo(role).label})`, target: email });
  return created(shownInvitation(made));
});
route("POST", "/invitations/:id/resend", ({ params }) => {
  need("accounts.manage");
  const found = invitationOf(params.id!);
  found.token = hex(24);
  found.link = `/invite#${found.token}`;
  found.sent_count += 1;
  found.sent_at = iso(Date.now())!;
  found.expires_at = iso(Date.now() + invitationHours() * HOUR)!;
  record(ME, "invitation sent again", { detail: found.email, target: found.email });
  return ok(shownInvitation(found));
});
route("DELETE", "/invitations/:id", ({ params }) => {
  need("accounts.manage");
  const found = invitationOf(params.id!);
  invitations.splice(invitations.indexOf(found), 1);
  record(ME, "invitation revoked", { detail: found.email, target: found.email });
  return none();
});
// ---------------------------------------------------------------- disabled accounts, access requests

function reasonOf(body: Record<string, unknown>): string {
  const reason = String(body.reason ?? "").trim();
  if (!reason) throw new Problem(400, "Say why: a reason is needed.");
  if (reason.length > 300) throw new Problem(400, "The reason is at most 300 characters.");
  return reason;
}
route("POST", "/users/:name/disable", ({ params, body }) => {
  need("accounts.manage");
  const reason = reasonOf(body);
  const user = userOf(params.name!);
  if (user.name === ME) throw new Problem(400, "You cannot disable your own account.");
  if (user.role === "super_admin" && superAdmins().filter((u) => !u.disabled).length === 1)
    throw new Problem(400, "The last active super admin cannot be disabled.");
  if (user.disabled) return ok(user, { changed: false });
  user.disabled = true;
  user.disabled_at = iso(Date.now());
  user.disabled_by = ME;
  user.disabled_reason = reason;
  record(ME, "account disabled", { detail: `${user.name}: ${reason}`, target: user.name });
  return ok(user, { changed: true });
});
route("POST", "/users/:name/enable", ({ params, body }) => {
  need("accounts.manage");
  const reason = reasonOf(body);
  const user = userOf(params.name!);
  if (!user.disabled) return ok(user, { changed: false });
  user.disabled = false;
  user.disabled_at = null;
  user.disabled_by = null;
  user.disabled_reason = null;
  record(ME, "account enabled", { detail: `${user.name}: ${reason}`, target: user.name });
  return ok(user, { changed: true });
});

const requests: AccountRequest[] = [
  {
    id: "rq1",
    email: "rania.khalil@example.com",
    first_name: "Rania",
    last_name: "Khalil",
    status: "pending",
    requested_at: iso(Date.now() - 3 * HOUR),
    confirmed_at: iso(Date.now() - 3 * HOUR + 4 * 60000),
    decided_at: null,
  },
  {
    id: "rq2",
    email: "t.farouk@example.com",
    first_name: null,
    last_name: null,
    status: "pending",
    requested_at: iso(Date.now() - 26 * HOUR),
    confirmed_at: iso(Date.now() - 26 * HOUR + 60000),
    decided_at: null,
  },
  {
    id: "rq3",
    email: "visitor@example.com",
    first_name: "Sami",
    last_name: "Othman",
    status: "rejected",
    reason: "Not on the team",
    decided_by: "omar",
    requested_at: iso(Date.now() - 4 * DAY),
    confirmed_at: iso(Date.now() - 4 * DAY + 60000),
    decided_at: iso(Date.now() - 3 * DAY),
  },
];
route("POST", "/access-requests", ({ body }) => {
  // the same answer for every address; a tagged one is refused openly under SUB_ADDRESS_POLICY=refuse (it says
  // nothing about anyone else's account)
  const email = String(body.email ?? "").trim();
  if (email.includes("@") && normalise(email) !== email.toLowerCase()) subAddress.screen(email, "access request");
  return ok({ received: true }, undefined, 202);
});
route("POST", "/access-requests/confirm", () => ok({ received: true }));
route("GET", "/access-requests", () => {
  need("accounts.manage", "/api/v1/access-requests");
  return ok(requests, { domains: ["example.com"], enabled: true, awaiting_confirmation: 2 });
});
function requestOf(id: string): AccountRequest {
  const found = requests.find((r) => r.id === id);
  if (!found) throw new Problem(404, "No such request.");
  if (found.status !== "pending") throw new Problem(409, "This request was decided already.");
  return found;
}
route("POST", "/access-requests/:id/approve", ({ params, body }) => {
  need("accounts.manage");
  const found = requestOf(params.id!);
  const role = String(body.role ?? "") as User["role"];
  if (!ROLES.some((r) => r.name === role)) throw new Problem(400, "Choose a role from the list.");
  if (role === "super_admin" && session.role !== "super_admin")
    throw new Problem(403, "Only a super admin can invite super admins.");
  subAddress.screen(found.email, "access request approval");
  invitations.unshift(makeInvitation(found.email, role, found.first_name, found.last_name));
  Object.assign(found, { status: "approved", role, decided_by: ME, decided_at: iso(Date.now()) });
  record(ME, "access request approved", { detail: `${found.email} (${roleInfo(role).label})`, target: found.email });
  return ok(found);
});
route("POST", "/access-requests/:id/reject", ({ params, body }) => {
  need("accounts.manage");
  const found = requestOf(params.id!);
  const reason = String(body.reason ?? "").trim();
  if (!reason) throw new Problem(400, "Say why: the reason stays in the list for the other administrators.");
  Object.assign(found, { status: "rejected", reason, decided_by: ME, decided_at: iso(Date.now()) });
  record(ME, "access request rejected", { detail: `${found.email}: ${reason}`, target: found.email });
  return ok(found);
});
route("POST", "/invitation", ({ body }) => {
  const found = validInvitation(body.token);
  const by = users.find((u) => u.name === found.invited_by);
  return ok({
    email: found.email,
    first_name: found.first_name,
    last_name: found.last_name,
    role: found.role,
    role_label: found.role_label,
    invited_by: by?.display_name ?? found.invited_by,
    expires_at: found.expires_at,
    second_factor_required: false,
  });
});
route("POST", "/invitation/accept", ({ body }) => {
  const found = validInvitation(body.token);
  if (!String(body.first_name ?? "").trim()) throw new Problem(400, "Enter your first name.");
  if (String(body.password ?? "").length < 12)
    throw new Problem(400, "The password must be at least 12 characters long.");
  invitations.splice(invitations.indexOf(found), 1);
  // the demo has one person: accepting signs you in as them again (nothing here is real)
  session.signedIn = true;
  remember();
  record(ME, "invitation accepted: account created", { detail: found.email, target: found.email });
  return created(me());
});

/** An entry with the project and branch of its instance (the panel records them with each entry). */
const scoped = (entry: (typeof audit)[number]) => {
  const instance = entry.instance ? instances.get(entry.instance) : undefined;
  return instance?.project ? { ...entry, project: instance.project.id, branch: instance.git.branch } : entry;
};
/** A time filter as the panel reads it (validation.query_time): ISO 8601 or a Unix time from 1970 to 9999, else 422. */
function auditTime(query: URLSearchParams, name: string): number | null {
  const raw = (query.get(name) ?? "").trim();
  if (!raw) return null;
  const moment = /^[0-9]{1,20}(\.[0-9]{1,6})?$/.test(raw) ? Number(raw) : Date.parse(raw) / 1000;
  if (!Number.isFinite(moment) || moment < 0 || moment > 253402300799)
    throw new Problem(
      422,
      `${name} must be a date and time (ISO 8601, such as 2026-12-01T10:00:00Z) or a Unix time in seconds, between 1970 and 9999.`,
    );
  return moment;
}
route("GET", "/audit", ({ query }) => {
  need("audit.view", "/api/v1/audit");
  const limit = Math.min(2000, Math.max(1, Number(query.get("limit") ?? 200)));
  const offset = Math.max(0, Number(query.get("offset") ?? 0));
  const sort = query.get("sort") ?? "-ts";
  const column = sort.replace("-", "") as "ts" | "user" | "event" | "instance" | "ip" | "ok";
  const since = auditTime(query, "since");
  const until = auditTime(query, "until");
  const text = (query.get("q") ?? "").toLowerCase();
  const found = audit.map(scoped).filter(
    (e) =>
      (!query.get("user") || e.user === query.get("user")) &&
      (!query.get("event") || e.event === query.get("event")) &&
      (!query.get("instance") || e.instance === query.get("instance")) &&
      (!query.get("target") || e.target === query.get("target")) &&
      (!query.get("project") || e.project === query.get("project")) &&
      (!query.get("branch") || e.branch === query.get("branch")) &&
      (!query.get("ok") || e.ok === (query.get("ok") === "allowed")) &&
      (since === null || e.ts >= since) &&
      (until === null || e.ts < until) &&
      (!text ||
        [e.user, e.event, e.instance, e.ip, e.detail, e.target].some((v) =>
          String(v ?? "")
            .toLowerCase()
            .includes(text),
        )),
  );
  const value = (e: (typeof found)[number]) => (column === "ts" ? e.ts : String(e[column] ?? ""));
  found.sort((a, b) => (value(a) < value(b) ? -1 : value(a) > value(b) ? 1 : 0) * (sort.startsWith("-") ? -1 : 1));
  return ok(found.slice(offset, offset + limit), { total: found.length, limit, offset });
});
route("GET", "/overview/activity", () => {
  need("audit.view", "/api/v1/overview/activity");
  if (setting("overview_recent_activity") !== true) return ok({ enabled: false, entries: [] });
  return ok({ enabled: true, entries: [...audit].sort((a, b) => b.ts - a.ts).slice(0, 10) });
});
route("GET", "/audit/facets", () => {
  need("audit.view", "/api/v1/audit/facets");
  return ok({
    users: [...new Set(audit.map((e) => e.user))].sort(),
    events: [...new Set(audit.map((e) => e.event))].sort(),
    projects: [...projects.values()]
      .map((p) => ({ id: p.id, name: p.name }))
      .sort((a, b) => a.name.localeCompare(b.name)),
    export_max_rows: Number(setting("audit_export_max_rows") ?? 100000),
  });
});

// ---------------------------------------------------------------- tokens, backups, GitHub

route("GET", "/tokens", () => {
  need("tokens.manage", "/api/v1/tokens");
  return ok(tokens);
});
route("POST", "/tokens", ({ body }) => {
  need("tokens.manage");
  const name = String(body.name ?? "").trim();
  if (!name) throw new Problem(400, "Give the token a name that says what uses it.");
  confirmed();
  const token = {
    id: `t${hex(7)}`,
    name,
    scope: (body.scope as "read") ?? "read",
    mcp: body.mcp === true,
    created: Date.now() / 1000,
    created_by: ME,
    last_used: null,
  };
  tokens.push(token);
  record(ME, "API token created", { detail: `${name} (${token.scope})` });
  return created({ ...token, token: `sudoo_demo_${hex(24)}`, signing_secret: `demo_${hex(32)}` });
});
route("DELETE", "/tokens/:id", ({ params }) => {
  need("tokens.manage");
  confirmed();
  const index = tokens.findIndex((t) => t.id === params.id);
  if (index >= 0) tokens.splice(index, 1);
  return none();
});
route("GET", "/backups", ({ query }) => {
  need("backups.manage", "/api/v1/backups");
  // ?instance=<name>: those of one instance; ?project=<id>: those of the project's instances (as the server filters)
  const instance = query.get("instance");
  const project = query.get("project");
  const newest = protection.newest(backups);
  return ok(
    backups
      .filter(
        (b: Backup) =>
          (!instance || b.instance === instance) && (!project || instances.get(b.instance)?.project?.id === project),
      )
      .map((b: Backup) => ({
        ...b,
        production: protection.production(b.instance),
        delete_refusal: protection.refusal(b, newest),
      })),
  );
});
/** The deletion rules of a backup or an off-site copy (web/v1/backups.py): 409 when it is kept, then for production
 *  "confirm_production" and "Confirm it's you". */
function deletable(backup: protection.Dated, all: protection.Dated[], body: Record<string, unknown>, what: string) {
  const refused = protection.refusal(backup, protection.newest(all));
  if (refused) {
    const { detail, ...extra } = refused;
    throw new ProblemWith(409, detail, extra);
  }
  if (protection.production(backup.instance)) {
    if (body.confirm_production !== true)
      throw new Problem(
        400,
        `${backup.instance} is a production instance: confirm that you want to ${what} ("confirm_production": true).`,
      );
    confirmed();
  }
}
// ---------------------------------------------------------------- backup storage (web/v1/backup_storage.py)

const storageEntitled = () => Boolean(ENTITLEMENTS[currentPlan()].features.offsite_backups);
function needStorage() {
  if (!storageEntitled()) needPremium("offsite");
}
route("GET", "/backup-storage", () => {
  need("backups.manage", "/api/v1/backup-storage");
  return ok(backupSchedule.storageOverview(storageEntitled()));
});
route("POST", "/backup-storage/:name/test", ({ params }) => {
  need("offsite.configure", "/api/v1/backup-storage/test");
  const name = backupSchedule.destinationOf(params.name!);
  needStorage();
  const answer = backupSchedule.testDestination(name);
  record(ME, answer.ok ? "backup storage tested" : "backup storage test failed", { ok: answer.ok, detail: name });
  return ok(answer);
});
route("GET", "/backup-storage/:name/copies", ({ params, query }) => {
  need("backups.manage", "/api/v1/backup-storage/copies");
  const name = backupSchedule.destinationOf(params.name!);
  needStorage();
  return ok(backupSchedule.copiesOf(name, query.get("instance") ?? undefined));
});
route("POST", "/backup-storage/:name/copies/:file/verify", ({ params }) => {
  need("backups.manage", "/api/v1/backup-storage/verify");
  const name = backupSchedule.destinationOf(params.name!);
  needStorage();
  return ok(backupSchedule.verifyCopy(name, params.file!));
});
route("DELETE", "/backup-storage/:name/copies/:file", ({ params, body }) => {
  need("backups.manage", "/api/v1/backup-storage/copies");
  need("offsite.delete", "/api/v1/backup-storage/copies");
  const name = backupSchedule.destinationOf(params.name!);
  needStorage();
  const copies = backupSchedule.copiesOf(name).map(backupSchedule.dated);
  const copy = copies.find((c) => c.file === params.file);
  if (copy) deletable(copy, copies, body, "delete this copy");
  backupSchedule.deleteCopy(name, params.file!);
  record(ME, "backup copy deleted", { detail: `${name}: ${params.file}` });
  return none();
});

route("GET", "/backups/keep-policy", () => {
  need("backups.manage", "/api/v1/backups/keep-policy");
  return ok(keepPolicy());
});
route("GET", "/backups/:file", () => {
  throw offline("Downloading a backup");
});
route("DELETE", "/backups/:file", ({ params, body }) => {
  need("backups.manage");
  const index = backups.findIndex((b: Backup) => b.file === params.file);
  if (index < 0) throw new Problem(404, "This backup does not exist.");
  deletable(backups[index]!, backups, body, "delete this backup");
  backups.splice(index, 1);
  record(ME, "backup deleted", { detail: params.file });
  return none();
});
// ---------------------------------------------------------------- off-site copies
const copyOf = (id: string) =>
  offsite.find(id) ??
  (() => {
    throw new Problem(404, "No such off-site copy.");
  })();
const busyCopy = (found: { status: string }) => {
  if (found.status === "uploading" || found.status === "verifying")
    throw new Problem(409, "This copy is being uploaded or checked right now.");
};
const givenKey = (body: Record<string, unknown>) => {
  const text = String(body.public_key ?? "").trim();
  if (text && !/^-----BEGIN PUBLIC KEY-----[\s\S]+-----END PUBLIC KEY-----$/.test(text))
    throw new Problem(400, "This is not a public key in PEM form (-----BEGIN PUBLIC KEY-----).");
  return Boolean(text);
};
route("GET", "/offsite", () => {
  need("backups.manage", "/api/v1/offsite");
  return ok(offsite.state());
});
route("GET", "/offsite/public-key", () => {
  throw offline("Downloading the public key");
});
route("POST", "/offsite/test", () => {
  need("offsite.configure");
  const state = offsite.state();
  if (!state.configured)
    throw new Problem(409, "Off-site storage is not set up yet: fill in its settings in Settings, Backups.");
  record(ME, "off-site storage tested", { detail: `${state.provider}: ${state.location ?? ""}` });
  return ok({
    provider: state.provider,
    location: state.location,
    steps: ["wrote a test file", "read it back", "listed the folder", "deleted it"],
  });
});
route("POST", "/offsite/scan", () => {
  need("backups.manage");
  return ok({ found: 0, missing: 0 });
});
route("GET", "/offsite/copies", () => {
  need("backups.manage", "/api/v1/offsite/copies");
  return ok(offsite.all());
});
route("POST", "/offsite/copies", ({ body }) => {
  need("backups.manage");
  const state = offsite.state();
  if (!state.configured)
    throw new Problem(409, "Off-site storage is not set up yet: fill in its settings in Settings, Backups.");
  const file = String(body.backup ?? "");
  const backup = backups.find((b: Backup) => b.file === file);
  if (!backup) throw new Problem(404, "This backup does not exist.");
  const id = `${backup.instance}__${backup.stamp}__${backup.kind}`;
  const earlier = offsite.find(id);
  if (earlier) {
    busyCopy(earlier);
    if (earlier.status !== "failed")
      throw new Problem(
        409,
        `This backup is copied off-site already (${earlier.location}). Delete that copy first to copy it again.`,
      );
  }
  return accepted(offsite.copyNow(backup));
});
route("GET", "/offsite/copies/:id/files/:name", () => {
  throw offline("Downloading an off-site copy");
});
route("POST", "/offsite/copies/:id/verify", ({ params, body }) => {
  need("backups.manage");
  const found = copyOf(params.id!);
  busyCopy(found);
  return accepted(offsite.verify(found, givenKey(body)));
});
route("POST", "/offsite/copies/:id/retry", ({ params }) => {
  need("backups.manage");
  const found = copyOf(params.id!);
  busyCopy(found);
  if (!backups.some((b) => found.files.some((f) => f.name === b.file)))
    throw new Problem(409, "The backup files of this copy are no longer on this server, so it cannot be copied again.");
  return accepted(offsite.retry(found));
});
route("POST", "/offsite/copies/:id/restore", ({ params, body }) => {
  need("offsite.restore");
  need("instances.restore");
  const found = copyOf(params.id!);
  const name = String(body.instance ?? "") || found.instance;
  const instance = instances.get(name);
  if (!instance)
    throw new Problem(
      404,
      `There is no instance ${name}. Create one of the same Odoo version first, then restore into it.`,
    );
  busyCopy(found);
  if (instance.stage === "production" && body.confirm_production !== true)
    throw new Problem(
      400,
      `${name} is a production instance: confirm that you want to restore into it ("confirm_production": true).`,
    );
  const withKey = givenKey(body);
  const foreign = found.instance !== name;
  found.status = "verifying";
  publish("offsite", found.id, null);
  record(ME, "off-site copy restore started", { instance: name, detail: found.id });
  const taken = new Date((found.created ?? 0) * 1000).toUTCString().slice(5, 22);
  return accepted(
    startJob({
      instance: name,
      action: "Restore an off-site copy",
      kind: "restore",
      seconds: 2.2,
      status: "busy",
      steps: [
        "Checking the signature of the manifest",
        `Downloading and checking ${found.files[0]?.name}`,
        "Saving the current state first",
        "Stopping Odoo",
        `Restoring the backup of ${taken}` + (foreign ? ` from ${found.instance}` : ""),
        ...(foreign ? ["Neutralising the copied data"] : []),
        "Starting Odoo",
      ],
      notes: [
        {
          text: `The off-site copy ${found.id} passed its check${withKey ? " with the public key you gave" : ""} (signature and every checksum)`,
          level: "info",
        },
      ],
      onDone: () => {
        found.status = "verified";
        found.verified_at = Date.now() / 1000;
        found.reason = null;
        publish("offsite", found.id, null);
        const before = addBackup(instance, "before-restore", Date.now());
        instance.rollback = {
          backups: [before.file],
          taken_at: iso(Date.now())!,
          until: iso(Date.now() + Number(setting("rollback_hours")) * HOUR)!,
        };
        wake(instance);
      },
    }),
  );
});
route("DELETE", "/offsite/copies/:id", ({ params }) => {
  need("offsite.delete");
  const found = copyOf(params.id!);
  busyCopy(found);
  if (instances.has(found.instance) && offsite.isProtected(found))
    throw new Problem(
      409,
      "This is the newest good off-site copy of the instance, so it is kept. Delete it once a newer copy is stored (or after the instance is deleted).",
    );
  offsite.remove(found);
  return none();
});
route("GET", "/deploy-keys", () => {
  need("github.manage", "/api/v1/deploy-keys");
  return ok(deployKeys);
});
route("POST", "/deploy-keys", ({ body }) => {
  need("github.manage");
  const repo = String(body.repo ?? "")
    .replace(/^https:\/\/github\.com\//, "")
    .replace(/\.git$/, "")
    .trim();
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo))
    throw new Problem(400, "Enter the repository as owner/name or its full address.");
  const key = {
    repo,
    spelling: repo,
    public_key: `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI${hex(32)} sudoo-demo`,
    created: Date.now() / 1000,
    github_url: `https://github.com/${repo}/settings/keys/new`,
  };
  deployKeys.push(key);
  github.deploy_keys = deployKeys.length;
  return created(key);
});
route("DELETE", "/deploy-keys/:*repo", ({ params }) => {
  need("github.manage");
  const index = deployKeys.findIndex((k) => k.repo === params.repo);
  if (index >= 0) deployKeys.splice(index, 1);
  github.deploy_keys = deployKeys.length;
  return none();
});
const pushRepositoryOf = (repo: string | undefined) => {
  const found = pushRepositories.find((entry) => entry.repo === repo && entry.set_up);
  if (!found) throw new Problem(404, "Instant updates are not set up for this repository.");
  return found;
};
const withSecret = (entry: (typeof pushRepositories)[number]) => ({
  ...entry,
  secret: hex(64),
  new_page_url: `${entry.page_url}/new`,
});
route("GET", "/push-messages", () => {
  need("github.manage", "/api/v1/push-messages");
  return ok(pushRepositories.map(withStatus), { address_may_change: false });
});
route("POST", "/push-messages", ({ body }) => {
  need("github.manage");
  const name = String(body.repo ?? "")
    .replace(/^https:\/\/github\.com\//, "")
    .replace(/\.git$/, "")
    .trim();
  if (!/^[\w.-]+\/[\w.-]+$/.test(name))
    throw new Problem(400, "Enter the repository as owner/repository or as its GitHub address.");
  let entry = pushRepositories.find((found) => found.repo === name.toLowerCase());
  if (entry?.set_up)
    throw new Problem(409, "Instant updates are set up for this repository already. Make a new secret instead.");
  if (!entry) {
    entry = { ...pushRepositories[0]!, repo: name.toLowerCase(), name, last_push: null, via: null };
    entry.page_url = `https://github.com/${name}/settings/hooks`;
    pushRepositories.push(entry);
  }
  Object.assign(entry, { set_up: true, address: pushAddress(hex(1)), missed: null, last_refused: null });
  if (entry.state !== "working") entry.state = "waiting";
  return created(withSecret(entry));
});
route("POST", "/push-messages/:owner/:repo/secret", ({ params }) => {
  need("github.manage");
  const entry = pushRepositoryOf(`${params.owner}/${params.repo}`);
  Object.assign(entry, { state: "waiting", via: null, last_push: null, last_refused: null, missed: null });
  return ok(withSecret(entry));
});
route("DELETE", "/push-messages/:owner/:repo", ({ params }) => {
  need("github.manage");
  const entry = pushRepositoryOf(`${params.owner}/${params.repo}`);
  Object.assign(entry, { set_up: false, address: null, state: "off", via: null, last_push: null, missed: null });
  entry.last_refused = null;
  return none();
});
// ---------------------------------------------------------------- Connect a repository, step by step
// GitHub is not asked: what waits for a step there is done at the second look, as if somebody had done it.

type DemoSetup = {
  name: string;
  way: "github" | "key" | null;
  read: boolean;
  told: boolean;
  key: string;
  looks: number;
};
const setups = new Map<string, DemoSetup>();
const connectMeta = { check_seconds: 5, check_minutes: 15 };
const demoKey = () => `ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI${hex(32)} sudoo-demo`;
for (const entry of pushRepositories.filter((found) => found.setup === "key"))
  setups.set(entry.repo, { name: entry.name, way: "key", read: false, told: false, key: demoKey(), looks: 0 });
const setupState = (name: string, secret?: string, looked = false) => {
  const rid = name.toLowerCase();
  const setup = setups.get(rid);
  const entry =
    pushRepositories.find((found) => found.repo === rid) ??
    (github.connected && REPOS.some((repo) => `${OWNER}/${repo.name}`.toLowerCase() === rid)
      ? pushRepository(name, {}) // the App reads it, as the list of repositories says
      : pushRepository(name, { connected_by: "public", app_tells: false }));
  const owner = name.split("/")[0]!;
  const connected = entry.connected_by !== "public";
  const step = setup
    ? !setup.read
      ? setup.way!
      : setup.way === "key" && !setup.told
        ? "messages"
        : "done"
    : connected
      ? entry.set_up || entry.app_tells
        ? "done"
        : "messages"
      : "choose";
  const way = setup?.way ?? (entry.connected_by === "deploy-key" ? "key" : connected ? "github" : null);
  const app = github.app;
  const here = app?.installations.find((found) => found.account.toLowerCase() === owner.toLowerCase());
  const action = !app
    ? can("settings.manage")
      ? "create"
      : "ask"
    : here
      ? connected && entry.connected_by === "github-app"
        ? "ready"
        : "choose"
      : app.public
        ? connected && entry.connected_by === "github-app"
          ? "ready"
          : "install"
        : "elsewhere";
  return {
    repo: rid,
    name,
    way,
    step,
    started: !!setup,
    reading: looked
      ? {
          ok: step === "done" || step === "messages",
          reason:
            step === "github" ? "app_waiting" : step === "key" ? "key_missing" : step === "choose" ? "private" : null,
        }
      : null,
    github: {
      action,
      url: action === "choose" ? (here?.settings_url ?? "") : action === "install" ? app!.install_url : "",
      possible: ["ready", "choose", "install", "create"].includes(action),
      public: !!app?.public,
      app_owner: app?.owner.login ?? null,
      owner_type: app ? null : "Organization",
    },
    instant: step === "done",
    key: step === "key" ? { public_key: setup!.key, page_url: `https://github.com/${name}/settings/keys/new` } : null,
    messages: { ...entry, new_page_url: `${entry.page_url}/new`, address_public: true, ...(secret ? { secret } : {}) },
  };
};
const repositoryRow = (name: string) => {
  let entry = pushRepositories.find((found) => found.repo === name.toLowerCase());
  if (!entry) {
    entry = pushRepository(name, { connected_by: "public", app_tells: false });
    pushRepositories.push(entry);
  }
  return entry;
};
/** The step GitHub was waited for is done. */
const stepDone = (setup: DemoSetup) => {
  const entry = repositoryRow(setup.name);
  const at = deployKeys.findIndex((found) => found.repo === entry.repo);
  if (!setup.read) {
    setup.read = true;
    if (setup.way === "github") {
      if (at >= 0) deployKeys.splice(at, 1);
      Object.assign(entry, {
        connected_by: "github-app",
        app_tells: true,
        set_up: false,
        address: null,
        state: "off",
        setup: null,
      });
      Object.assign(entry, { last_refused: null, missed: null, via: null });
    } else {
      if (at < 0)
        deployKeys.push({
          repo: entry.repo,
          spelling: setup.name,
          public_key: setup.key,
          created: Date.now() / 1000,
          github_url: `https://github.com/${setup.name}/settings/keys/new`,
        });
      Object.assign(entry, { connected_by: "deploy-key", app_tells: false, setup: "messages" });
    }
    github.deploy_keys = deployKeys.length;
  } else {
    setup.told = true;
    Object.assign(entry, { state: "ready", last_refused: null, setup: null });
  }
};
const pastedName = (text: string) =>
  /^(?:\S*github\.com[/:]+)?([\w-]+\/[\w.-]+?)(?:\.git)?(?:[/?#].*)?$/i.exec(text.trim())?.[1];
route("POST", "/repository-setup", ({ body }) => {
  need("github.manage");
  const name = pastedName(String(body.repo ?? ""));
  if (!name)
    throw new Problem(
      400,
      "Paste the address of a repository on GitHub, for example https://github.com/company/repository.",
    );
  return ok(setupState(repositoryRowName(name), undefined, true), connectMeta);
});
const repositoryRowName = (name: string) =>
  pushRepositories.find((found) => found.repo === name.toLowerCase())?.name ?? name;
route("GET", "/repository-setup/:owner/:repo", ({ params, query }) => {
  need("github.manage");
  const name = repositoryRowName(`${params.owner}/${params.repo}`);
  const setup = setups.get(name.toLowerCase());
  const asks = query.get("check") === "true" ? !setup?.read : !!setup?.read && repositoryRow(name).set_up;
  if (setup && asks && ++setup.looks >= 2) {
    setup.looks = 0;
    stepDone(setup);
  }
  return ok(setupState(name, undefined, query.get("check") === "true"), connectMeta);
});
route("POST", "/repository-setup/:owner/:repo/way", ({ params, body }) => {
  need("github.manage");
  const way = body.way === "github" ? "github" : "key";
  const name = repositoryRowName(`${params.owner}/${params.repo}`);
  if (way === "github" && !github.app) throw offline("Connecting GitHub (it opens GitHub)");
  const entry = repositoryRow(name);
  const known = setups.get(entry.repo);
  if (known?.way !== way || way === "github") {
    const read = entry.connected_by === (way === "key" ? "deploy-key" : "github-app");
    setups.set(entry.repo, { name, way, read, told: read && entry.set_up, key: demoKey(), looks: 0 });
    entry.setup = !read ? way : way === "key" && !entry.set_up ? "messages" : null;
  }
  return ok(setupState(name), connectMeta);
});
route("POST", "/repository-setup/:owner/:repo/key", ({ params }) => {
  need("github.manage");
  const setup = setups.get(`${params.owner}/${params.repo}`.toLowerCase());
  if (!setup) throw new Problem(404, "No setup of this repository is open.");
  setup.key = demoKey();
  return ok(setupState(setup.name), connectMeta, 201);
});
route("POST", "/repository-setup/:owner/:repo/messages", ({ params }) => {
  need("github.manage");
  const name = repositoryRowName(`${params.owner}/${params.repo}`);
  const entry = repositoryRow(name);
  const setup = setups.get(entry.repo);
  if (setup) Object.assign(setup, { told: false, looks: 0 });
  else setups.set(entry.repo, { name, way: "key", read: true, told: false, key: "", looks: 0 });
  Object.assign(entry, {
    set_up: true,
    address: pushAddress(hex(1)),
    state: "waiting",
    missed: null,
    last_refused: null,
  });
  Object.assign(entry, { last_push: null, via: null, setup: "messages" });
  return ok(setupState(name, hex(64)), connectMeta, 201);
});
route("DELETE", "/repository-setup/:owner/:repo", ({ params }) => {
  need("github.manage");
  const rid = `${params.owner}/${params.repo}`.toLowerCase();
  if (!setups.delete(rid)) throw new Problem(404, "No setup of this repository is open.");
  const entry = pushRepositories.find((found) => found.repo === rid);
  if (entry) entry.setup = null;
  return none();
});
route("GET", "/github/app", () => {
  need("github.manage", "/api/v1/github/app");
  return ok(github, { can_manage: can("settings.manage") });
});
route("POST", "/github/app/manifest", () => {
  need("settings.manage");
  throw offline("Connecting a GitHub App (it opens GitHub)");
});
route("POST", "/github/app", () => {
  throw offline("Connecting a GitHub App");
});
route("DELETE", "/github/app", () => {
  need("settings.manage");
  const app = github.app;
  github.app = null;
  github.connected = false;
  return ok({
    settings_url: app?.settings_url ?? "",
    installations: (app?.installations ?? []).map((i) => ({ account: i.account, settings_url: i.settings_url })),
  });
});
route("POST", "/github/app/installations", () => {
  throw offline("Installing the GitHub App");
});
route("POST", "/github/app/installations/sync", () => {
  need("settings.manage");
  return ok(github.app?.installations ?? []);
});
route("DELETE", "/github/app/installations/:id", ({ params }) => {
  need("settings.manage");
  if (github.app) github.app.installations = github.app.installations.filter((i) => String(i.id) !== params.id);
  return none();
});
route("GET", "/github/repositories", ({ query }) => {
  need("instances.create");
  const words = (query.get("q") ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const manages = can("github.manage");
  const free =
    settings.find((s) => s.key === "repositories_without_project")?.value !== "project_managers" ||
    can("projects.manage");
  const used = new Map([...projects.values()].map((p) => [p.repository.toLowerCase(), p] as const));
  const fromApp = new Map((github.connected ? REPOS : []).map((r) => [`${OWNER}/${r.name}`.toLowerCase(), r] as const));
  const rows = new Map(
    pushRepositories
      .filter((entry) => github.connected || entry.connected_by !== "github-app")
      .map((entry) => [entry.repo, withStatus(entry)]),
  );
  const list = [...new Set([...fromApp.keys(), ...rows.keys()])]
    .filter((rid) => words.every((w) => rid.includes(w)))
    .filter((rid) => (used.has(rid) ? seesProject(used.get(rid)!.access) : free && (fromApp.has(rid) || manages)))
    .map((rid): GitHubRepository => {
      const there = fromApp.get(rid);
      const row = rows.get(rid);
      const project = used.get(rid);
      const name = row?.name ?? `${OWNER}/${there!.name}`;
      return {
        full_name: name,
        url: `https://github.com/${name}`,
        private: there ? true : null,
        default_branch: there?.defaultBranch ?? null,
        description: there?.description ?? "",
        pushed_at: there ? iso(OPENED - there.pushedAgo) : row?.last_push ? iso(row.last_push.at * 1000) : null,
        account: name.split("/")[0]!,
        connected_by: row?.connected_by ?? "github-app",
        status: row?.status ?? "connected",
        can_connect: manages,
        project: project ? { id: project.id, name: project.name } : null,
      };
    })
    .sort((a, b) => (b.pushed_at ?? "").localeCompare(a.pushed_at ?? ""));
  return ok(list, {
    connected: github.connected,
    total: list.length,
    complete: true,
    installations: (free ? (github.app?.installations ?? []) : []).map((i) => ({
      account: i.account,
      settings_url: i.settings_url,
    })),
  });
});
route("GET", "/repositories/branches", ({ query }) => {
  need("instances.view");
  const url = query.get("url") ?? "";
  const repo = findRepo(url);
  if (repo) return ok({ branches: repo.branches, default: repo.defaultBranch });
  if (/github\.com[/:][\w.-]+\/[\w.-]+/.test(url)) return ok({ branches: ["main", "develop"], default: "main" });
  throw new Problem(400, "Enter a repository address, for example https://github.com/your-company/odoo-addons.");
});
route("GET", "/repositories/access", ({ query }) => {
  need("instances.view");
  const url = query.get("url") ?? "";
  const submodules = findRepo(url)
    ? [
        {
          url: "https://github.com/OCA/web",
          role: "submodule" as const,
          ok: true,
          problem: null,
          via: "public" as const,
          fix: null,
        },
      ]
    : [];
  return ok(
    {
      repositories: [
        { url, role: "main", ok: true, problem: null, via: findRepo(url) ? "github-app" : "public", fix: null },
        ...submodules,
      ],
      all_ok: true,
    },
    { can_manage_keys: can("github.manage"), github_app: true },
  );
});

// the check before creating (repos/access_check.py): every repository reads, except the demo's "private" one, whose
// private submodule the panel was never given access to (so the form shows how the problem looks)
route("GET", "/repositories/access-check", ({ query }) => {
  need("instances.view");
  const url = query.get("url") ?? "";
  const branch = query.get("branch") ?? "";
  if (!branch) throw new Problem(400, "The field 'branch' is required.");
  const name = /github\.com[/:]([\w.-]+\/[\w.-]+?)(?:\.git)?\/?$/.exec(url)?.[1] ?? url;
  const problems = /private/i.test(name)
    ? [
        {
          code: "submodule_access" as const,
          message: `The panel cannot read the repository of the submodule vendor/payroll (${name.split("/")[0]}/payroll-private).`,
          hint: `Give the panel access to ${name.split("/")[0]}/payroll-private on the Code access page, then check again.`,
          fix: { url: "/github", label: "Open code access" },
          repository: `${name.split("/")[0]}/payroll-private`,
          path: "vendor/payroll",
        },
      ]
    : [];
  return ok({ enabled: true, ok: problems.length === 0, problems, checked_at: Date.now() / 1000 });
});

// ---------------------------------------------------------------- documentation

route("GET", "/docs", () => ok(DOCS));
route("GET", "/docs/:*path", ({ params }) => {
  const page = docPage(params.path!);
  if (!page) throw new Problem(404, "This page does not exist.");
  return ok(page);
});

// ---------------------------------------------------------------- plugins and the marketplace

const unfinishedPluginJobs = () =>
  jobs.filter((j) => j.instance === "panel:plugins" && (j.status === "running" || j.status === "queued")).reverse();
const pluginOf = new Map<string, { plugin: string; restarts: boolean }>(); // by the job's id
const pluginWork = () => unfinishedPluginJobs().map((job) => ({ ...pluginOf.get(job.id)!, job }));

function pluginJob(id: string, title: string, steps: string[], onDone: () => void, kind = "plugin-install") {
  need("settings.manage");
  if (pluginWork().some((work) => work.plugin === id))
    throw new Problem(409, "This plugin is being worked on already. Wait until that has finished.");
  const before = unfinishedPluginJobs();
  const job = startJob({
    instance: "panel:plugins",
    action: title,
    kind,
    steps,
    seconds: 1.6,
    panel: true,
    waits: () => before.some((j) => j.status === "running" || j.status === "queued"),
    context: { name: id, database: "", version: "", edition: "community" },
    onDone: () => {
      onDone();
      publish("plugins", "", {});
    },
  });
  pluginOf.set(job.id, { plugin: id, restarts: !dataOnly(id) });
  publish("plugins", "", {});
  return accepted(job);
}

/** A visual effect or a colour plugin: data only, so nothing restarts for it. */
const dataOnly = (id: string) => !!EFFECTS[id] || !!COLOURS[id];
const switchedOn = (id: string) => {
  turnedOn(id);
  coloursTurnedOn(id);
};

route("GET", "/plugins", () => {
  need("plugins.view", "/api/v1/plugins");
  const shown = plugins.map((plugin) => ({ ...plugin, icon_url: PLUGIN_ICONS[plugin.id] ?? null }));
  return ok(shown, { restart_pending: false });
});
route("GET", "/plugins/notices", () => ok([]));
route("GET", "/plugins/work", () => {
  need("plugins.view", "/api/v1/plugins/work");
  return ok(pluginWork());
});
route("GET", "/health", () => {
  need("plugins.view", "/api/v1/health");
  return ok({ status: "ok", problems: [], plugins: [] });
});
route("POST", "/plugins", ({ body }) => {
  const entry = catalog().find((p) => p.id === body.id);
  if (!entry) throw new Problem(404, "This plugin is not in the marketplace.");
  if (entry.tier === "paid" && entry.action === "buy") throw offline("Buying a plugin");
  return pluginJob(
    entry.id,
    `Install ${entry.name}`,
    [
      "Downloading the package",
      "Checking its signature",
      "Backing up the panel's data",
      "Installing",
      ...(dataOnly(entry.id) ? [] : ["Restarting the backend"]),
    ],
    () => {
      const existing = plugins.findIndex((p) => p.id === entry.id);
      const plugin = {
        id: entry.id,
        name: entry.name,
        version: entry.latest_version?.version ?? "1.0.0",
        type: entry.type,
        tier: entry.tier,
        description: entry.description,
        publisher: entry.publisher,
        permissions: dataOnly(entry.id) ? [] : ["alerts.read"],
        enabled: !dataOnly(entry.id) || body.turn_on === true,
        status: !dataOnly(entry.id) || body.turn_on === true ? ("active" as const) : ("disabled" as const),
        loaded: true,
        restart_pending: false,
        licence: null,
        latest_version: entry.latest_version?.version ?? null,
        update_available: false,
        installed_at: iso(Date.now()),
        installed_by: ME,
      };
      if (existing >= 0) plugins[existing] = plugin;
      else plugins.push(plugin);
      if (plugin.enabled) switchedOn(entry.id);
      record(ME, "plugin installed", { detail: `${entry.id} ${plugin.version}` });
    },
  );
});
route("POST", "/plugins/:id/update", ({ params }) => {
  const plugin = plugins.find((p) => p.id === params.id);
  if (!plugin) throw new Problem(404, "This plugin is not installed.");
  return pluginJob(
    plugin.id,
    `Update ${plugin.name}`,
    ["Downloading the package", "Checking its signature", "Installing", "Restarting the backend"],
    () => {
      plugin.version = plugin.latest_version ?? plugin.version;
      plugin.update_available = false;
    },
  );
});
const installedPlugin = (id: string) => {
  need("settings.manage");
  const plugin = plugins.find((p) => p.id === id);
  if (!plugin) throw new Problem(404, "This plugin is not installed.");
  return plugin;
};
const pluginPage = (id: string) => ok(askAi.settingsPage(id, installedPlugin(id).name));
route("GET", "/plugins/:id/settings", ({ params }) => pluginPage(params.id!));
route("PATCH", "/plugins/:id/settings", ({ params, body }) => {
  const plugin = installedPlugin(params.id!);
  const page = askAi.settingsPage(plugin.id, plugin.name);
  const changes = (body.settings ?? {}) as Record<string, unknown>;
  if (page.settings.some((s) => s.type === "secret" && s.key in changes)) confirmed();
  askAi.saveSettings(plugin.id, changes);
  record(ME, "plugin settings changed", { detail: `${plugin.id}: ${Object.keys(changes).sort().join(", ")}` });
  return pluginPage(plugin.id);
});
route("PUT", "/plugins/:id/projects", ({ params, body }) => {
  const plugin = installedPlugin(params.id!);
  askAi.setProjects(plugin.id, body as { all: boolean; projects: string[] });
  record(ME, "plugin projects changed", { detail: plugin.id });
  return pluginPage(plugin.id);
});
route("PUT", "/plugins/:id/hosts/:name", ({ params, body }) => {
  const plugin = installedPlugin(params.id!);
  if (body.approved === true) confirmed();
  askAi.approveHost(plugin.id, params.name!, body.approved === true);
  record(ME, body.approved ? "plugin address approved" : "plugin address approval withdrawn", { detail: plugin.id });
  return pluginPage(plugin.id);
});

/** What a question is about, and whether this person may ask and it failed (src/sudoo/ask_ai/service.py). */
function askAiAbout(params: Record<string, string | undefined>) {
  need("instances.view");
  const project = projectOf(params.id!);
  const kind = params.kind as "build" | "check" | "instance";
  const target = params.target!;
  let branch = "";
  let failed = false;
  if (kind === "instance") {
    const instance = instances.get(target);
    if (!instance || instance.project?.id !== project.id) throw new Problem(404, "There is no such instance.");
    branch = instance.git.branch ?? "";
    failed = !!instance.update_failure;
  } else {
    const entry = findEntry(
      project.id,
      target.split(".")[0]!,
      branchList(project).map((b) => ({ name: b.name, instances: b.instances })),
    );
    if (!entry) throw new Problem(404, "There is no such build in this project.");
    branch = entry.branch;
    failed = kind === "check" || (entry.type === "build" && entry.status === "failed");
  }
  let may = true;
  try {
    needInProject(project, "instances.update", branch);
  } catch {
    may = false;
  }
  const on = plugins.some((p) => p.id === askAi.HELPER && p.enabled);
  const about = { project: project.id, branch, kind, target };
  return { about, state: askAi.state(about, may, failed, setting("ask_ai_enabled") === true, on) };
}
route("GET", "/projects/:id/ask-ai/:kind/:target", ({ params }) => ok(askAiAbout(params).state));
route("POST", "/projects/:id/ask-ai/:kind/:target", ({ params, body }) => {
  const { about, state } = askAiAbout(params);
  if (!state.available) throw new Problem(409, "This cannot be asked now.");
  record(ME, "asked AI", { detail: `${about.kind} in ${about.project} [${askAi.HELPER}]` });
  return ok(askAi.ask(about, ME, String(body.question ?? ""), String(body.language ?? "en")));
});
route("POST", "/ask-ai/questions/:id/cancel", ({ params }) => ok(askAi.cancel(params.id!)));
route("GET", "/ask-ai/usage", () => {
  need("settings.manage");
  return ok(askAi.spent(Number(setting("ask_ai_questions_per_month")), Number(setting("ask_ai_tokens_per_month"))));
});

route("POST", "/plugins/:id/:verb", ({ params }) => {
  need("settings.manage");
  const plugin = plugins.find((p) => p.id === params.id);
  if (!plugin) throw new Problem(404, "This plugin is not installed.");
  plugin.enabled = params.verb === "enable";
  plugin.status = plugin.enabled ? "active" : "disabled";
  if (plugin.enabled) switchedOn(plugin.id);
  publish("plugins", "", {});
  return ok(plugin);
});
route("DELETE", "/plugins/:id", ({ params }) => {
  const plugin = plugins.find((p) => p.id === params.id);
  if (!plugin) throw new Problem(404, "This plugin is not installed.");
  return pluginJob(
    plugin.id,
    `Uninstall ${plugin.name}`,
    ["Backing up the panel's data", "Removing the plugin", "Restarting the backend"],
    () => {
      plugins.splice(plugins.indexOf(plugin), 1);
    },
    "plugin-uninstall",
  );
});
route("GET", "/colours", () => {
  need("plugins.view");
  return ok(colourItems(setting), { allowed: setting("colour_plugins") !== false, marketplace: true });
});
route("PATCH", "/colours/:id", ({ params, body }) => {
  need("settings.manage");
  const item = configureColours(params.id!, body, setting);
  if (!item) throw new Problem(404, "This colour plugin is not installed.");
  publish("plugins", "", {});
  return ok(item);
});
route("GET", "/visual-effects", () => {
  need("plugins.view");
  return ok(effectItems(setting), { allowed: setting("visual_effects") !== false, marketplace: true });
});
route("GET", "/visual-effects/current", () => {
  const current = currentEffect(setting);
  if (!current) throw new Problem(404, "No visual effect shows now.");
  return ok(current);
});
route("PATCH", "/visual-effects/:id", ({ params, body }) => {
  need("settings.manage");
  const item = configureEffect(params.id!, body, setting);
  if (!item) throw new Problem(404, "This effect is not installed.");
  publish("plugins", "", {});
  return ok(item);
});
route("GET", "/marketplace", () =>
  ok({ ...marketplace, recommended_above: Number(setting("marketplace_recommended_above") ?? 6) }),
);
route("POST", "/marketplace/heartbeat", () => {
  marketplace.last_heartbeat_at = iso(Date.now());
  return ok(marketplace);
});
route("POST", "/marketplace/link", () => {
  throw offline("Linking this panel to an app.sudoo.sh account");
});
route("POST", "/marketplace/unlink", () => {
  throw offline("Logging this panel out of its app.sudoo.sh account");
});
route("GET", "/marketplace/catalog", ({ query }) => {
  need("plugins.view");
  const q = (query.get("q") ?? "").toLowerCase();
  const type = query.get("type");
  const tier = query.get("tier");
  const list: CatalogPlugin[] = catalog().filter(
    (p) =>
      (!q || `${p.name} ${p.description} ${p.tags.join(" ")}`.toLowerCase().includes(q)) &&
      (!type || p.type === type) &&
      (!tier || p.tier === tier),
  );
  return ok(list, { total: list.length });
});
route("GET", "/marketplace/catalog/:id", ({ params }) => {
  const entry = catalog().find((p) => p.id === params.id);
  if (!entry) throw new Problem(404, "This plugin is not in the marketplace.");
  return ok({ id: entry.id, homepage: null, permissions: ["alerts.read"], plans: entry.plans });
});
route("GET", "/marketplace/recommendations", () => ok(recommendations()));
route("GET", "/marketplace/categories", () => ok(categories()));
route("GET", "/marketplace/icons/:id", () => {
  throw new Problem(404, "No icon.");
});
route("GET", "/marketplace/billing", () =>
  ok({
    payments_enabled: false,
    linked: true,
    account_name: "Example Integrator",
    can_buy: false,
    reason: "payments_disabled",
    currency: "usd",
    manage_url: null,
  }),
);
route("POST", "/marketplace/checkout-sessions", () => {
  throw offline("Buying a plugin");
});
route("GET", "/marketplace/checkout-sessions", () => ok([]));
route("GET", "/marketplace/checkout-sessions/:id", () => {
  throw new Problem(404, "This purchase does not exist.");
});
route("GET", "/marketplace/receipts", () => ok([]));

// ---------------------------------------------------------------- projects (src/sudoo/web/v1/projects.py)

function projectOf(id: string): DemoProject {
  const found = projects.get(id);
  if (!found || !seesProject(found.access)) throw new Problem(404, "This project does not exist.");
  return found;
}

/** `permission` in a project (and branch): the role, then the project's access and the branch's lock. */
function needInProject(project: DemoProject, permission: Permission, branch?: string, path = "") {
  need(permission, path);
  try {
    needIn(project.access, permission, project.name, branch);
  } catch (error) {
    record(ME, `refused: ${path || permission}`, { ok: false, detail: `${project.id}${branch ? ` ${branch}` : ""}` });
    throw error;
  }
}

function projectMeta(project: DemoProject) {
  const c = capacity();
  return {
    default_branch: project.repo?.defaultBranch ?? null,
    branches_error: null,
    branches_read_at: iso(Date.now() - 12 * 1000),
    capacity: {
      comfortable: c.comfortable,
      running: c.running,
      headroom: c.headroom,
      warning: c.warning,
      message: c.message,
      overloaded: c.overloaded,
    },
    production_limit: Number(setting("project_production_branches") ?? 1) || null,
    server_production_limit: Number(setting("max_production_instances") ?? 0) || null,
    commit_statuses: { available: statusesAvailable(project) },
    permissions: permissionsIn(project.access).filter((p) => (PROJECT_SCOPED as string[]).includes(p)),
  };
}

const PROJECT_SCOPED: Permission[] = [
  "instances.view",
  "instances.logs",
  "instances.update",
  "instances.operate",
  "instances.create",
  "instances.restore",
  "instances.delete",
  "instances.credentials",
  "instances.connect",
  "instances.resources",
  "instances.shell",
  "instances.database_shell",
  "caught_mail.view",
  "caught_mail.manage",
  "backups.manage",
  "offsite.restore",
  "offsite.delete",
  "domains.manage",
  "projects.manage",
  "branches.create",
  "projects.access",
  "projects.resources",
];

const publishProject = (project: DemoProject) => publish("project", project.id, projectResource(project));

route("GET", "/projects", () => {
  need("instances.view");
  const list = [...projects.values()]
    .filter((p) => seesProject(p.access))
    .sort((a, b) => a.name.localeCompare(b.name))
    .map(projectResource);
  const loose = can("projects.manage") && !sandboxChosen ? plainOffer() : [];
  return ok(list, { standalone: [], total: list.length, sandbox_offer: loose });
});

let sandboxChosen = false;
const loneProjects = () =>
  [...projects.values()].filter((p) => p.plain && p.created_by === "system" && membersOf(p.id).length === 1);
const plainOffer = () =>
  loneProjects()
    .flatMap((p) => membersOf(p.id).map((i) => i.name))
    .sort();

route("POST", "/projects/sandbox", ({ body }) => {
  need("projects.manage", "/api/v1/projects/sandbox");
  const moved: string[] = [];
  const removed: string[] = [];
  if (body.keep !== true && !sandboxChosen) {
    const lone = loneProjects();
    if (lone.length) {
      PROJECT_NAMES.sandbox = "Sandbox";
      projects.set("sandbox", {
        ...lone[0]!,
        id: "sandbox",
        name: "Sandbox",
        created_by: "omar",
        created_at: Math.round(Date.now() / 1000),
      });
      for (const p of lone) {
        for (const instance of membersOf(p.id)) {
          instance.project = projectReference("sandbox");
          moved.push(instance.name);
        }
        projects.delete(p.id);
        removed.push(p.id);
      }
    }
  }
  sandboxChosen = true;
  return ok({ project: moved.length ? "sandbox" : null, moved: moved.sort(), removed });
});

route("GET", "/projects/repository-owners", () => {
  need("projects.manage");
  return ok(
    (github.app?.installations ?? []).map((i) => ({
      account: i.account,
      account_type: i.account_type,
      possible: true,
      reason: "ok",
      message: "",
      url: "",
      label: "",
    })),
    { connected: true },
  );
});

route("POST", "/projects/:id/github/check", ({ params }) => {
  need("projects.manage", `/api/v1/projects/${params.id}/github/check`);
  const project = projectOf(params.id!);
  const owner = project.repository.split("/")[0];
  record(ME, "GitHub connection checked", { detail: `${project.id}: warning (permissions: warning)` });
  return ok({
    status: "warning",
    checked_at: iso(Date.now()),
    checks: [
      {
        id: "repository",
        status: "ok",
        message: `The server can read ${project.repository} through the panel's app.`,
        fix: null,
      },
      {
        id: "installation",
        status: "ok",
        message: `The panel's app is added to ${owner} (selected repositories) and covers ${project.repository}.`,
        fix: {
          url: `https://github.com/organizations/${owner}/settings/installations`,
          label: "Open the installation",
        },
      },
      {
        id: "permissions",
        status: "warning",
        message:
          "Contents and Metadata can be read; Commit statuses: write is not granted, so builds are not shown on the repository's commits.",
        fix: { url: `https://github.com/organizations/${owner}/settings/installations`, label: "Review permissions" },
      },
      {
        id: "webhook",
        status: "ok",
        message:
          "The notifications go to this panel and the latest of this repository's deliveries (push, 2026-11-22T08:41:12Z) arrived.",
        fix: null,
      },
      { id: "submodules", status: "ok", message: "All 2 submodules can be read (1 with an access key).", fix: null },
    ],
  });
});

// project names are unique in the panel, compared as normalName compares them (projects.claim_name)
const nameOwner = (name: string, except?: string) =>
  [...projects.values()].find((p) => p.id !== except && normalName(p.name) === normalName(name))?.id ?? null;
/** A name with invisible or direction-changing characters is refused, as the server does (web/validation.py). */
const refuseHidden = (value: unknown, key = "name") => {
  if (typeof value === "string" && hasHiddenCharacters(value))
    throw new Problem(
      400,
      getLocale() === "ar"
        ? `يحتوي الحقل '${key}' على محارف غير مرئية أو محارف تحكم (مثل علامات الاتجاه من اليمين إلى اليسار). احذفها واكتبه من جديد.`
        : `The field '${key}' contains invisible or control characters (such as right-to-left marks). Remove them and type it again.`,
    );
};
const nameTaken = (name: string) =>
  getLocale() === "ar"
    ? `يوجد مشروع آخر باسم «${name}». اختر اسمًا آخر.`
    : `Another project is already called “${name}”. Choose another name.`;

route("GET", "/projects/name-check", ({ query }) => {
  need("projects.manage", "/api/v1/projects/name-check");
  refuseHidden(query.get("name"));
  const name = cleanName(String(query.get("name") ?? "").slice(0, 60));
  if (!name) throw new Problem(400, "Give the name to check.");
  const except = query.get("project") ?? undefined;
  const current = except ? projects.get(except) : undefined;
  const available = (!!current && normalName(current.name) === normalName(name)) || !nameOwner(name, except);
  return ok({ name, available, message: available ? null : nameTaken(name) });
});

route("GET", "/projects/repository-app", ({ query }) => {
  const project = query.get("project") ? projectOf(query.get("project")!) : undefined;
  if (project) needInProject(project, "projects.manage");
  else need("projects.manage", "/api/v1/projects");
  if ((project ? project.framework : query.get("framework")) !== erpnext.FRAPPE || !erpnext.offered())
    throw new Problem(400, "A project of this framework has no repository of its own.");
  if (project && !project.plain) throw new Problem(409, `${project.name} has a repository already.`);
  const found = appBranches.look(query.get("repository"), project);
  freeRepository(found.repository);
  return ok(found);
});

/** Refuses a repository that has a project. */
function freeRepository(repository: string) {
  const other = [...projects.values()].find((p) => p.repository.toLowerCase() === repository.toLowerCase());
  if (other) throw new Problem(409, `${repository} belongs to the project ${other.name} already.`);
}

/** POST /projects for a framework whose projects have one app as their repository (web/v1/project_apps.py). */
function createAppProject(body: Record<string, unknown>): Answer {
  if (body.framework !== erpnext.FRAPPE || !erpnext.offered()) throw new Problem(400, NOT_OFFERED);
  const repo = appBranches.appRepository(body.repository);
  const repository = `${OWNER}/${repo.name}`;
  freeRepository(repository);
  const code = appBranches.chosenCode(repo, body);
  const { id, name } = newProjectName(body, repository);
  PROJECT_NAMES[id] = name;
  const project: DemoProject = {
    ...plainProject(id, name, erpnext.FRAPPE),
    plain: false,
    repository,
    repo,
    code,
    origin: "linked",
  };
  projects.set(id, project);
  record(ME, "project created", { detail: `${id}: linked ${repository}` });
  publishProject(project);
  return created({ ...projectResource(project), default_branch: repo.defaultBranch });
}

/** POST /projects/<id>/connect-repository for such a project: its instances on a branch of the app become the branch's. */
function connectAppProject(project: DemoProject, body: Record<string, unknown>): Answer {
  const repo = appBranches.appRepository(body.repository);
  const repository = `${OWNER}/${repo.name}`;
  freeRepository(repository);
  const code = appBranches.chosenCode(repo, body, project);
  const adopted = appBranches.adoptable(project, repo);
  Object.assign(project, { repository, repo, code, plain: false });
  for (const { instance: name, branch } of adopted) {
    const instance = instances.get(name)!;
    erpnext.onBranch(instance, repoUrl(repo.name), branch);
    project.stages[branch] = instance.stage;
    announce(instance);
  }
  record(ME, "repository connected", { detail: `${project.id}: ${repository}` });
  publishProject(project);
  return ok({
    ...projectResource(project),
    default_branch: repo.defaultBranch,
    adopted: adopted.map((one) => one.instance),
  });
}

route("GET", "/projects/:id", ({ params }) => {
  need("instances.view");
  const project = projectOf(params.id!);
  // each branch carries the code checks of its newest build (checks/), for the branch list's badge
  const branches = branchList(project).map((b) => ({
    ...b,
    checks: branchBuilds(project.id, b.name, b.instances).find((e) => e.type === "build")?.checks ?? null,
  }));
  const loose = membersOf(project.id).filter((i) => i.source === "plain" && !i.git.branch);
  const plain = loose.map((i) => i.name).sort();
  return ok({ ...projectResource(project), branches_list: branches, plain_instances: plain }, projectMeta(project));
});

/** The name and the id of a new project of `repository`: the name sent, else one made from the repository's. */
function newProjectName(body: Record<string, unknown>, repository: string): { id: string; name: string } {
  refuseHidden(body.name);
  let shown = cleanName(String(body.name ?? "").slice(0, 60));
  if (shown && nameOwner(shown)) throw new Problem(409, nameTaken(shown));
  if (!shown) {
    const base = friendlyName(repository);
    shown = [
      base,
      `${base} (${repository.split("/")[0]})`,
      ...Array.from({ length: 98 }, (_, n) => `${base} ${n + 2}`),
    ].find((n) => !nameOwner(n))!;
  }
  let id = slug(shown).slice(0, 36) || "project";
  for (let n = 2; projects.has(id); n++) id = `${slug(shown).slice(0, 33)}-${n}`;
  return { id, name: shown };
}

route("POST", "/projects", ({ body }) => {
  need("projects.manage", "/api/v1/projects");
  if (body.framework && body.framework !== "odoo") return createAppProject(body);
  const version = String(body.odoo_version ?? "");
  if (!DEMO_VERSIONS.includes(version)) throw new Problem(400, "Choose an Odoo version from the list.");
  const edition = body.edition === "enterprise" ? "enterprise" : "community";
  const create = body.create as Record<string, unknown> | undefined;
  let repository: string;
  let repo = null;
  if (create) {
    need("github.manage");
    const name = String(create.name ?? "").trim();
    if (!/^[A-Za-z0-9._-]{1,100}$/.test(name) || name === "." || name === "..")
      throw new Problem(400, "This is not a repository name the code host accepts (letters, digits, '.', '-', '_').");
    if (REPOS.some((r) => r.name === name))
      throw new Problem(409, `${OWNER} has a repository named ${name} already. Choose another name.`);
    repository = `${String(create.owner ?? OWNER)}/${name}`;
  } else {
    const typed = String(body.repository ?? "")
      .trim()
      .replace(/^https:\/\/github\.com\//, "")
      .replace(/\.git$/, "")
      .replace(/\/$/, "");
    repo = findRepo(`https://github.com/${typed}`);
    if (!repo)
      throw new Problem(
        400,
        `The server cannot read ${typed || "this repository"}. In the demo, pick one of ${REPOS.map((r) => r.name).join(", ")}.`,
      );
    repository = `${OWNER}/${repo.name}`;
  }
  if ([...projects.values()].some((p) => p.repository.toLowerCase() === repository.toLowerCase()))
    throw new Problem(409, `${repository} has a project already.`);
  const { id, name: shown } = newProjectName(body, repository);
  const project: DemoProject = {
    id,
    name: shown,
    repository,
    repo,
    version,
    edition,
    origin: create ? "created" : "linked",
    created_at: Date.now(),
    created_by: ME,
    own: {},
    stages: {},
    autoCreated: {},
    access: openAccess(),
  };
  projects.set(id, project);
  PROJECT_NAMES[id] = shown;
  if (create) record(ME, "repository created on GitHub", { detail: repository });
  record(ME, "project created", { detail: `${id}: ${project.origin} ${repository}` });
  publishProject(project);
  return created({ ...projectResource(project), default_branch: repo?.defaultBranch ?? null });
});

route("POST", "/projects/:id/connect-repository", ({ params, body }) => {
  const project = projects.get(params.id!);
  if (!project) throw new Problem(404, "This project does not exist.");
  needInProject(project, "projects.manage");
  if (!project.plain) throw new Problem(409, `${project.name} has a repository already.`);
  if (project.framework) return connectAppProject(project, body);
  const typed = String(body.repository ?? "")
    .trim()
    .replace(/^https:\/\/github\.com\//, "")
    .replace(/\.git$/, "")
    .replace(/\/$/, "");
  if (!typed)
    throw new Problem(400, "Give the repository's address, for example https://github.com/company/repository.");
  const repo = findRepo(`https://github.com/${typed}`);
  if (!repo)
    throw new Problem(
      400,
      `The server cannot read ${typed}. In the demo, pick one of ${REPOS.map((r) => r.name).join(", ")}.`,
    );
  const repository = `${OWNER}/${repo.name}`;
  const other = [...projects.values()].find((p) => p.repository.toLowerCase() === repository.toLowerCase());
  if (other) throw new Problem(409, `${repository} belongs to the project ${other.name} already.`);
  project.repository = repository;
  project.repo = repo;
  delete project.plain;
  record(ME, "repository connected", { detail: `${project.id}: ${repository}` });
  publishProject(project);
  return ok({ ...projectResource(project), default_branch: repo.defaultBranch ?? null });
});

// ---------------------------------------------------------------- database upgrades (src/sudoo/upgrades/)

// as the panel offers them with ODOO_VERSIONS=auto and ODOO_MIN_VERSION=16.0 (src/sudoo/instances/odoo.py versions())
const DEMO_VERSIONS = ["16.0", "17.0", "18.0", "19.0", "20.0"];
const OPENUPGRADE_REPOSITORY = "https://github.com/OCA/OpenUpgrade";
const ODOO_TERMS = "https://www.odoo.com/documentation/18.0/legal/terms/enterprise.html#upgrade-services";
interface DemoUpgrade {
  state: Upgrade["state"];
  target: string | null;
  branch: string | null;
  report: UpgradeReport | null;
  staging: string | null;
  tested_at: string | null;
  promotion: Upgrade["promotion"];
  previous?: { version: string; branch: string | null };
  history: Upgrade["history"];
}
const upgrades = new Map<string, DemoUpgrade>();
const upgradeOf = (name: string): DemoUpgrade =>
  upgrades.get(name) ??
  (upgrades.set(name, {
    state: null,
    target: null,
    branch: null,
    report: null,
    staging: null,
    tested_at: null,
    promotion: null,
    history: [],
  }),
  upgrades.get(name)!);
const upgradeMethod = (instance: Instance): UpgradeMethod =>
  odooOf(instance).edition === "enterprise" ? "enterprise" : "openupgrade";
const upgradeTargets = (instance: Instance) => {
  const major = Number(odooOf(instance).version.split(".")[0]);
  const later = DEMO_VERSIONS.filter((v) => Number(v.split(".")[0]) > major);
  return upgradeMethod(instance) === "enterprise" ? later : later.filter((v) => Number(v.split(".")[0]) === major + 1);
};
function rememberUpgrade(name: string, event: string, detail = "", values: Partial<DemoUpgrade> = {}) {
  const found = upgradeOf(name);
  Object.assign(found, values);
  found.history = [{ at: iso(Date.now()), user: ME, event, detail }, ...found.history].slice(0, 20);
  record(ME, `database upgrade: ${event}`, { instance: name, detail });
}
function upgradeResource(instance: Instance): Upgrade {
  const found = upgradeOf(instance.name);
  const targets = upgradeTargets(instance);
  const until = found.promotion?.rollback_until ? Date.parse(found.promotion.rollback_until) : 0;
  return {
    instance: instance.name,
    from_version: odooOf(instance).version,
    edition: odooOf(instance).edition,
    method: upgradeMethod(instance),
    allowed: true,
    targets,
    next: targets[0] ?? null,
    skips_versions: upgradeMethod(instance) === "enterprise",
    terms_url: upgradeMethod(instance) === "enterprise" ? ODOO_TERMS : null,
    openupgrade_source: upgradeMethod(instance) === "openupgrade" ? OPENUPGRADE_REPOSITORY : null,
    refusal: [...upgrades.values()].some((u) => u.staging === instance.name)
      ? `${instance.name} is the test instance of another upgrade.`
      : null,
    state: found.state,
    target: found.target,
    branch: found.branch,
    report: found.report,
    checked_at: found.report?.checked_at ?? null,
    staging: found.staging && instances.has(found.staging) ? found.staging : null,
    tested_at: found.tested_at,
    test_job: null,
    promotion: found.promotion,
    rollback_open: found.state === "promoted" && until > Date.now(),
    rollback_minutes: Number(setting("upgrade_rollback_minutes") ?? 60),
    rehearsal_keep_days: Number(setting("upgrade_rehearsal_keep_days") ?? 3),
    history: found.history,
  };
}
function upgradeTarget(instance: Instance, body: Record<string, unknown>): string {
  const targets = upgradeTargets(instance);
  const target = String(body.target ?? targets[0] ?? "");
  if (!targets.includes(target))
    throw new Problem(400, `Choose a version ${instance.name} can be upgraded to: ${targets.join(", ") || "none"}.`);
  return target;
}
function upgradeCode(instance: Instance, body: Record<string, unknown>) {
  if (upgradeMethod(instance) !== "enterprise") return;
  if (body.accept_odoo_terms !== true)
    throw new Problem(
      400,
      "This uses Odoo S.A.'s upgrade service under your Odoo Enterprise subscription and Odoo's terms: accept them first (\"accept_odoo_terms\": true).",
    );
  if (
    typeof body.subscription_code !== "string" ||
    !/^[A-Za-z0-9][A-Za-z0-9_.-]{3,99}$/.test(body.subscription_code.trim())
  )
    throw new Problem(
      400,
      "Enter the Odoo Enterprise subscription code of this database (letters, digits and dashes).",
    );
  // the demo never sends it anywhere: Odoo's upgrade service is simulated
}
const DEMO_MODULES = (prefix: string, target: string): UpgradeReport["modules"] => [
  { name: `${prefix}_sale`, version: "18.0.1.2.0", target_version: `${target}.1.0.0`, status: "ready" },
  { name: `${prefix}_stock`, version: "18.0.1.0.3", target_version: `${target}.1.0.0`, status: "ready" },
  { name: `${prefix}_reports`, version: "18.0.2.1.0", target_version: "18.0.2.1.0", status: "version_mismatch" },
];

route("GET", "/instances/:name/upgrade", ({ params }) => {
  needOn(params.name!, "instances.view");
  return ok(upgradeResource(instanceOf(params.name!)));
});
route("POST", "/instances/:name/upgrade/check", ({ params, body }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  const target = upgradeTarget(instance, body);
  const repo = instance.source === "repository";
  const prefix = (instance.project?.id ?? instance.name).split("-")[0]!.replace(/[^a-z]/g, "") || "custom";
  const modules = repo ? DEMO_MODULES(prefix, target) : [];
  const report: UpgradeReport = {
    instance: instance.name,
    from_version: odooOf(instance).version,
    target,
    edition: odooOf(instance).edition,
    method: upgradeMethod(instance),
    repository: instance.git.repository,
    branch: repo ? target : null,
    branch_exists: repo ? true : null,
    installed: ["base", "web", "sale_management", "stock", "account", ...modules.map((m) => m.name)],
    installed_count: 42,
    modules,
    warnings: modules.some((m) => m.status !== "ready")
      ? [
          {
            code: "modules_not_ready",
            text: `1 of the repository's modules is not ready for Odoo ${target}: ${prefix}_reports. A developer has to port it.`,
          },
        ]
      : [],
    blocking: [],
    checked_at: iso(Date.now()),
  };
  rememberUpgrade(
    instance.name,
    "pre-check",
    `to Odoo ${target}: ${modules.length} repository modules, ${modules.filter((m) => m.status !== "ready").length} not ready`,
    { report, target, branch: repo ? target : null, state: upgradeOf(instance.name).state ?? "checked" },
  );
  return ok(upgradeResource(instance));
});
route("POST", "/instances/:name/upgrade/test", ({ params, body }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  const target = upgradeTarget(instance, body);
  const found = upgradeOf(instance.name);
  if (found.report?.target !== target)
    throw new Problem(409, `Run the pre-check for Odoo ${target} first, and read its report.`);
  if (found.state === "testing" || found.state === "promoting")
    throw new Problem(409, "A test or an upgrade of this instance is running already.");
  upgradeCode(instance, body);
  const method = upgradeMethod(instance);
  const staging = found.staging ? instances.get(found.staging) : undefined;
  if (staging && odooOf(staging).version === target) {
    if (staging.current_job) throw new Problem(409, `${staging.name} is busy; try again when its job has finished.`);
    rememberUpgrade(instance.name, "test started", `again on ${staging.name}`, { state: "testing" });
    addBackup(instance, "staging-copy", Date.now());
    return accepted(
      startJob({
        instance: staging.name,
        action: `Run the Odoo ${target} upgrade test again`,
        kind: "upgrade-test",
        steps: [
          `Backing up ${instance.name}`,
          `Downloading the latest code of ${target}`,
          "Stopping Odoo",
          `Loading the copy into database ${odooOf(staging).database}`,
          `Upgrading the copy to Odoo ${target} (${method === "enterprise" ? "Odoo's upgrade service" : "OpenUpgrade"})`,
          "Neutralising the copied data",
          "Setting the admin password",
          "Starting Odoo",
        ],
        seconds: [2, 2, 1.5, 3.5, 7, 2, 1.5, 2.5],
        onDone: () =>
          rememberUpgrade(instance.name, "tested", `again on ${staging.name}`, {
            state: "tested",
            tested_at: iso(Date.now()),
          }),
      }),
    );
  }
  const repo = instance.source === "repository";
  const answer = createInstance(
    {
      repo: repo ? instance.git.repository : "",
      branch: target,
      version: target,
      edition: odooOf(instance).edition,
      stage: "staging",
      name: `${instance.name.slice(0, 30)}-odoo${target.split(".")[0]}`,
      install_modules: false,
    },
    {
      project: instance.project?.id,
      upgradeOf: {
        source: instance,
        target,
        method,
        onDone: () =>
          rememberUpgrade(instance.name, "tested", `on ${stagingName}`, {
            state: "tested",
            staging: stagingName,
            tested_at: iso(Date.now()),
          }),
      },
    },
  );
  const stagingName = String((answer.headers?.["Content-Location"] ?? "").split("/").pop());
  rememberUpgrade(instance.name, "test started", `to Odoo ${target} on ${stagingName}`, {
    state: "testing",
    target,
    staging: stagingName,
  });
  return answer;
});
// upgrade rehearsals (upgrades/rehearsal.py): the demo runs the job on the instance itself and keeps the result
const demoRehearsals: UpgradeRehearsal[] = [];

route("GET", "/instances/:name/upgrade/rehearsals", ({ params }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  return ok(demoRehearsals.filter((r) => r.source === instance.name));
});

route("POST", "/instances/:name/upgrade/rehearsals", ({ params, body }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  const offered = upgradeResource(instance).targets;
  const target = typeof body.target === "string" && body.target ? body.target : offered[0];
  if (!target || !offered.includes(target))
    throw new Problem(400, `Choose a version ${instance.name} can be upgraded to: ${offered.join(", ") || "none"}.`);
  upgradeCode(instance, body);
  const method = upgradeMethod(instance);
  const rehearsal: UpgradeRehearsal = {
    id: hex(12),
    source: instance.name,
    target,
    method,
    instance: `${instance.name.slice(0, 14)}-rehearsal-${target.split(".")[0]}`,
    instance_exists: false,
    state: "running",
    by: ME,
    job: null,
    started_at: iso(Date.now()),
    finished_at: null,
    verdict: null,
    counts: null,
    keep_days: Number(setting("upgrade_rehearsal_keep_days") ?? 3),
  };
  demoRehearsals.unshift(rehearsal);
  demoRehearsals.splice(Number(setting("upgrade_rehearsals_kept") ?? 10));
  record(ME, "upgrade rehearsal started", { instance: instance.name, detail: `to Odoo ${target}` });
  const job = startJob({
    instance: instance.name,
    action: `Rehearse the Odoo ${target} upgrade`,
    kind: "upgrade-rehearsal",
    steps: [
      `Backing up ${instance.name}`,
      `Upgrading the copy to Odoo ${target} (${method === "enterprise" ? "Odoo's upgrade service" : "OpenUpgrade"})`,
      "Reading the rehearsal's results",
      "Testing the modules on the upgraded copy",
    ],
    seconds: [2, 6, 1.5, 3],
    onDone: () => {
      Object.assign(rehearsal, {
        state: "done",
        finished_at: iso(Date.now()),
        verdict: "problems",
        counts: { checked: 42, ok: 39, failed: 1, missing: 1, not_ported: 1 },
      });
    },
  });
  rehearsal.job = job.id;
  return accepted(job);
});

route("POST", "/instances/:name/upgrade/promote", ({ params, body }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  const found = upgradeOf(instance.name);
  if (!found.tested_at || !["tested", "promotion_failed", "rolled_back"].includes(found.state ?? ""))
    throw new Problem(409, "Test the upgrade first: production is upgraded only after a test that succeeded.");
  if (instance.stage === "production" && body.confirm_production !== true)
    throw new Problem(
      400,
      `${instance.name} is a production instance: confirm that you want to upgrade it to Odoo ${found.target} ("confirm_production": true).`,
    );
  upgradeCode(instance, body);
  if (instance.current_job) throw new Problem(409, `${instance.name} is busy; try again when its job has finished.`);
  const target = found.target!;
  const method = upgradeMethod(instance);
  const minutes = Number(setting("upgrade_rollback_minutes") ?? 60);
  rememberUpgrade(instance.name, "production upgrade started", `to Odoo ${target}`, {
    state: "promoting",
    previous: { version: odooOf(instance).version, branch: instance.git.branch },
  });
  addBackup(instance, "before-upgrade", Date.now());
  return accepted(
    startJob({
      instance: instance.name,
      action: `Upgrade to Odoo ${target}`,
      kind: "db-upgrade",
      status: "stopped",
      steps: [
        "Putting Odoo into maintenance",
        "Backing up the database and files",
        ...(method === "enterprise"
          ? [
              `Upgrading the database to Odoo ${target} with Odoo's upgrade service`,
              `Switching to Odoo ${target}${found.branch ? ` and branch ${found.branch}` : ""}`,
            ]
          : [
              `Switching to Odoo ${target}${found.branch ? ` and branch ${found.branch}` : ""}`,
              `Upgrading the database to Odoo ${target} with OpenUpgrade`,
            ]),
        "Starting Odoo",
        "Waiting for Odoo to be ready",
      ],
      seconds: [1.5, 3, 7, 3, 2, 2],
      notes: minutes
        ? [
            {
              text: `${instance.name} runs Odoo ${target}. For ${minutes} minutes you can cancel the upgrade (back to the backup taken before it; what was changed meanwhile is lost), and it is put back by itself if Odoo stops answering.`,
              level: "info",
            },
          ]
        : [],
      onDone: () => {
        odooOf(instance).version = target;
        if (found.branch) instance.git.branch = found.branch;
        instance.status = "online";
        rememberUpgrade(instance.name, "production upgraded", `to Odoo ${target}`, {
          state: "promoted",
          promotion: {
            at: iso(Date.now()),
            by: ME,
            target,
            backup: [`${instance.name}__before-upgrade.zip`],
            finished_at: iso(Date.now()),
            rollback_until: minutes ? iso(Date.now() + minutes * MINUTE) : null,
          },
        });
        announce(instance);
      },
    }),
  );
});
route("POST", "/instances/:name/upgrade/cancel", ({ params, body }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  const found = upgradeOf(instance.name);
  if (!upgradeResource(instance).rollback_open)
    throw new Problem(409, "There is no upgrade of this instance that can still be cancelled.");
  if (instance.stage === "production" && body.confirm_production !== true)
    throw new Problem(
      400,
      `${instance.name} is a production instance: confirm that you want to cancel its upgrade ("confirm_production": true).`,
    );
  addBackup(instance, "before-rollback", Date.now());
  return accepted(
    startJob({
      instance: instance.name,
      action: "Cancel the Odoo upgrade",
      kind: "db-upgrade",
      status: "stopped",
      steps: [
        "Saving the current state first",
        "Putting the instance back",
        "Starting Odoo",
        "Waiting for Odoo to be ready",
      ],
      seconds: [2.5, 4, 2, 2],
      onDone: () => {
        if (found.previous) {
          odooOf(instance).version = found.previous.version;
          instance.git.branch = found.previous.branch;
        }
        instance.status = "online";
        rememberUpgrade(instance.name, "production upgrade cancelled", "by hand", {
          state: "rolled_back",
          promotion: { ...found.promotion, rolled_back_at: iso(Date.now()), rolled_back_by: ME },
        });
        announce(instance);
      },
    }),
  );
});
route("POST", "/instances/:name/upgrade/keep", ({ params }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  const found = upgradeOf(instance.name);
  if (!upgradeResource(instance).rollback_open)
    throw new Problem(409, "There is no upgrade of this instance that can still be cancelled.");
  found.promotion = { ...found.promotion, rollback_until: iso(Date.now() - 1000) };
  rememberUpgrade(instance.name, "upgrade kept", "the rollback window was closed");
  return ok(upgradeResource(instance));
});
route("DELETE", "/instances/:name/upgrade", ({ params }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  upgrades.delete(instance.name);
  return none();
});

const OPTION_CHOICES: Partial<Record<keyof ProjectOptions, string[]>> = {
  staging_on_push: ["rebuild", "keep_data"],
  branch_deleted: ["keep", "archive", "delete"],
  branch_create_start_instance: ["true", "development_only", "false"],
};
/** build options of the project, checked as a branch's are (build_options.clean) */
const BUILD_OPTIONS = [
  "development_on_new_commit",
  "module_install",
  "modules",
  "test_suite",
  "test_tags",
  "submodule_modules",
  "submodule_paths",
  "update_mode",
  "upgrade_mode",
  "long_upgrade_action",
  "when_full",
  "staging_tests",
  "commit_statuses",
];

// each person's own star, and the tags administrators give (src/sudoo/projects/listing.py)
route("PUT", "/projects/:id/pin", ({ params }) => {
  const project = projectOf(params.id!);
  if (setting("project_pins") === false) throw new Problem(403, "Pinning projects is turned off on this panel.");
  const limit = Number(setting("project_pins_max") ?? 50);
  if (!pins.has(project.id) && pins.size >= limit)
    throw new Problem(409, `You can pin at most ${limit} projects. Unpin one first.`);
  pins.add(project.id);
  return ok({ pinned: [...pins] });
});

route("DELETE", "/projects/:id/pin", ({ params }) => {
  const project = projectOf(params.id!);
  if (setting("project_pins") === false) throw new Problem(403, "Pinning projects is turned off on this panel.");
  pins.delete(project.id);
  return none();
});

route("PUT", "/projects/:id/servers", ({ params, body }) => {
  const project = projectOf(params.id!);
  const known = ["main", "eu2", "dub1"];
  if (!Array.isArray(body.servers) || !body.servers.every((s: unknown) => typeof s === "string" && known.includes(s)))
    throw new Problem(400, "servers: a list of server ids of this panel; an empty list means any server.");
  project.pinned_servers = [...new Set(body.servers as string[])];
  publishProject(project);
  return ok(project);
});

// projects allowed as submodules (projects/submodule_projects.py): managing this project, and access to each one added
route("PUT", "/projects/:id/submodule-projects", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage", undefined, `/api/v1/projects/${project.id}/submodule-projects`);
  if (!Array.isArray(body.projects) || !body.projects.every((p: unknown) => typeof p === "string"))
    throw new Problem(400, 'Send the projects as a list of project ids: {"projects": ["car-rent"]}.');
  const wanted = [...new Set(body.projects as string[])];
  if (wanted.includes(project.id))
    throw new Problem(400, "A project's own repository is always allowed: it does not need to be listed.");
  const before = project.submodule_projects ?? [];
  for (const id of wanted.filter((i) => !before.includes(i))) {
    const other = projects.get(id);
    if (!other) throw new Problem(404, `There is no project '${id}' you have access to.`);
    needInProject(other, "instances.view", undefined, `/api/v1/projects/${project.id}/submodule-projects`);
  }
  const added = wanted.filter((i) => !before.includes(i));
  const removed = before.filter((i) => !wanted.includes(i));
  project.submodule_projects = wanted;
  if (added.length || removed.length)
    record(ME, "project submodule projects changed", {
      detail: `${project.id}: ${[...added.map((i) => `+${i}`), ...removed.map((i) => `-${i}`)].join(", ")}`,
    });
  publishProject(project);
  return ok(projectResource(project));
});

const TAG = /^[\p{L}\p{N}_][\p{L}\p{N}_ -]{0,23}$/u;
route("PUT", "/projects/:id/tags", ({ params, body }) => {
  const project = projectOf(params.id!);
  const max = Number(setting("project_tags_max") ?? 8);
  if (max <= 0) throw new Problem(403, "Project tags are turned off on this panel.");
  if (!["super_admin", "admin"].includes(session.role)) throw new Problem(403, "Only administrators tag projects.");
  if (!Array.isArray(body.tags) || !body.tags.every((t: unknown) => typeof t === "string"))
    throw new Problem(400, "Send the tags as a list of names.");
  const tags: string[] = [];
  for (const raw of body.tags as string[]) {
    const tag = raw.normalize("NFKC").split(/\s+/).filter(Boolean).join(" ");
    if (!tag) continue;
    if (!TAG.test(tag))
      throw new Problem(400, `A tag is 1 to 24 letters, digits, spaces, - or _; "${tag}" is not one.`);
    if (!tags.some((t) => t.toLocaleLowerCase() === tag.toLocaleLowerCase())) tags.push(tag);
  }
  if (tags.length > max) throw new Problem(400, `A project can have at most ${max} tags.`);
  project.tags = tags;
  publishProject(project);
  return ok(projectResource(project));
});

route("PATCH", "/projects/:id", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  if ("name" in body) {
    refuseHidden(body.name);
    const name = cleanName(String(body.name ?? "").slice(0, 60));
    if (!name) throw new Problem(400, "Give the project a name.");
    if (normalName(name) !== normalName(project.name) && nameOwner(name, project.id))
      throw new Problem(409, nameTaken(name));
    project.name = name;
    PROJECT_NAMES[project.id] = project.name;
    for (const instance of membersOf(project.id)) instance.project = projectReference(project.id);
  }
  if (body.code !== undefined) {
    if (!appBranches.isAppProject(project))
      throw new Problem(409, "This project has no version and apps of its own to choose.");
    const repo = appBranches.appRepository(project.repository);
    (project as DemoProject).code = appBranches.chosenCode(repo, body.code as Record<string, unknown>, project);
  }
  if (typeof body.odoo_version === "string") project.version = body.odoo_version;
  if (body.edition === "community" || body.edition === "enterprise") project.edition = body.edition;
  const changes = (body.options ?? {}) as Record<string, unknown>;
  for (const key of Object.keys(changes))
    if (BUILD_OPTIONS.includes(key)) changes[key] = cleanOption(key, changes[key]);
  if (Object.keys(changes).some((k) => BUILD_OPTIONS.includes(k))) {
    const merged = { ...projectResource(project).options } as Record<string, unknown>;
    for (const [key, value] of Object.entries(changes)) if (value !== null) merged[key] = value;
    const refused = optionsProblem({
      module_install: merged.module_install as "list",
      modules: String(merged.modules ?? ""),
      test_suite: merged.test_suite as "custom",
      test_tags: String(merged.test_tags ?? ""),
      submodule_modules: merged.submodule_modules as "chosen",
      submodule_paths: String(merged.submodule_paths ?? ""),
    });
    if (refused) throw new Problem(400, refused);
  }
  for (const [key, value] of Object.entries(changes)) {
    const option = key as keyof ProjectOptions;
    if (!(option in projectResource(project).options)) throw new Problem(400, `Unknown option ${key}.`);
    if (value === null) delete project.own[option];
    else {
      const choices = OPTION_CHOICES[option];
      if (choices && !choices.includes(String(value))) throw new Problem(400, `${key}: ${choices.join(" or ")}.`);
      if (typeof value === "number" && (!Number.isInteger(value) || value < 0))
        throw new Problem(400, `${key}: a whole number from 0.`);
      (project.own as Record<string, unknown>)[option] = value;
    }
  }
  record(ME, "project changed", { detail: project.id });
  publishProject(project);
  return ok(projectResource(project));
});

/** Deleting a project with its instances (PROJECT_DELETE_WITH_INSTANCES, src/sudoo/projects/deletion.py): who may,
 *  and the e-mailed code an account without a second factor types (any 6 digits once one was "sent"). */
const DELETE_ROLES: Record<string, string[]> = { admins: ["admin", "super_admin"], super_admins: ["super_admin"] };
const deletionCodeSent = new Set<string>();
function deletionRefusal(project: DemoProject): [number, string] | null {
  if (setting("project_delete_with_instances") !== true)
    return [
      409,
      `${project.name} still has instances, and deleting a project together with its instances is switched off on this panel (PROJECT_DELETE_WITH_INSTANCES). Delete the instances first.`,
    ];
  const role = String(setting("project_delete_with_instances_role") ?? "admins");
  if (!(DELETE_ROLES[role] ?? DELETE_ROLES.super_admins!).includes(session.role))
    return [
      403,
      `Only ${role === "super_admins" ? "super admins" : "administrators"} can delete a project together with its instances.`,
    ];
  return null;
}
const hasSecondFactor = () =>
  passkeyCount() > 0 || users.find((u) => u.name === ME)!.second_factors.some((f) => f === "totp" || f === "email");
const productionTyped = () =>
  setting("confirm_by_typing") !== false &&
  String(setting("confirm_by_typing_actions") ?? "delete")
    .split(",")
    .includes("delete");
const deletionRows = (project: DemoProject) =>
  membersOf(project.id).map((i) => ({
    name: i.name,
    stage: i.stage,
    branch: i.git?.branch ?? "",
    production: i.stage === "production",
    blocked: i.current_job ? ("busy" as const) : null,
  }));

route("GET", "/projects/:id/deletion", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  const rows = deletionRows(project);
  const refusal = deletionRefusal(project);
  return ok({
    instances: rows,
    with_instances: {
      enabled: setting("project_delete_with_instances") === true,
      allowed: refusal === null,
      role: String(setting("project_delete_with_instances_role") ?? "admins"),
      refusal: refusal?.[1] ?? null,
    },
    blockers: rows.filter((r) => r.blocked).map((r) => `${r.name} is busy with another job`),
    backups: "deletion",
    production_typed: productionTyped(),
    email_code: !hasSecondFactor(),
  });
});

route("POST", "/projects/:id/deletion/code", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  const refusal = deletionRefusal(project);
  if (refusal) throw new Problem(...refusal);
  if (hasSecondFactor())
    throw new Problem(400, "Your account has a second factor: confirm it's you with it, no e-mailed code is needed.");
  deletionCodeSent.add(project.id);
  record(ME, "project deletion code sent", { detail: project.id });
  return ok({ sent_to: "s***@example.com" });
});

function deleteWithInstances(project: DemoProject, body: Record<string, unknown>): Answer {
  const refusal = deletionRefusal(project);
  if (refusal) {
    record(ME, `refused: delete project ${project.id} with its instances`, { ok: false });
    throw new Problem(...refusal);
  }
  const rows = deletionRows(project);
  for (const row of rows) needOn(row.name, "instances.delete", `/api/v1/projects/${project.id}`);
  if (body.confirm !== project.name) throw new Problem(400, "Type the project's name exactly to confirm.");
  const production = rows.filter((r) => r.production).map((r) => r.name);
  if (production.length) {
    const typed = body.confirm_stage === "production";
    if (productionTyped() && !typed)
      throw new Problem(
        400,
        `The project has production instances (${production.join(", ")}): type "production" as well.`,
      );
    if (!typed && body.confirm_production !== true)
      throw new Problem(
        400,
        `The project has production instances (${production.join(", ")}): confirm that they are deleted ("confirm_production": true).`,
      );
  }
  confirmed();
  if (!hasSecondFactor()) {
    const code = String(body.email_code ?? "").replace(/\s/g, "");
    if (!code) throw new ConfirmRequired({ code: "email_code_required", sent_to: "s***@example.com" });
    if (!deletionCodeSent.has(project.id) || !/^\d{6}$/.test(code))
      throw new Problem(400, "The code is not correct, or it has expired.");
    deletionCodeSent.delete(project.id);
  }
  const blocked = rows.filter((r) => r.blocked).map((r) => `${r.name} is busy with another job`);
  if (blocked.length) throw new Problem(409, `${project.name} cannot be deleted now: ${blocked.join("; ")}.`);
  const names = rows.map((r) => r.name);
  record(ME, "project deletion with its instances requested", {
    detail: `${project.name}: ${names.join(", ") || "no instances"}`,
  });
  const job = startJob({
    instance: `project:${project.id}`,
    action: "Delete project with its instances",
    kind: "project-delete",
    panel: true,
    steps: [...names.map((name) => `Deleting ${name}`), "Deleting the project"],
    seconds: [...names.map(() => 2), 1],
    onDone: () => {
      for (const name of names) {
        const instance = instances.get(name);
        if (!instance) continue;
        addBackup(instance, "deletion", Date.now());
        noteDeleted(instance);
        instances.delete(name);
        fleet.forget(name);
        profiles.delete(name);
        record(ME, "instance deleted with its project", { instance: name, detail: project.id });
        publish("instance.deleted", name, { name });
      }
      projects.delete(project.id);
      record(ME, "project deleted", { detail: `${project.name}, with ${names.length} instances` });
      publish("project", project.id, { id: project.id, deleted: true });
    },
  });
  return accepted(job);
}

route("DELETE", "/projects/:id", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  if (body.with_instances === true) return deleteWithInstances(project, body);
  if (body.confirm !== project.id) throw new Problem(400, "Type the project's id exactly to confirm.");
  const members = membersOf(project.id);
  if (members.length)
    throw new Problem(
      409,
      `${project.name} still has ${members.length} instances. Delete them first; the repository on GitHub is never touched.`,
    );
  projects.delete(project.id);
  record(ME, "project deleted", { detail: project.id });
  publish("project", project.id, { id: project.id, deleted: true });
  return none();
});

/** What the demo's GitHub App may do on each sample repository (the real panel reads it from GitHub): write on most,
 *  read-only on one, and one repository outside the installation. A project with no repository of its own: unknown. */
const DEMO_APP_ACCESS: Record<string, BranchCreateAccess["state"]> = {
  "nile-logistics": "read_only",
  "zahra-clinic": "repo_not_in_installation",
};
const demoAccess = (project: DemoProject): BranchCreateAccess["state"] =>
  project.repo ? (DEMO_APP_ACCESS[project.id] ?? "write") : "unknown";

route("GET", "/projects/:id/branches/create-access", ({ params }) => {
  const project = projectOf(params.id!);
  need("instances.view");
  const may = permissionsIn(project.access).includes("branches.create");
  const state = !setting("branch_create_from_panel") ? "off" : !may ? "no_right" : demoAccess(project);
  return ok({ available: state === "write", state, stages: ["staging", "development"] });
});

/** The instance of a branch of an app project (web/v1/project_apps.py create_instance): in staging a safe copy. */
function createOnBranch(project: AppProject, branch: string, stage: Stage, body: Record<string, unknown>): Answer {
  const given = Object.keys(body).filter((key) => body[key] && !["name", "another"].includes(key));
  if (given.length) throw new Problem(400, `Instances of this project cannot be given: ${given.join(", ")}.`);
  const source = stage === "staging" ? productionInstance(project) : null;
  const options = projectResource(project).options;
  const days = stage === "staging" ? options.staging_lifetime_days : options.development_lifetime_days;
  return createWithApps(
    {
      framework: project.framework,
      stage,
      name: body.name,
      delete_after_days: days,
      ...(source ? { copy_of: source.name } : { version: project.code.version }),
    },
    { project, branch },
  );
}

route("POST", "/projects/:id/branches", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "branches.create");
  const stage = body.stage as Stage;
  if (stage !== "staging" && stage !== "development")
    throw new Problem(400, "Branches are created for staging or development only, never for production.");
  if (!setting("branch_create_from_panel"))
    throw new Problem(409, "Creating branches from the panel is switched off (BRANCH_CREATE_FROM_PANEL).");
  if (demoAccess(project) !== "write")
    throw new Problem(
      409,
      "The panel's app no longer has write access to this repository, so the panel cannot create the branch. Use the commands shown, or give the app Contents: write on the Code access page.",
    );
  const name = String(body.name ?? "").trim();
  if (!/^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$/.test(name) || name.endsWith("/") || name.endsWith(".lock"))
    throw new Problem(400, "That is not a branch name git accepts.");
  const base = String(body.base ?? "");
  const repo = project.repo!;
  if (repo.branches.includes(name))
    throw new Problem(409, "A branch with that name exists already. Choose another name.");
  if (!repo.branches.includes(base))
    throw new Problem(
      400,
      "Choose a branch of the project, or a full commit hash, as the base. A tag or another name is not accepted.",
    );
  repo.branches.push(name);
  project.stages[name] = stage;
  record(ME, "branch created from the panel", { detail: `${project.id} ${name} from ${base}; ${stage}` });
  publishProject(project);
  const commit = hash(`${repo.name}${name}`).toString(16).padStart(8, "0").repeat(5).slice(0, 40);
  const mode = String(projectResource(project).options.branch_create_start_instance);
  if (mode === "false" || (mode === "development_only" && stage !== "development"))
    return created({
      branch: name,
      stage,
      base,
      sha: commit,
      instance: null,
      instance_note: "The project does not start an instance for branches created from the panel.",
      instance_retry: false,
    });
  const production = stage === "staging" ? productionInstance(project) : null;
  if (appBranches.isAppProject(project)) {
    const found = stage === "staging" && !production ? null : createOnBranch(project, name, stage, {});
    return created({
      branch: name,
      stage,
      base,
      sha: commit,
      instance: found ? (membersOf(project.id).find((i) => i.git.branch === name)?.name ?? null) : null,
      instance_note: !found
        ? "No instance was started: this project has no production instance to copy."
        : stage === "staging"
          ? "Started with a safe copy of production's data."
          : "",
      instance_retry: !found,
    });
  }
  const options = projectResource(project).options;
  const made = (
    createInstance(
      {
        repo: `https://github.com/${project.repository}`,
        branch: name,
        version: project.version,
        edition: project.edition,
        stage,
        demo: stage === "development" ? options.development_demo_data : !production,
        install_modules: true,
        delete_after_days: Number(
          stage === "staging" ? options.staging_lifetime_days : options.development_lifetime_days,
        ),
      },
      { project: project.id, fromProduction: production },
    ).body as { data?: { instance?: string } }
  ).data;
  const instance = made?.instance ?? membersOf(project.id).find((i) => i.git.branch === name)?.name ?? null;
  return created({
    branch: name,
    stage,
    base,
    sha: commit,
    instance,
    instance_note:
      stage === "staging"
        ? production
          ? `Started with a neutralised copy of production's data (${production.name}).`
          : "Started with an empty database like a development instance (the project has no production instance to copy)."
        : "",
    instance_retry: false,
  });
});

route("PUT", "/projects/:id/branches/:*branch/stage", ({ params, body }) => {
  const project = projectOf(params.id!);
  const branch = params.branch!.replace(/\/stage$/, "");
  needInProject(project, "projects.manage", branch);
  const stage = body.stage as Stage;
  if (!["production", "staging", "development"].includes(stage))
    throw new Problem(400, "Choose a stage: production, staging or development.");
  const before = stageOf(project, branch);
  if (before !== stage) {
    if ((stage === "production" || before === "production") && body.confirm_production !== true)
      throw new Problem(
        400,
        stage === "production"
          ? `Making ${branch} production changes how its instances run. Confirm ("confirm_production": true).`
          : `${branch} is a production branch. Confirm that it leaves production ("confirm_production": true).`,
      );
    if (stage === "production") {
      const limit = Number(setting("project_production_branches") ?? 1);
      const others = branchList(project).filter((b) => b.stage === "production" && b.name !== branch);
      if (limit && others.length >= limit)
        throw new Problem(
          409,
          `${project.name} may have ${limit} production ${limit === 1 ? "branch" : "branches"}, and ${others.map((b) => b.name).join(", ")} ${others.length === 1 ? "is" : "are"} in production already. Move it to staging or development first, or raise Production branches per project (Settings, Projects).`,
        );
    }
  }
  for (const instance of membersOf(project.id).filter((i) => i.git.branch === branch)) {
    if (instance.status === "creating")
      throw new Problem(409, `${instance.name} is still being created. Try again when its creation has finished.`);
    if (instance.stage !== stage) {
      instance.stage = stage;
      if (stage === "production") {
        instance.settings.delete_after_days = 0;
        instance.settings.auto_pause = false;
        instance.expires_at = null;
        instance.pauses_at = null;
      }
      announce(instance);
    }
  }
  project.stages[branch] = stage;
  if (before !== stage) recordStageChange(project.id, branch, before, stage, ME);
  record(ME, "branch stage changed", { detail: `${project.id} ${branch}: ${before} -> ${stage}` });
  publishProject(project);
  return ok(branchList(project).find((b) => b.name === branch));
});

route("POST", "/projects/:id/branches/:*branch/instances", ({ params, body }) => {
  const project = projectOf(params.id!);
  const branch = params.branch!.replace(/\/instances$/, "");
  needInProject(project, "instances.create", branch);
  if (!branchList(project).some((b) => b.name === branch && b.on_github !== false))
    throw new Problem(404, `${project.repository} has no branch ${branch}.`);
  const stage = stageOf(project, branch);
  const members = membersOf(project.id).filter((i) => i.git.branch === branch);
  if (members.length && body.another !== true)
    throw new Problem(
      409,
      `${branch} has an instance already (${members[0]!.name}). Open it, or send "another": true to create one more.`,
    );
  if (appBranches.isAppProject(project)) {
    if (stage === "staging") {
      need("instances.restore");
      if (!productionInstance(project))
        throw new Problem(
          409,
          "This project has no production instance to copy. Create the one of its production branch first.",
        );
    }
    return createOnBranch(project, branch, stage, body);
  }
  const chosen = typeof body.odoo_version === "string" ? body.odoo_version : "";
  if (chosen && !DEMO_VERSIONS.includes(chosen)) throw new Problem(400, "Choose an Odoo version from the list.");
  const version = chosen || project.versions?.[branch] || project.version;
  let fromProduction: Instance | null = null;
  if (stage === "staging") {
    const production = productionInstance(project);
    // a branch's own version of another series than production's: the staging instance starts empty
    const ownVersion = Boolean(chosen || project.versions?.[branch]);
    if (!(ownVersion && production && odooOf(production).version !== version)) {
      need("instances.restore");
      fromProduction = production;
      if (!fromProduction)
        throw new Problem(
          409,
          "This project has no production instance to copy. Create the instance of its production branch first (or give a branch the production stage), or make this branch a development branch.",
        );
    }
  }
  const lifetime =
    stage === "production"
      ? 0
      : stage === "staging"
        ? Number(projectResource(project).options.staging_lifetime_days)
        : Number(projectResource(project).options.development_lifetime_days);
  const created = createInstance(
    {
      repo: `https://github.com/${project.repository}`,
      branch,
      version,
      edition: project.edition,
      stage,
      name: body.name,
      demo: stage === "development" ? (body.demo ?? projectResource(project).options.development_demo_data) : false,
      install_modules: body.install_modules,
      modules: body.modules,
      delete_after_days: lifetime,
    },
    { project: project.id, fromProduction },
  );
  if (chosen) {
    const versions = { ...project.versions };
    if (chosen === project.version) delete versions[branch];
    else versions[branch] = chosen;
    project.versions = versions;
  }
  return created;
});

route("POST", "/projects/:id/branches/:*branch/rebuild", ({ params, body }) => {
  const project = projectOf(params.id!);
  const branch = params.branch!.replace(/\/rebuild$/, "");
  needInProject(project, "instances.restore", branch);
  const members = membersOf(project.id).filter((i) => i.git.branch === branch);
  const instance = members.find((i) => i.name === body.instance) ?? members[0];
  if (!instance) throw new Problem(404, `${branch} has no instance to rebuild.`);
  if (instance.stage !== "staging")
    throw new Problem(409, `${instance.name} is not a staging instance: only staging is rebuilt from production.`);
  const production = productionInstance(project);
  if (!production) throw new Problem(409, "This project has no production instance to copy.");
  if (instance.current_job)
    throw new Problem(409, `${instance.name} is busy with another job. Try again when it has finished.`);
  if (appBranches.isAppProject(project)) {
    if (!instance.safe_copy)
      throw new Problem(409, `${instance.name} is not a safe copy of a production instance. Create a new one instead.`);
    record(ME, "Rebuild from production", { instance: instance.name, detail: `${project.id} ${branch}` });
    const base = { instance: instance.name, action: "Rebuild from production", kind: "restore" };
    const was = ASLEEP.includes(instance.status) ? instance.status : "online";
    return accepted(runForApps(instance, "refresh-copy", {}, base, was));
  }
  addBackup(production, "staging-copy", Date.now());
  const job = startJob({
    instance: instance.name,
    action: "Rebuild from production",
    kind: "restore",
    steps: [
      `Copying the data of ${production.name} (production)`,
      `Downloading the latest code of ${branch}`,
      "Stopping Odoo",
      `Loading the copy into database ${odooOf(instance).database}`,
      "Neutralising the copied data",
      "Setting the admin password",
      "Upgrading the repository's modules (2)",
      "Starting Odoo",
      "Waiting for Odoo to be ready",
    ],
    seconds: [3, 1.5, 1, 3.5, 2, 1, 3, 2, 1.5],
    status: "busy",
    notes: [
      {
        text: `Rebuilt from a new copy of ${production.name}: neutralised (no e-mail goes out, scheduled actions and payment providers off).`,
        level: "info",
      },
    ],
    onDone: () => {
      newCommit(instance);
      wake(instance);
    },
  });
  record(ME, "Rebuild from production", { instance: instance.name, detail: `${project.id} ${branch}` });
  return accepted(job);
});

// ---------------------------------------------------------------- build history (projects/builds.py)

route("GET", "/projects/:id/builds", ({ params, query }) => {
  need("instances.view");
  const project = projectOf(params.id!);
  const perBranch = Math.min(200, Math.max(1, Number(query.get("per_branch") ?? 10) || 10));
  const listed = branchList(project).map((b) => ({
    branch: b.name,
    stage: b.stage,
    builds: branchBuilds(project.id, b.name, b.instances).slice(0, perBranch),
  }));
  return ok(listed, { per_branch: perBranch, kept_per_branch: Number(setting("project_builds_kept") ?? 200) });
});

route("GET", "/projects/:id/builds/:build", ({ params }) => {
  need("instances.view");
  const project = projectOf(params.id!);
  const found = findEntry(
    project.id,
    params.build!,
    branchList(project).map((b) => ({ name: b.name, instances: b.instances })),
  );
  if (!found) throw new Problem(404, "This build does not exist.");
  return ok(found);
});

// the fix a failed build offers (projects/build_fixes.py): the demo's one failed build lacks a dependency
const demoFixPulls = new Map<string, { number: number; url: string; branch: string }>();
const DEMO_MANIFEST = `{\n    'name': 'Nile WMS',\n    'version': '18.0.1.2.0',\n    'depends': ['stock'],\n}\n`;

function buildFixOffer(project: DemoProject, buildId: string, entry: HistoryEntry): BuildFixOffer {
  const enabled = setting("build_fix_pull_requests") === true;
  const offer: BuildFixOffer = {
    fix: null,
    reason: null,
    pull_requests: { enabled, allowed: enabled, missing: [] },
    pull: demoFixPulls.get(`${project.id}:${buildId}`) ?? null,
  };
  if (setting("build_fix_suggestions") === false) return { ...offer, reason: "off" };
  if (entry.type !== "build" || entry.status !== "failed") return { ...offer, reason: "not_failed" };
  if (entry.failure?.rule?.id !== "odoo_xml_parse_error") return { ...offer, reason: "none" };
  const after = DEMO_MANIFEST.replace("['stock']", "['stock', 'stock_picking_batch']");
  const diff =
    "--- a/nile_wms/__manifest__.py\n+++ b/nile_wms/__manifest__.py\n@@ -1,5 +1,5 @@\n {\n" +
    "     'name': 'Nile WMS',\n     'version': '18.0.1.2.0',\n-    'depends': ['stock'],\n" +
    "+    'depends': ['stock', 'stock_picking_batch'],\n }\n";
  return {
    ...offer,
    fix: {
      id: "missing_dependency",
      title: "Add the missing module to the manifest's dependencies",
      explanation: "The module uses a record of another module that it does not depend on, so Odoo may load it first.",
      captured: { module: "nile_wms", dependency: "stock_picking_batch" },
      files: [{ path: "nile_wms/__manifest__.py", before: DEMO_MANIFEST, after, diff }],
      patch: diff,
    },
  };
}

function failedEntry(params: Record<string, string | undefined>) {
  const project = projectOf(params.id!);
  const entry = findEntry(
    project.id,
    params.build!,
    branchList(project).map((b) => ({ name: b.name, instances: b.instances })),
  );
  if (!entry) throw new Problem(404, "There is no such build in this project.");
  needInProject(project, "instances.logs", entry.branch);
  return { project, entry };
}

route("GET", "/projects/:id/builds/:build/fix", ({ params }) => {
  const { project, entry } = failedEntry(params);
  return ok(buildFixOffer(project, params.build!, entry));
});

route("POST", "/projects/:id/builds/:build/fix/pull-request", ({ params }) => {
  const { project, entry } = failedEntry(params);
  needInProject(project, "instances.update", entry.branch);
  const offer = buildFixOffer(project, params.build!, entry);
  if (!offer.fix || !offer.pull_requests.enabled || !offer.pull_requests.allowed)
    throw new Problem(409, "Opening fixes as pull requests is off on this panel (Settings, Projects): copy the patch.");
  const pull = offer.pull ?? {
    number: 40 + demoFixPulls.size,
    url: `https://github.com/${project.repository}/pull/${40 + demoFixPulls.size}`,
    branch: `sudoo/fix-${params.build}`,
  };
  demoFixPulls.set(`${project.id}:${params.build}`, pull);
  record(ME, "build fix pull request opened", { detail: `${project.id} ${entry.branch} ${params.build}: ${pull.url}` });
  return created({ pull });
});

route("GET", "/projects/:id/builds/:build/checks", ({ params }) => {
  need("instances.view");
  const project = projectOf(params.id!);
  const branches = branchList(project);
  const found = findEntry(
    project.id,
    params.build!,
    branches.map((b) => ({ name: b.name, instances: b.instances })),
  );
  if (!found || found.type !== "build") throw new Problem(404, "There is no such build in this project.");
  let logs: boolean;
  try {
    needIn(project.access, "instances.logs", project.name, found.branch);
    logs = can("instances.logs");
  } catch {
    logs = false;
  }
  const stage = branches.find((b) => b.name === found.branch)?.stage ?? "development";
  return ok(checks.buildChecks(found.id, found.checks != null, stage, logs));
});

// ---------------------------------------------------------------- code checks of a project (web/v1/checks.py)

function checksCan(project: DemoProject) {
  const has = (permission: Permission) => {
    try {
      needIn(project.access, permission, project.name);
      return can(permission);
    } catch {
      return false;
    }
  };
  return has("projects.access") || (setting("checks_for_maintainers") === true && has("projects.manage"));
}
route("GET", "/projects/:id/checks", ({ params }) => {
  need("instances.view");
  const project = projectOf(params.id!);
  return ok(checks.view(project.id, checksCan(project)));
});
route("PUT", "/projects/:id/checks", ({ params, body }) => {
  const project = projectOf(params.id!);
  if (!checksCan(project)) throw new Problem(403, "Only the project's admins may change its code checks.");
  checks.change(project.id, body as Parameters<typeof checks.change>[1], ME);
  record(ME, "code checks changed", { detail: project.id });
  publishProject(project);
  return ok(checks.view(project.id, true));
});

route("GET", "/projects/:id/branches/:*branch/history", ({ params, query }) => {
  const project = projectOf(params.id!);
  const name = params.branch!.replace(/\/history$/, "");
  needInProject(project, "instances.view", name);
  const branch = branchList(project).find((b) => b.name === name);
  if (!branch) throw new Problem(404, `${project.repository} has no branch ${name}.`);
  const limit = Math.min(200, Math.max(1, Number(query.get("limit") ?? 50) || 50));
  const offset = Math.max(0, Number(query.get("offset") ?? 0) || 0);
  const commits = ["1", "true"].includes(query.get("commits") ?? "");
  const entries = branchHistory(project.id, branch.name, branch.instances).filter(
    (e) => commits || e.type !== "commit",
  );
  return ok(entries.slice(offset, offset + limit), { total: entries.length, limit, offset });
});

// ---------------------------------------------------------------- build options of a branch (projects/build_options.py)

route("GET", "/projects/:id/branches/:*branch/options", ({ params }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "instances.view", name);
  if (!branchList(project).some((b) => b.name === name))
    throw new Problem(404, `${project.repository} has no branch ${name}.`);
  return ok(branchOptions(project, name));
});

route("PUT", "/projects/:id/branches/:*branch/options", ({ params, body }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "projects.manage", name);
  if (!branchList(project).some((b) => b.name === name))
    throw new Problem(404, `${project.repository} has no branch ${name}.`);
  const answer = changeBranchOptions(project, name, body, ME);
  record(ME, "branch build options changed", { detail: `${project.id} ${name}` });
  publishProject(project);
  return ok(answer);
});

// ---------------------------------------------------------------- Open Odoo settings (web/v1/open_odoo.py)

function openOdooCan(project: DemoProject, branch?: string) {
  const has = (permission: Permission) => {
    try {
      needIn(project.access, permission, project.name, branch);
      return can(permission);
    } catch {
      return false;
    }
  };
  const production = has("instances.credentials");
  const change = has("projects.manage") && (!branch || stageOf(project, branch) !== "production" || production);
  return { change, production };
}
function openOdooBranch(project: DemoProject, name: string) {
  if (!branchList(project).some((b) => b.name === name))
    throw new Problem(404, `${project.repository} has no branch ${name}.`);
}
route("GET", "/projects/:id/open-odoo", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(openOdoo.view(project.id, undefined, undefined, openOdooCan(project)));
});
route("PUT", "/projects/:id/open-odoo", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  if ("production_confirmation" in body || "production_confirmation_locked" in body)
    needInProject(project, "instances.credentials", undefined, "change the production Open Odoo settings");
  const changed = openOdoo.change(project.id, undefined, body, ME);
  record(ME, "open odoo settings changed", { detail: `${project.id}: ${changed}` });
  publishProject(project);
  return ok(openOdoo.view(project.id, undefined, undefined, openOdooCan(project)));
});
route("GET", "/projects/:id/branches/:*branch/open-odoo", ({ params }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "instances.view", name);
  openOdooBranch(project, name);
  return ok(openOdoo.view(project.id, name, stageOf(project, name), openOdooCan(project, name)));
});
route("PUT", "/projects/:id/branches/:*branch/open-odoo", ({ params, body }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "projects.manage", name);
  openOdooBranch(project, name);
  if ("production_confirmation" in body || stageOf(project, name) === "production")
    needInProject(project, "instances.credentials", name, "change the production Open Odoo settings");
  const changed = openOdoo.change(project.id, name, body, ME);
  record(ME, "open odoo settings changed", { detail: `${project.id} ${name}: ${changed}` });
  publishProject(project);
  return ok(openOdoo.view(project.id, name, stageOf(project, name), openOdooCan(project, name)));
});

// ---------------------------------------------------------------- deploy windows (web/v1/deploy_windows.py)

function deployHas(project: DemoProject, permission: Permission, branch?: string) {
  try {
    needIn(project.access, permission, project.name, branch);
    return can(permission);
  } catch {
    return false;
  }
}
function deployBranch(project: DemoProject, name: string) {
  const found = branchList(project).find((b) => b.name === name);
  if (!found) throw new Problem(404, `${project.repository} has no branch ${name}.`);
  return found;
}
function deployBranchView(project: DemoProject, name: string) {
  const branch = deployBranch(project, name);
  const stage = stageOf(project, name);
  const found = deploy.resolve(project.id, stage, name);
  const level = deploy.ownOf(project.id, undefined, name);
  return {
    project: project.id,
    branch: name,
    stage,
    ...deploy.describe(found.policy),
    policy: found.policy,
    source: found.source,
    locked_by: found.locked_by,
    ignored: found.ignored,
    waiting: deploy.waitingOf(branch.instances),
    own: { policy: level.policy },
    bound: deploy.bound(project.id, "branch", stage),
    instances: branch.instances,
    log: deploy.logOf(project.id, name),
    requires_reason: setting("deploy_force_requires_reason") !== false,
    can_change: deployHas(project, "projects.manage", name),
    can_apply: deployHas(project, "instances.update", name),
    can_force: deployHas(project, "deploys.force", name),
    changed_by: level.changed_by ?? null,
    changed_at: iso(level.changed_at ?? null),
    links: { self: `/api/v1/projects/${project.id}/branches/${name}/deploy-windows` },
  };
}
function deployProjectView(project: DemoProject) {
  const level = deploy.ownOf(project.id);
  const found = deploy.resolve(project.id);
  return {
    project: project.id,
    own: { policy: level.policy, locked: Boolean(level.locked) },
    ...deploy.describe(found.policy),
    applies: found.policy,
    source: found.source,
    stages: Object.fromEntries(
      deploy.STAGES.map((stage) => {
        const mine = deploy.ownOf(project.id, stage);
        const resolved = deploy.resolve(project.id, stage);
        return [
          stage,
          {
            policy: mine.policy,
            locked: Boolean(mine.locked),
            ...deploy.describe(resolved.policy),
            applies: resolved.policy,
            source: resolved.source,
            bound: deploy.bound(project.id, "stage"),
          },
        ];
      }),
    ),
    waiting: deploy.waitingIn(project.id),
    log: deploy.logOf(project.id),
    server: {
      enabled: deploy.enabled(),
      timezone: String(setting("deploy_window_timezone") || setting("timezone") || "UTC"),
      requires_reason: setting("deploy_force_requires_reason") !== false,
    },
    can_change: deployHas(project, "projects.manage"),
    changed_by: level.changed_by ?? null,
    changed_at: iso(level.changed_at ?? null),
    links: { self: `/api/v1/projects/${project.id}/deploy-windows` },
  };
}
const deployReason = (body: Record<string, unknown>, required: boolean) => {
  const reason = typeof body.reason === "string" ? body.reason.trim() : "";
  if (required && !reason && setting("deploy_force_requires_reason") !== false)
    throw new Problem(400, "reason: say why it cannot wait for the deploy window.");
  return reason;
};
function deployForce(project: DemoProject, name: string, what: string) {
  needInProject(project, "deploys.force", name, what);
  if (stageOf(project, name) === "production") confirmed();
}
route("GET", "/projects/:id/deploy-windows", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(deployProjectView(project));
});
route("PUT", "/projects/:id/deploy-windows", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  const stage = body.stage as Stage | undefined;
  if (stage && deploy.bound(project.id, "stage"))
    throw new Problem(
      400,
      "The deploy windows here are locked by the project: change them there, or unlock them first.",
    );
  deploy.change(project.id, body, ME, stage);
  record(ME, "deploy windows changed", { detail: `${project.id}${stage ? ` ${stage}` : ""}` });
  publishProject(project);
  return ok(deployProjectView(project));
});
route("GET", "/projects/:id/branches/:*branch/deploy-windows", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view", params.branch!);
  return ok(deployBranchView(project, params.branch!));
});
route("PUT", "/projects/:id/branches/:*branch/deploy-windows", ({ params, body }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "projects.manage", name);
  deployBranch(project, name);
  if (deploy.bound(project.id, "branch", stageOf(project, name)))
    throw new Problem(400, "The deploy windows here are locked above: change them there, or unlock them first.");
  deploy.change(project.id, { policy: body.policy }, ME, undefined, name);
  record(ME, "deploy windows changed", { detail: `${project.id} ${name}` });
  publishProject(project);
  return ok(deployBranchView(project, name));
});
route("POST", "/projects/:id/branches/:*branch/deploy-windows/apply", ({ params, body }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "instances.update", name);
  const branch = deployBranch(project, name);
  const instance = branch.instances[0];
  if (!instance) throw new Problem(409, `${name} has no instance to update.`);
  const forced = !deploy.describe(deploy.resolve(project.id, stageOf(project, name), name).policy).open;
  const reason = deployReason(body, forced);
  if (forced) deployForce(project, name, "apply the update now");
  const job = runAction(instanceOf(instance), "update", { confirm_production: true });
  deploy.applied(project.id, name, instance, forced ? "forced" : "now", ME, reason, job.id);
  record(ME, forced ? "update forced outside the deploy window" : "update applied now", { instance, detail: reason });
  return accepted(job);
});
route("POST", "/projects/:id/branches/:*branch/deploy-windows/schedule", ({ params, body }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "instances.update", name);
  const branch = deployBranch(project, name);
  if (!branch.instances.length) throw new Problem(409, `${name} has no instance to update.`);
  const at = typeof body.at === "string" ? Date.parse(body.at) : NaN;
  if (!Number.isFinite(at) || at <= Date.now()) throw new Problem(400, "at: a time in the future.");
  const reason = typeof body.reason === "string" ? body.reason.trim() : "";
  deploy.schedule(project.id, name, branch.instances, iso(at)!, ME, reason, false);
  record(ME, "update scheduled", { detail: `${project.id} ${name} ${iso(at)}` });
  return ok(deployBranchView(project, name));
});
route("DELETE", "/projects/:id/branches/:*branch/deploy-windows/schedule", ({ params }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "instances.update", name);
  deploy.cancel(deployBranch(project, name).instances);
  record(ME, "scheduled update cancelled", { detail: `${project.id} ${name}` });
  return ok(deployBranchView(project, name));
});

// ---------------------------------------------------------------- backup schedule (web/v1/backup_schedule.py)

function scheduleCan(project: DemoProject, branch?: string) {
  try {
    needIn(project.access, "projects.manage", project.name, branch);
    return can("projects.manage");
  } catch {
    return false;
  }
}
route("GET", "/projects/:id/backup-schedule", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(backupSchedule.view(project.id, undefined, undefined, scheduleCan(project)));
});
route("PUT", "/projects/:id/backup-schedule", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  const changed = backupSchedule.change(project.id, undefined, undefined, body, ME);
  record(ME, "backup schedule changed", { detail: `${project.id}: ${changed}` });
  publishProject(project);
  return ok(backupSchedule.view(project.id, undefined, undefined, scheduleCan(project)));
});
route("GET", "/projects/:id/branches/:*branch/backup-schedule", ({ params }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "instances.view", name);
  openOdooBranch(project, name);
  return ok(backupSchedule.view(project.id, name, stageOf(project, name), scheduleCan(project, name)));
});
route("PUT", "/projects/:id/branches/:*branch/backup-schedule", ({ params, body }) => {
  const project = projectOf(params.id!);
  const name = params.branch!;
  needInProject(project, "projects.manage", name);
  openOdooBranch(project, name);
  const changed = backupSchedule.change(project.id, name, stageOf(project, name), body, ME);
  record(ME, "backup schedule changed", { detail: `${project.id} ${name}: ${changed}` });
  publishProject(project);
  return ok(backupSchedule.view(project.id, name, stageOf(project, name), scheduleCan(project, name)));
});

// ---------------------------------------------------------------- resources of projects and branches (web/v1/project_resources.py)

sizing.knowProjects(() => [...projects.values()]);
function applySizing(project: DemoProject, body: Record<string, unknown>, branch?: string) {
  const found = sizing.change(project, body, branch);
  if (found.preview) return ok(found.data);
  const jobs = found.changed.map((instance) =>
    startJob({
      instance: instance.name,
      action: "Apply resources",
      kind: "restart",
      steps: [
        ...(instance.stage === "production" ? ["Backing up the database and files before the change"] : []),
        "Applying the new resources",
        "Waiting for Odoo to be ready",
      ],
      status: ASLEEP.includes(instance.status) ? undefined : "starting",
      onStart: instance.stage === "production" ? () => addBackup(instance, "before-update", Date.now()) : undefined,
      onDone: () => (ASLEEP.includes(instance.status) ? undefined : wake(instance)),
    }),
  );
  record(ME, branch == null ? "project resources changed" : "branch resources changed", {
    detail: `${project.id} ${branch ?? String(body.stage)}`,
  });
  publishProject(project);
  const answer = branch == null ? sizing.projectResources(project) : sizing.branchResources(project, branch);
  return ok({ ...answer, plan: found.plan, jobs, waiting: [] });
}
route("GET", "/projects/:id/resources", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(sizing.projectResources(project));
});
route("PUT", "/projects/:id/resources", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.resources");
  return applySizing(project, body);
});
route("GET", "/projects/:id/branches/:*branch/resources", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view", params.branch!);
  if (!branchList(project).some((b) => b.name === params.branch))
    throw new Problem(404, `${project.repository} has no branch ${params.branch}.`);
  return ok(sizing.branchResources(project, params.branch!));
});
route("PUT", "/projects/:id/branches/:*branch/resources", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.resources", params.branch!);
  if (!branchList(project).some((b) => b.name === params.branch))
    throw new Problem(404, `${project.repository} has no branch ${params.branch}.`);
  return applySizing(project, body, params.branch!);
});

// ---------------------------------------------------------------- promotion (src/sudoo/web/v1/promotion.py)

function knownBranch(project: DemoProject, branch: string) {
  if (!branchList(project).some((b) => b.name === branch)) throw new Problem(404, "There is no such branch.");
  return branch;
}
route("GET", "/projects/:id/branches/:*branch/promotion-check", ({ params, query }) => {
  const project = projectOf(params.id!);
  const branch = knownBranch(project, params.branch!);
  needInProject(project, "instances.view", branch);
  return ok(promotion.promotionCheck(project, branch, query.get("mode") === "merge"));
});
route("GET", "/projects/:id/compare", ({ params, query }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  const base = knownBranch(project, query.get("base") ?? "");
  const head = knownBranch(project, query.get("head") ?? "");
  if (base === head) throw new Problem(400, "Choose two different branches to compare.");
  return ok(promotion.compare(project, base, head));
});
// ---------------------------------------------------------------- branch flows (web/v1/branch_flows.py)

const mayIn = (project: DemoProject, permission: Permission) =>
  can(permission) && permissionsIn(project.access).includes(permission);
route("GET", "/projects/:id/merge-review", ({ params, query }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  const source = knownBranch(project, query.get("source") ?? "");
  const target = knownBranch(project, query.get("target") ?? "");
  return ok(flows.mergeReview(project, source, target, mayIn(project, "instances.update")));
});
function mergeWrite(project: DemoProject, body: Record<string, unknown>) {
  const source = knownBranch(project, String(body.source ?? ""));
  const target = knownBranch(project, String(body.target ?? ""));
  if (source === target) throw new Problem(400, "Choose two different branches.");
  needInProject(project, "instances.update", target);
  if (stageOf(project, target) === "production") {
    needInProject(project, "projects.manage", target);
    if (body.confirm_production !== true)
      throw new Problem(400, `${target} is a production branch: confirm that it changes ("confirm_production": true).`);
    confirmed();
  }
  return { source, target };
}
route("POST", "/projects/:id/merge-review/pull-request", ({ params, body }) => {
  const project = projectOf(params.id!);
  const { source, target } = mergeWrite(project, body);
  if (!setting("branch_merge_pr_by_panel"))
    throw new Problem(409, "Opening pull requests from the panel is switched off (BRANCH_MERGE_PR_BY_PANEL).");
  const number = 40 + (hash(`${project.id}${source}${target}`) % 50);
  record(ME, "pull request opened from the merge review", {
    detail: `${project.id} ${source} -> ${target}: #${number}`,
  });
  return created({ number, url: `https://github.com/${project.repository}/pull/${number}` });
});
route("POST", "/projects/:id/merge-review/merge", ({ params, body }) => {
  const project = projectOf(params.id!);
  const { source, target } = mergeWrite(project, body);
  if (!setting("branch_merge_by_panel"))
    throw new Problem(409, "Merging from the panel is switched off (BRANCH_MERGE_BY_PANEL). Open a pull request.");
  if (stageOf(project, target) === "production" && !setting("branch_merge_production_allowed"))
    throw new Problem(
      409,
      `${target} is a production branch: the panel never merges into production (BRANCH_MERGE_PRODUCTION_ALLOWED). Open a pull request, or use the panel's production flow.`,
    );
  record(ME, "branches merged from the merge review", { detail: `${project.id} ${source} -> ${target}` });
  return ok({ merged: true, sha: hex(40), message: `${source} was merged into ${target}.` });
});
route("GET", "/projects/:id/branches/:*branch/production-switch", ({ params }) => {
  const project = projectOf(params.id!);
  const branch = knownBranch(project, params.branch!);
  needInProject(project, "instances.view", branch);
  return ok(flows.productionSwitch(project, branch, mayIn(project, "projects.manage")));
});
route("POST", "/projects/:id/branches/:*branch/production-switch", ({ params, body }) => {
  const project = projectOf(params.id!);
  const branch = knownBranch(project, params.branch!);
  needInProject(project, "projects.manage", branch);
  const plan = flows.productionSwitch(project, branch, true);
  if (!plan.available || !plan.production.instance)
    throw new Problem(409, "This branch cannot be used for production now.");
  if (body.confirm !== project.name) throw new Problem(400, "Type the project's name exactly to confirm.");
  if (body.confirm_production !== true)
    throw new Problem(
      400,
      `${plan.production.instance} is production: confirm that its code changes ("confirm_production": true).`,
    );
  confirmed();
  if (plan.checklist?.blocking && body.promote_anyway !== true)
    throw new Problem(409, "The pre-promotion checklist has red items. Fix them, or switch anyway.");
  const instance = instances.get(plan.production.instance)!;
  const before = plan.production.branch ?? "";
  const app = appBranches.isAppProject(project) ? project : null;
  record(ME, "production branch switch started", {
    instance: instance.name,
    detail: `${project.id}: ${before} -> ${branch}`,
  });
  return accepted(
    startJob({
      instance: instance.name,
      action: `Use ${branch} for production`,
      kind: "production-switch",
      steps: app
        ? erpnext.STEPS.switched
        : [
            ...(plan.maintenance ? ["Putting production in maintenance"] : []),
            "Backing up production before the switch",
            `Switching the code to ${branch}`,
            "Upgrading modules",
            "Starting Odoo on the new code",
          ],
      status: "busy",
      onStart: () => addBackup(instance, "before-update", Date.now()),
      onDone: () => {
        instance.git.branch = branch;
        if (app) {
          erpnext.onBranch(instance, repoUrl(app.repo!.name), branch);
          appBranches.moveTo(instance, app.code.app, branch);
        }
        project.stages[branch] = "production";
        if (before) delete project.stages[before];
        record(ME, "production branch switched", {
          instance: instance.name,
          detail: `${project.id}: ${before} -> ${branch}`,
        });
        publishProject(project);
        wake(instance);
      },
    }),
  );
});
const productionBranchOf = (project: DemoProject) => productionInstance(project)?.git.branch ?? undefined;
route("GET", "/projects/:id/address", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(flows.address(project, mayIn(project, "projects.manage")));
});
route("POST", "/projects/:id/address/check", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage", productionBranchOf(project));
  if (!flows.address(project, true).supported) throw new Problem(409, "The production address cannot be changed here.");
  return ok(flows.checkAddress(project, String(body.label ?? "")));
});
route("PUT", "/projects/:id/address", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage", productionBranchOf(project));
  if (!flows.address(project, true).supported) throw new Problem(409, "The production address cannot be changed here.");
  if (body.confirm_production !== true)
    throw new Problem(400, 'This changes where production is reached: confirm it ("confirm_production": true).');
  confirmed();
  const done = flows.renameAddress(project, String(body.label ?? ""));
  record(ME, "production address changed", { detail: `${project.id}: ${done.old} -> ${done.url}` });
  return ok({ address: done.url, old_address: done.old, redirect_until: null, job: hex(12) });
});
route("GET", "/projects/:id/staging-refresh", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(promotion.schedule(project), {
    branches: promotion.stagingBranches(project),
    timezone: String(setting("timezone") ?? "UTC"),
  });
});
route("PUT", "/projects/:id/staging-refresh", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  needInProject(project, "instances.restore");
  const frequency = body.frequency as "off" | "daily" | "weekly";
  if (!["off", "daily", "weekly"].includes(frequency)) throw new Problem(400, "frequency: off, daily, weekly.");
  const time = String(body.time ?? "03:00");
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(time)) throw new Problem(400, 'time: "HH:MM" (00:00 to 23:59).');
  const weekday = Number(body.weekday ?? 6);
  if (!Number.isInteger(weekday) || weekday < 0 || weekday > 6)
    throw new Problem(400, "weekday: 0 (Monday) to 6 (Sunday).");
  const chosen = Array.isArray(body.branches) ? body.branches.map(String) : [];
  const saved = promotion.saveSchedule(project, { frequency, time, weekday, branches: chosen }, ME);
  record(ME, "staging refresh scheduled", { detail: `${project.id}: ${frequency} ${time}` });
  return ok(saved, { branches: promotion.stagingBranches(project) });
});
route("POST", "/projects/:id/staging-refresh/run", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.restore");
  const production = productionInstance(project);
  const started: string[] = [];
  const skipped: { instance: string; reason: string }[] = [];
  for (const branch of promotion.stagingBranches(project))
    for (const name of branch.instances) {
      const instance = instances.get(name);
      if (!instance || !production) {
        skipped.push({ instance: name, reason: "there is no production instance to copy" });
        continue;
      }
      if (project.access.locks[branch.name]) {
        skipped.push({ instance: name, reason: "the branch is locked" });
        continue;
      }
      if (instance.current_job) {
        skipped.push({ instance: name, reason: "it is busy with another job" });
        continue;
      }
      addBackup(production, "staging-copy", Date.now());
      startJob({
        instance: name,
        action: "Scheduled refresh from production",
        kind: "restore",
        status: "busy",
        steps: [
          `Copying the data of ${production.name} (production)`,
          `Loading the copy into database ${odooOf(instance).database}`,
          "Neutralising the copied data",
          "Starting Odoo",
        ],
        seconds: [2, 2.5, 1.5, 1.5],
        onDone: () => wake(instance),
      });
      started.push(name);
    }
  record(ME, "staging refreshed from production", { detail: `${project.id}: started ${started.join(", ") || "none"}` });
  return ok({ started, skipped }, undefined, started.length ? 202 : 200);
});
route("GET", "/projects/:id/move", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.move");
  const { data, meta } = projectMove.listMoves(project);
  return ok(data, meta);
});
route("POST", "/projects/:id/move", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.move");
  return ok(projectMove.planMove(project, body), undefined, 202);
});
route("POST", "/projects/:id/move/:move/cancel", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.move");
  return ok(projectMove.cancelMove(project, params.move!));
});
route("POST", "/projects/:id/move/:move/back", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.move");
  return ok(projectMove.moveBack(project, params.move!), undefined, 202);
});
route("GET", "/projects/:id/previews", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  const options = projectResource(project).options;
  const list = promotion.previews(project);
  return ok(list, {
    enabled: options.pr_previews,
    limit: options.pr_preview_limit,
    forks: options.pr_previews_forks,
    app_connected: true,
    can_comment: true,
    created: list.filter((p) => !p.existing && p.status !== "refused").length,
  });
});

// ---------------------------------------------------------------- status and notifications (web/v1/project_status.py, notifications.py)

const managesProject = (project: DemoProject) =>
  can("projects.manage") && permissionsIn(project.access).includes("projects.manage");
// personal data masked in copies (instances/masking.py): the project's choice and rules; the demo's copies are not
// masked, so instances have no report
const MASK_KINDS = ["name", "email", "phone", "street", "vat", "bank_account", "identifier", "note", "keep"];
const DEMO_MASK_DEFAULTS = [
  ["res.partner", "name", "name"],
  ["res.partner", "email", "email"],
  ["res.partner", "phone", "phone"],
  ["res.partner", "street", "street"],
  ["res.partner", "vat", "vat"],
  ["res.partner", "comment", "note"],
  ["res.partner.bank", "acc_number", "bank_account"],
  ["hr.employee", "work_email", "email"],
  ["crm.lead", "email_from", "email"],
].map(([model, field, kind]) => ({ model: model!, field: field!, kind: kind! }));
const demoMasking = new Map<string, { own: boolean | null; rules: { model: string; field: string; kind: string }[] }>();

function maskingView(project: DemoProject) {
  const found = demoMasking.get(project.id) ?? { own: null, rules: [] };
  const server = setting("staging_mask_personal_data") === true;
  return {
    enabled: found.own ?? server,
    own: found.own,
    server,
    rules: found.rules,
    defaults: DEMO_MASK_DEFAULTS,
    kinds: MASK_KINDS,
    rules_max: Number(setting("staging_mask_rules_max") ?? 100),
  };
}

route("GET", "/projects/:id/masking", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(maskingView(project));
});

route("PUT", "/projects/:id/masking", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  const found = demoMasking.get(project.id) ?? { own: null, rules: [] };
  if ("mask" in body) {
    if (body.mask !== null && typeof body.mask !== "boolean")
      throw new Problem(400, '"mask" is true, false or null (follow the server).');
    found.own = body.mask as boolean | null;
  }
  if ("rules" in body) {
    const rules = Array.isArray(body.rules) ? (body.rules as Record<string, unknown>[]) : [];
    for (const rule of rules) {
      if (!/^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$/.test(String(rule.model ?? "")))
        throw new Problem(400, `${String(rule.model)} is not an Odoo model name (such as res.partner).`);
      if (!/^[a-z_][a-z0-9_]{0,62}$/.test(String(rule.field ?? "")))
        throw new Problem(400, `${String(rule.field)} is not an Odoo field name (such as email).`);
      if (!MASK_KINDS.includes(String(rule.kind)))
        throw new Problem(400, `${String(rule.kind)} is not a kind of value.`);
    }
    found.rules = rules.map((r) => ({ model: String(r.model), field: String(r.field), kind: String(r.kind) }));
  }
  demoMasking.set(project.id, found);
  record(ME, "masking of copies changed", { detail: project.id });
  return ok(maskingView(project));
});

route("GET", "/instances/:name/masking", ({ params }) => {
  needOn(params.name!, "instances.view");
  instanceOf(params.name!);
  return ok(null);
});

route("GET", "/projects/:id/health", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  if (setting("health_score") === false) throw new Problem(404, "The project health score is off on this panel.");
  const production = membersOf(project.id).filter((i) => i.stage === "production");
  return ok(projectHealth(production, setting, project.framework));
});

route("GET", "/projects/:id/status", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(statusPages.projectStatus(project, managesProject(project)));
});
route("PUT", "/projects/:id/status/public", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  record(ME, "public status page " + (body.enabled === true ? "on" : "off"), { detail: project.id });
  return ok(statusPages.changePublic(project, body));
});
route("GET", "/public-status/:token", ({ params }) =>
  ok(statusPages.publicStatus(params.token!, (id) => projects.get(id))),
);
route("GET", "/projects/:id/notifications", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  return ok(statusPages.notificationsOf(project.id));
});
route("POST", "/projects/:id/notifications", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  const channel = statusPages.addChannel(project.id, body);
  record(ME, "notification channel added", { detail: `${project.id}: ${channel.name} (${channel.type})` });
  return created(channel);
});
route("PATCH", "/projects/:id/notifications/:channel", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  return ok(statusPages.changeChannel(statusPages.channelOf(project.id, params.channel!), body));
});
route("DELETE", "/projects/:id/notifications/:channel", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  statusPages.removeChannel(statusPages.channelOf(project.id, params.channel!).id);
  return none();
});
route("POST", "/projects/:id/notifications/:channel/test", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  return ok(statusPages.testChannel(statusPages.channelOf(project.id, params.channel!)));
});
route("POST", "/projects/:id/notifications/:channel/signing-secret", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  return ok(statusPages.newSigningSecret(statusPages.channelOf(project.id, params.channel!)));
});

// ---------------------------------------------------------------- the repository guard (web/v1/repo_guard.py)

const guardsProject = (project: DemoProject) =>
  can("projects.access") && permissionsIn(project.access).includes("projects.access");
function guardChanger(id: string) {
  const project = projectOf(id);
  needInProject(project, "projects.access");
  return project;
}
route("GET", "/projects/:id/guard", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(guard.guardView(project, guardsProject(project)));
});
route("PATCH", "/projects/:id/guard", ({ params, body }) => {
  const project = guardChanger(params.id!);
  const view = guard.setBlock(project, body.block_promotion, true);
  record(ME, `repository guard: failing checks ${view.block_promotion ? "block" : "do not block"} promotion`, {
    detail: project.id,
  });
  return ok(view);
});
route("POST", "/projects/:id/guard/checks/preview", ({ params, body }) => {
  const project = guardChanger(params.id!);
  return ok(guard.previewChecks(project, guard.cleanChecks(body.checks, guard.currentChecks(project))));
});
route("PUT", "/projects/:id/guard/checks", ({ params, body }) => {
  const project = guardChanger(params.id!);
  const checks = guard.cleanChecks(body.checks, guard.currentChecks(project));
  if (body.dry_run === true) return ok({ ...guard.previewChecks(project, checks), result: "dry_run" });
  const result = guard.syncChecks(project, checks);
  record(ME, `repository guard: checks ${checks.enabled ? "on" : "off"} (${result.result})`, {
    detail: `${project.id}: ${result.pull?.url ?? "no pull request"}`,
  });
  return ok(result);
});
route("POST", "/projects/:id/guard/pull/refresh", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.manage");
  return ok(guard.refreshPull(project));
});
route("GET", "/projects/:id/guard/results", ({ params, query }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  const shas = (query.get("sha") ?? "").split(",").filter(Boolean);
  // the demo's commits have short hashes; the panel takes full ones only
  if (shas.length > 30 || shas.some((s) => !/^[0-9a-f]{7,40}$/.test(s)))
    throw new Problem(400, "sha: up to 30 full commit hashes, comma-separated.");
  return ok(guard.results(project, shas));
});
route("POST", "/projects/:id/guard/rules/preview", ({ params, body }) => {
  const project = guardChanger(params.id!);
  return ok(
    guard.planRules(project, guard.cleanRules(body.rules, guard.currentRules(project)), body.turn_off === true),
  );
});
route("PUT", "/projects/:id/guard/rules", ({ params, body }) => {
  const project = guardChanger(params.id!);
  const result = guard.changeRules(
    project,
    guard.cleanRules(body.rules, guard.currentRules(project)),
    body.confirm,
    false,
    body.dry_run === true,
  );
  if (result.result === "applied")
    record(ME, "repository guard: branch rules applied", {
      detail: `${project.id}: ${result.changes} changes with rulesets`,
    });
  return ok(result);
});
route("DELETE", "/projects/:id/guard/rules", ({ params, body }) => {
  const project = guardChanger(params.id!);
  const result = guard.changeRules(project, guard.currentRules(project), body.confirm, true, body.dry_run === true);
  if (result.result === "removed")
    record(ME, "repository guard: branch rules removed", { detail: `${project.id}: ${result.changes} removed` });
  return ok(result);
});

// ---------------------------------------------------------------- teams, access and locks (projects/access.py)

const usedIn = (teamId: string) =>
  [...projects.values()]
    .filter((p) => {
      const lists = [
        p.access.grants,
        ...Object.values(p.access.branches).map((b) => b.grants),
        ...Object.values(p.access.locks).map((l) => l.allow),
      ];
      return lists.some((entries) => entries.some((e) => e.type === "team" && e.id === teamId));
    })
    .map((p) => ({ id: p.id, name: p.name }));

function teamOf(id: string) {
  const team = teams.get(id);
  if (!team) throw new Problem(404, "This team does not exist.");
  return team;
}

function cleanMembers(raw: unknown): string[] {
  if (!Array.isArray(raw)) throw new Problem(400, 'members: a list of account names, for example ["ada", "omar"].');
  const found = [...new Set(raw.map(String))].sort();
  const unknown = found.find((m) => !users.some((u) => u.name === m));
  if (unknown) throw new Problem(400, `There is no account ${unknown}.`);
  return found;
}

function cleanTeamName(raw: unknown, other?: string): string {
  const name = String(raw ?? "")
    .trim()
    .replace(/\s+/g, " ");
  if (!name) throw new Problem(400, "Give the team a name.");
  if (name.length > 60) throw new Problem(400, "A team's name is at most 60 characters.");
  if ([...teams.values()].some((t) => t.id !== other && t.name.toLowerCase() === name.toLowerCase()))
    throw new Problem(409, `There is a team called ${name} already.`);
  return name;
}

route("GET", "/teams", () => {
  if (!can("teams.manage")) need("projects.access", "/api/v1/teams");
  return ok([...teams.values()].sort((a, b) => a.name.localeCompare(b.name)).map((t) => teamResource(t, usedIn(t.id))));
});
route("POST", "/teams", ({ body }) => {
  need("teams.manage", "/api/v1/teams");
  const name = cleanTeamName(body.name);
  let id = slug(name).slice(0, 36) || "team";
  for (let n = 2; teams.has(id); n++) id = `${slug(name).slice(0, 33)}-${n}`;
  const team = {
    id,
    name,
    description: String(body.description ?? "")
      .trim()
      .slice(0, 200),
    members: "members" in body ? cleanMembers(body.members) : [],
    created_at: Date.now(),
    created_by: ME,
    changed_at: Date.now(),
    changed_by: ME,
  };
  teams.set(id, team);
  record(ME, "team created", { detail: `${id} (${name}): members ${team.members.join(", ") || "none"}` });
  return created(teamResource(team, []));
});
route("PATCH", "/teams/:id", ({ params, body }) => {
  need("teams.manage", `/api/v1/teams/${params.id}`);
  const team = teamOf(params.id!);
  const before = [...team.members];
  if ("name" in body) team.name = cleanTeamName(body.name, team.id);
  if ("description" in body)
    team.description = String(body.description ?? "")
      .trim()
      .slice(0, 200);
  if ("members" in body) team.members = cleanMembers(body.members);
  Object.assign(team, { changed_at: Date.now(), changed_by: ME });
  const added = team.members.filter((m) => !before.includes(m));
  const removed = before.filter((m) => !team.members.includes(m));
  record(ME, "team changed", {
    detail: `${team.id}: ${[added.length ? `added ${added.join(", ")}` : "", removed.length ? `removed ${removed.join(", ")}` : ""].filter(Boolean).join(", ") || "name or description changed"}`,
  });
  for (const project of projects.values()) publishProject(project);
  return ok(teamResource(team, usedIn(team.id)));
});
route("DELETE", "/teams/:id", ({ params }) => {
  need("teams.manage", `/api/v1/teams/${params.id}`);
  const team = teamOf(params.id!);
  teams.delete(team.id);
  const keep = <T extends { type: string; id: string }>(entries: T[]) =>
    entries.filter((e) => !(e.type === "team" && e.id === team.id));
  for (const project of projects.values()) {
    project.access.grants = keep(project.access.grants);
    for (const rule of Object.values(project.access.branches)) rule.grants = keep(rule.grants);
    for (const lock of Object.values(project.access.locks)) lock.allow = keep(lock.allow);
    setLocks(project.id, project.access, announce);
    publishProject(project);
  }
  record(ME, "team deleted", { detail: `${team.id} (${team.name})` });
  return none();
});

function accessResource(project: DemoProject) {
  const a = project.access;
  return {
    mode: a.mode,
    grants: described(a.grants),
    branches: Object.fromEntries(
      Object.entries(a.branches).map(([b, v]) => [b, { restricted: v.restricted, grants: described(v.grants) }]),
    ),
    locks: Object.fromEntries(Object.entries(a.locks).map(([b, v]) => [b, { ...v, allow: described(v.allow) }])),
    levels: LEVELS,
    github: githubAccess(project),
    github_read_role: a.githubReadRole ?? "viewer",
    model: a.model,
    roles: rolesResource(a),
    requests_enabled: setting("access_requests") !== false,
    request_max_hours: Number(setting("access_request_max_hours") ?? 8),
  };
}

const RIGHT_LABELS: Record<string, string> = {};
function rolesResource(a: DemoAccess) {
  const matrix = matrixOf(a);
  const scopes: Scope[] = [...STAGES, "project"];
  return {
    levels: LEVELS.filter((l) => l !== "none"),
    editable: EDITABLE_LEVELS,
    stages: scopes,
    rights: { stage: STAGE_RIGHTS, project: PROJECT_RIGHTS },
    labels: RIGHT_LABELS,
    matrix: Object.fromEntries(LEVELS.filter((l) => l !== "none").map((l) => [l, matrix[l]])),
    changed: Object.fromEntries(Object.entries(a.matrix ?? {}).map(([l, sc]) => [l, Object.keys(sc ?? {})])),
  };
}

/** Who can do what (projects/people.py), as the demo's visitor sees each account: its role and source. */
function peopleOf(project: DemoProject) {
  const matrix = matrixOf(project.access);
  const DEFAULT: Record<string, AccessLevel> = {
    super_admin: "admin",
    admin: "admin",
    maintainer: "maintainer",
    developer: "developer",
    viewer: "view",
    member: "tester",
  };
  const nile = project.id === "nile-logistics";
  return users.map((u) => {
    const own = project.access.grants.find((g) => g.type === "user" && g.id === u.name);
    const team = nile && ["karim", "ines"].includes(u.name);
    const level: AccessLevel = ["super_admin", "admin"].includes(u.role)
      ? "admin"
      : (own?.level ?? (team ? "developer" : (DEFAULT[u.role] ?? "none")));
    const source = ["super_admin", "admin"].includes(u.role)
      ? "admin"
      : own
        ? "grant"
        : team
          ? "team"
          : u.github && !project.plain && u.name === "lena"
            ? "github"
            : "role";
    const label =
      source === "team"
        ? "team Nile squad"
        : source === "github"
          ? "GitHub: maintain, via team example-integrator/backend"
          : "";
    return {
      user: u.name,
      name: u.display_name,
      panel_role: u.role,
      level,
      source,
      source_label: label,
      stages: Object.fromEntries(STAGES.map((s) => [s, matrix[level][s]])),
      project: matrix[level].project,
      temporary: elevations
        .filter(
          (e) =>
            e.user === u.name && e.project === project.id && e.status === "approved" && (e.expires ?? 0) > Date.now(),
        )
        .map((e) => ({ id: e.id, stage: e.stage, level: e.level, expires: (e.expires ?? 0) / 1000 })),
    };
  });
}

function requestResource(e: (typeof elevations)[number]) {
  const user = users.find((u) => u.name === e.user);
  const over = e.status === "approved" && (e.expires ?? 0) <= Date.now();
  return {
    id: e.id,
    user: e.user,
    name: user?.display_name ?? e.user,
    stage: e.stage,
    level: e.level,
    hours: e.hours,
    reason: e.reason,
    status: over ? "expired" : e.status,
    asked_at: iso(e.asked),
    decided_by: e.decided_by ?? null,
    decided_at: e.decided_by ? iso(e.asked) : null,
    expires_at: e.expires ? iso(e.expires) : null,
    note: "",
  };
}

/** Access from GitHub: each linked person's permission on the project's repository, and the level it gives. */
function githubAccess(project: DemoProject) {
  const on = setting("github_sign_in") !== false && setting("github_access_from_repositories") !== false;
  const permission: Record<string, [string, AccessLevel]> = {
    "lena-b": ["maintain", "maintainer"],
    karimsaleh: ["write", "developer"],
    "sara-nassar": ["admin", "admin"],
  };
  return {
    enabled: on,
    repository: project.repository,
    people: users
      .filter((u) => u.github)
      .map((u) => {
        const [word, level] = permission[u.github!.login] ?? [
          "read",
          project.access.githubReadRole === "tester" ? "tester" : "view",
        ];
        return {
          user: u.name,
          name: u.display_name,
          github_login: u.github!.login,
          applies: on && !["super_admin", "admin"].includes(u.role),
          permission: word,
          level,
          covered: true,
          checked: Date.now() / 1000 - 4 * 60,
        };
      }),
  };
}

function cleanSubjects<T extends boolean>(
  raw: unknown,
  what: string,
  withLevel: T,
): T extends true ? DemoAccess["grants"] : DemoAccess["locks"][string]["allow"] {
  if (raw == null) return [] as never;
  if (!Array.isArray(raw)) throw new Problem(400, `${what}: a list of entries.`);
  const found = new Map<string, Record<string, string>>();
  for (const entry of raw as Record<string, unknown>[]) {
    const type =
      entry.type === "team" || entry.type === "user" || (withLevel && entry.type === "github_team") ? entry.type : null;
    if (!type) throw new Problem(400, `${what}: type is team, user or github_team.`);
    const id = String(entry.id ?? "");
    const known =
      type === "github_team"
        ? /^[\w-]+\/[\w.-]+$/.test(id)
        : type === "team"
          ? teams.has(id)
          : users.some((u) => u.name === id);
    if (!known) throw new Problem(400, `${what}: there is no ${type === "team" ? "team" : "account"} '${id}'.`);
    const item: Record<string, string> = { type, id };
    if (withLevel) {
      if (!LEVELS.includes(entry.level as never)) throw new Problem(400, `${what}: level is ${LEVELS.join(", ")}.`);
      item.level = String(entry.level);
    }
    found.set(`${type}:${id}`, item);
  }
  return [...found.values()] as never;
}

type GrantLike = { type: string; id: string; level?: string };
/** Who was added, removed or given another level, in the project's grants and each branch's. */
function grantChanges(project: string, before: DemoAccess, after: DemoAccess) {
  const levels = (items: readonly GrantLike[] | undefined) =>
    new Map((items ?? []).map((g) => [`${g.type}\u0000${g.id}`, g.level ?? ""]));
  const scopes: [string, readonly GrantLike[] | undefined, readonly GrantLike[] | undefined][] = [
    ["", before.grants, after.grants],
  ];
  for (const branch of [
    ...new Set([...Object.keys(before.branches ?? {}), ...Object.keys(after.branches ?? {})]),
  ].sort())
    scopes.push([branch, before.branches?.[branch]?.grants, after.branches?.[branch]?.grants]);
  const found: { kind: string; type: string; id: string; detail: string }[] = [];
  for (const [branch, oldItems, newItems] of scopes) {
    const was = levels(oldItems);
    const now = levels(newItems);
    for (const key of [...new Set([...was.keys(), ...now.keys()])].sort()) {
      const [type = "", id = ""] = key.split("\u0000");
      const a = was.get(key);
      const b = now.get(key);
      if (a === b) continue;
      const kind = a === undefined ? "added" : b === undefined ? "removed" : "changed";
      const what = a === undefined ? `added as ${b}` : b === undefined ? `${a} -> removed` : `${a} -> ${b}`;
      const subject =
        type === "user" ? `user ${id}` : type === "team" ? `team ${teams.get(id)?.name ?? id}` : `GitHub team ${id}`;
      found.push({ kind, type, id, detail: `${branch ? `${project} branch ${branch}` : project}: ${subject} ${what}` });
    }
  }
  return found;
}

route("GET", "/projects/:id/access", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  return ok(accessResource(project), { permissions: permissionsIn(project.access) });
});
route("PUT", "/projects/:id/access", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  const mode = body.mode === "restricted" ? "restricted" : "panel_roles";
  const grants = cleanSubjects(body.grants, "grants", true);
  const branches: DemoAccess["branches"] = {};
  for (const [branch, rule] of Object.entries((body.branches ?? {}) as Record<string, Record<string, unknown>>)) {
    const own = cleanSubjects(rule.grants, `branches.${branch}.grants`, true);
    if (own.length || rule.restricted === true)
      branches[branch] = { restricted: rule.restricted === true, grants: own };
  }
  const after: DemoAccess = { ...project.access, mode, grants, branches };
  if (!permissionsIn(after).includes("projects.access"))
    throw new Problem(
      409,
      "After this change you could no longer manage this project's access. Grant yourself (or one of your teams) the admin level first.",
    );
  const changes = grantChanges(project.id, project.access, after);
  const count = (kind: string) => changes.filter((c) => c.kind === kind).length;
  const modeBefore = project.access.mode;
  project.access = after;
  record(ME, "project access changed", {
    detail: `${project.id}: mode ${modeBefore} -> ${mode}, ${count("added")} added, ${count("removed")} removed, ${count("changed")} changed, branch rules ${Object.keys(branches).join(", ") || "none"}`,
  });
  // one entry per person or team, naming the account and both levels (web/v1/projects.py grant_changes)
  for (const change of changes)
    record(ME, "project access grant changed", {
      detail: change.detail,
      ...(change.type === "user" ? { target: change.id } : {}),
    });
  publishProject(project);
  return ok(accessResource(project));
});
route("PUT", "/projects/:id/branches/:*branch/lock", ({ params, body }) => {
  const project = projectOf(params.id!);
  const branch = params.branch!.replace(/\/lock$/, "");
  const before = project.access.locks[branch];
  if (before) {
    need("projects.access");
    if (!mayUnlock(project.access, branch))
      throw new Problem(
        403,
        `The branch ${branch} is locked by ${before.locked_by}: only the people and teams its lock allows (and super admins) may change or remove it.`,
      );
  } else needInProject(project, "projects.access", branch, `lock ${project.id} ${branch}`);
  if (!branchList(project, true).some((b) => b.name === branch)) throw new Problem(404, "There is no such branch.");
  const allow = cleanSubjects(body.allow, "allow", false);
  if (
    !allow.some((e) => e.type === "user" && e.id === ME) &&
    !allow.some((e) => e.type === "team" && teams.get(e.id)?.members.includes(ME))
  )
    allow.push({ type: "user", id: ME });
  const lock = {
    locked_by: before?.locked_by ?? ME,
    locked_at: before?.locked_at ?? Math.round(Date.now() / 1000),
    reason: String(body.reason ?? "")
      .trim()
      .slice(0, 200),
    allow,
  };
  project.access.locks[branch] = lock;
  record(ME, before ? "branch lock changed" : "branch locked", {
    detail: `${project.id} ${branch}: allows ${allow.map((e) => `${e.type} ${e.id}`).join(", ")}`,
  });
  setLocks(project.id, project.access, announce);
  publishProject(project);
  return ok({ ...lock, allow: described(allow) });
});
route("DELETE", "/projects/:id/branches/:*branch/lock", ({ params }) => {
  const project = projectOf(params.id!);
  const branch = params.branch!.replace(/\/lock$/, "");
  const lock = project.access.locks[branch];
  if (!lock) throw new Problem(404, `${branch} is not locked.`);
  need("projects.access", `unlock ${project.id} ${branch}`);
  if (!mayUnlock(project.access, branch)) {
    record(ME, `refused: unlock ${project.id} ${branch}`, { ok: false });
    throw new Problem(
      403,
      `The branch ${branch} is locked by ${lock.locked_by}: only the people and teams its lock allows (and super admins) may unlock it.`,
    );
  }
  delete project.access.locks[branch];
  record(ME, "branch unlocked", { detail: `${project.id} ${branch} (locked by ${lock.locked_by})` });
  setLocks(project.id, project.access, announce);
  publishProject(project);
  return none();
});

// ---------------------------------------------------------------- support access (src/sudoo/support/): the demo has
// no connection to Sudoo.sh, so access cannot be granted here

// support access (the premium "support" package, support.ts)
route("GET", "/support-access/status", () => ok(support.supportStatus(can("support_access.manage"))));
route("GET", "/support-access", () => {
  need("support_access.manage", "/api/v1/support-access");
  return ok(support.supportOverview());
});
route("POST", "/support-access/grants", ({ body }) => {
  need("support_access.manage", "/api/v1/support-access/grants");
  return created(support.grantAccess(body));
});
route("DELETE", "/support-access/grants/:id", ({ params }) => {
  need("support_access.manage", `/api/v1/support-access/grants/${params.id}`);
  support.withdraw(params.id!);
  return none();
});
route("POST", "/support-access/end", () => {
  need("support_access.manage", "/api/v1/support-access/end");
  support.endAll();
  return none();
});

// servers (the premium "servers" package, servers.ts)
route("GET", "/servers", () => {
  need("servers.manage", "/api/v1/servers");
  const { data, meta } = fleet.listServers();
  return ok(data, meta);
});
route("GET", "/servers/:id", ({ params }) => {
  need("servers.manage", `/api/v1/servers/${params.id}`);
  return ok(fleet.getServer(params.id!));
});
route("POST", "/servers", ({ body }) => {
  need("servers.manage", "/api/v1/servers");
  const server = fleet.addServer(body);
  return { status: 201, body: { data: server }, headers: { Location: `/api/v1/servers/${String(server.id)}` } };
});
route("PATCH", "/servers/:id", ({ params, body }) => {
  need("servers.manage", `/api/v1/servers/${params.id}`);
  return ok(fleet.changeServer(params.id!, body));
});
route("POST", "/servers/:id/join-code", ({ params }) => {
  need("servers.manage", `/api/v1/servers/${params.id}/join-code`);
  return ok(fleet.newJoinCode(params.id!));
});
route("POST", "/servers/:id/approve", ({ params, body }) => {
  need("servers.manage", `/api/v1/servers/${params.id}/approve`);
  return ok(fleet.approveServer(params.id!, body));
});
route("POST", "/servers/:id/revoke", ({ params, body }) => {
  need("servers.manage", `/api/v1/servers/${params.id}/revoke`);
  return ok(fleet.revokeServer(params.id!, body));
});
route("DELETE", "/servers/:id", ({ params, body }) => {
  need("servers.manage", `/api/v1/servers/${params.id}`);
  fleet.removeServer(params.id!, body);
  return none();
});
route("GET", "/move-targets", () => {
  need("instances.move", "/api/v1/move-targets");
  return ok(fleet.moveTargets());
});
route("POST", "/instances/:name/move", ({ params, body }) => {
  needOn(params.name!, "instances.move", `/api/v1/instances/${params.name}/move`);
  const instance = instances.get(params.name!);
  if (!instance) throw new Problem(404, "This instance does not exist.");
  return accepted(fleet.moveInstance(instance, body));
});

// ---------------------------------------------------------------- the panel's plan (src/sudoo/entitlements.py)

route("GET", "/plan", () => {
  need("instances.view");
  const names = new Set<string>();
  for (const project of projects.values())
    for (const branch of branchList(project, true))
      if (branch.stage === "production") names.add(`${project.id}/${branch.name}`);
  for (const instance of instances.values())
    if (!instance.project && instance.stage === "production") names.add(instance.name);
  const byStage = { production: 0, staging: 0, development: 0 };
  for (const instance of instances.values()) byStage[instance.stage] += 1;
  // the main server is never counted: only the joined servers
  const joinedServers = fleet.serversActive()
    ? [...fleet.servers.values()].filter((s) => s.status === "active" || s.status === "joined").length
    : 0;
  const plan = currentPlan();
  const entitlements = ENTITLEMENTS[plan];
  const limit = entitlements.max_production_branches ?? Infinity;
  const used = names.size;
  const planName = plan.charAt(0).toUpperCase() + plan.slice(1);
  const linked = plan !== "free";
  return ok({
    plan,
    // Pro and Business come from a linked Sudoo.sh account; Free is the plan of a panel not linked yet
    source: linked ? "hub" : "unlinked",
    linked,
    account_name: linked ? "Example Integrator" : null,
    received_at: linked ? iso(Date.now() - 6 * 60 * 1000) : null,
    valid_until: linked ? iso(Date.now() + 23 * HOUR) : null,
    entitlements: { ...entitlements, ...(entitlements.period ? { renews_at: iso(OPENED + 210 * DAY) } : {}) },
    production_withheld: null,
    banned: false,
    over_limit: [],
    usage: {
      servers: joinedServers + 1,
      additional_servers: joinedServers,
      projects: projects.size,
      production_branches: used,
      production_branch_names: [...names].sort(),
      instances_by_stage: byStage,
    },
    production_refusal:
      used >= limit
        ? `The ${planName} plan allows ${limit} production ${limit === 1 ? "branch" : "branches"}, and this panel has ${used}. Move one out of production, or get more production branches. See the plans at https://sudoo.sh/pricing, or manage yours at https://app.sudoo.sh.`
        : null,
    production_keep: null,
    leaving_production: [],
    links: { pricing: "https://sudoo.sh/pricing", account: "https://app.sudoo.sh", keep: "https://app.sudoo.sh/plan" },
    checked_at: iso(Date.now()),
    // on the Free plan the demo shows the banner of a panel that is not linked yet (src/sudoo/link_deadline.py): to
    // super admins and administrators only, five of its seven days left
    link_deadline:
      !linked && ["super_admin", "admin"].includes(users.find((u) => u.name === ME)?.role ?? "")
        ? {
            linked: false,
            first_run: iso(OPENED - 2 * DAY),
            deadline_days: 7,
            deadline: iso(OPENED + 5 * DAY),
            days_left: 5,
            restricted: false,
          }
        : null,
  });
});

// ---------------------------------------------------------------- dispatching

const PUBLIC = ["/setup", "/contact", "/portal", "/session", "/session/second-factor", "/invitation", "/public-status"];

export function remember() {
  try {
    sessionStorage.setItem("sudoo.demo", JSON.stringify({ role: session.role, signedIn: session.signedIn }));
  } catch {
    /* private window: the demo starts over on a reload */
  }
}

export { created, none, ok, route };

// products and starter data (demo/backend/catalog.ts)
installCatalog({ route, ok, created, none, need, can, projectOf, needInProject });
installConfirm({
  route: route as never,
  ok: (data) => ok(data),
  none,
  signedIn,
  record: (event, method) => record(ME, event, method ? { detail: method } : {}),
  setting: (key) => settings.find((s) => s.key === key)?.value,
  factors: () => users.find((u) => u.name === ME)!.second_factors,
  passkeys: passkeyCount,
  recoveryLeft: () => recovery.left,
  takePasskey: takeStepUp,
  startPasskey: startStepUp,
});
installPasskeys({
  route,
  ok,
  created,
  none,
  signedIn,
  signIn: () => {
    session.signedIn = true;
    confirmBySignIn(true);
    remember();
    return created(me());
  },
});

export async function answer(method: string, path: string, query: URLSearchParams, body: unknown): Promise<Answer> {
  for (const r of routes) {
    if (r.method !== method) continue;
    const match = r.pattern.exec(path);
    if (!match) continue;
    const params = Object.fromEntries(r.names.map((name, i) => [name, decodeURIComponent(match[i + 1]!)]));
    try {
      if (!PUBLIC.some((p) => path === p || path.startsWith(`${p}/`))) signedIn();
      const premium = gatedBy(method, path);
      if (premium) needPremium(premium);
      const refused = erpnext.notFor(method, path);
      if (refused && visible(refused))
        throw new Problem(404, `${applicationOf(refused)} instances do not support this.`);
      if (path.startsWith("/mail-templates")) await mail.ready(); // loaded on first use (backend/mail.ts)
      return await r.handler({ method, params, query, body: (body ?? {}) as Record<string, unknown> });
    } catch (error) {
      if (error instanceof Problem)
        return problem(
          error.status,
          error.detail,
          path,
          error instanceof ConfirmRequired ||
            error instanceof appBranches.RefusedApp ||
            error instanceof ProblemWith ||
            error instanceof subAddress.SubAddressRefused
            ? error.extra
            : undefined,
        );
      console.error(error);
      return problem(500, "The demo's in-browser server failed on this request. Reload the page to start again.", path);
    }
  }
  return problem(404, "Not found.", path);
}

const TITLES: Record<number, string> = {
  400: "Bad Request",
  401: "Unauthorized",
  402: "Payment Required",
  403: "Forbidden",
  404: "Not Found",
  409: "Conflict",
  500: "Internal Server Error",
};
function problem(status: number, detail: string, path: string, extra?: Record<string, unknown>): Answer {
  return {
    status,
    body: {
      ...extra,
      type: "about:blank",
      title: TITLES[status] ?? "Error",
      status,
      detail,
      instance: `/api/v1${path}`,
      request_id: hex(16),
    },
  };
}

// ---------------------------------------------------------------- project roles (projects/project_roles.py)

route("PUT", "/projects/:id/access/matrix", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  const raw = body.matrix as Record<string, Record<string, Permission[]>> | null;
  const kept: DemoAccess["matrix"] = {};
  for (const [level, scopes] of Object.entries(raw ?? {})) {
    if (!EDITABLE_LEVELS.includes(level as AccessLevel))
      throw new Problem(400, `matrix: '${level}' cannot be changed; levels: ${EDITABLE_LEVELS.join(", ")}.`);
    for (const [scope, rights] of Object.entries(scopes)) {
      const before = ROLE_DEFAULTS[level as AccessLevel][scope as Scope];
      if (JSON.stringify([...rights].sort()) !== JSON.stringify([...before].sort()))
        (kept[level as AccessLevel] ??= {})[scope as Scope] = rights;
    }
  }
  project.access = { ...project.access, matrix: kept };
  record(ME, "project roles changed", { detail: `${project.id}: ${Object.keys(kept).join(", ") || "defaults"}` });
  publishProject(project);
  return ok(accessResource(project));
});
route("GET", "/projects/:id/access/people", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  return ok(peopleOf(project));
});
route("PUT", "/projects/:id/access/github-read-role", ({ params, body }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  const role = (body as { role?: string }).role;
  if (role !== "viewer" && role !== "tester") throw new Problem(400, 'role: "viewer" or "tester".');
  project.access = { ...project.access, githubReadRole: role };
  publishProject(project);
  return ok(accessResource(project));
});
route("GET", "/projects/:id/access/model", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  return ok({ model: project.access.model, changes: [] });
});
route("POST", "/projects/:id/access/model", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "projects.access");
  project.access = { ...project.access, model: "project_roles" };
  publishProject(project);
  return ok({ model: "project_roles", changes: [] });
});
route("GET", "/projects/:id/role-requests", ({ params }) => {
  const project = projectOf(params.id!);
  const manages = permissionsIn(project.access).includes("projects.access");
  return ok(
    elevations
      .filter((e) => e.project === project.id && (manages || e.user === ME))
      .map(requestResource)
      .reverse(),
  );
});
route("POST", "/projects/:id/role-requests", ({ params, body }) => {
  const project = projectOf(params.id!);
  const reason = String(body.reason ?? "").trim();
  const hours = Number(body.hours);
  const max = Number(setting("access_request_max_hours") ?? 8);
  if (reason.length < 10) throw new Problem(400, "reason: say why you need it, in 10 to 500 characters.");
  if (!(hours > 0 && hours <= max))
    throw new Problem(400, `hours: more than 0, at most ${max} (ACCESS_REQUEST_MAX_HOURS).`);
  const made = {
    id: hex(12),
    project: project.id,
    user: ME,
    stage: body.stage as Stage,
    level: body.level as AccessLevel,
    hours,
    reason,
    status: "pending",
    asked: Date.now(),
  };
  elevations.push(made);
  record(ME, "temporary access asked", { detail: `${project.id}: ${made.level} in ${made.stage} for ${hours} h` });
  return created(requestResource(made));
});
for (const how of ["approve", "refuse"] as const)
  route("POST", `/projects/:id/role-requests/:rid/${how}`, ({ params }) => {
    const project = projectOf(params.id!);
    needInProject(project, "projects.access");
    const found = elevations.find((e) => e.id === params.rid && e.project === project.id);
    if (!found || found.status !== "pending")
      throw new Problem(409, "This request is not waiting for a decision any more.");
    found.status = how === "approve" ? "approved" : "refused";
    found.decided_by = ME;
    if (how === "approve") found.expires = Date.now() + found.hours * HOUR;
    record(ME, `temporary access ${how === "approve" ? "approved" : "refused"}`, {
      detail: `${project.id}: ${found.user}`,
    });
    publishProject(project);
    return ok(requestResource(found));
  });
route("DELETE", "/projects/:id/role-requests/:rid", ({ params }) => {
  const project = projectOf(params.id!);
  const found = elevations.find((e) => e.id === params.rid && e.project === project.id);
  if (!found) throw new Problem(404, "There is no such request.");
  found.status = "withdrawn";
  found.expires = Date.now();
  publishProject(project);
  return none();
});

// ---------------------------------------------------------------- recovery, cutover, ownership, mail checks, costs
// (src/sudoo/web/v1/recovery.py, cutover.py, ownership.py, mail_checks.py, plan.py; projects/refresh_preview.py)

const DAY_S = 86400;
const nowS = () => Math.round(Date.now() / 1000);
const restoreTests = new Map<string, { at: number; ok: boolean; source: "local"; backup: string; checks: object }[]>();
const cutovers = new Map<string, Record<string, unknown>>();
const owners = new Map<string, string>();
const projectOwners = new Map<string, string>();
const CUTOVER_STEPS = () =>
  String(setting("cutover_checklist_steps") ?? "downtime,freeze,final_backup,verify,backout")
    .split(",")
    .filter(Boolean);

route("GET", "/instances/:name/restore-preview", ({ params, query }) => {
  needOn(params.name!, "instances.restore");
  const instance = instanceOf(params.name!);
  const file = query.get("file");
  const chosen = file
    ? backups.find((b) => b.file === file)
    : backups.filter((b) => b.instance === instance.name).sort((a, b) => b.created - a.created)[0];
  if (!chosen) throw new Problem(409, "This instance has no backup to restore.");
  const free = 120 * 1024 ** 3;
  const needed = Math.round(chosen.size * 3.2);
  return ok({
    backup: {
      file: chosen.file,
      created: chosen.created,
      kind: chosen.kind,
      instance: chosen.instance,
      archive_bytes: chosen.size,
      version: chosen.version,
      revision: chosen.revision ?? null,
      database_bytes: Math.round(chosen.size * 1.9),
      files_bytes: Math.round(chosen.size * 0.6),
      files: 1240,
      modules: null,
      module_count: 86,
    },
    current: {
      version: odooOf(instance).version,
      database_bytes: Math.round(chosen.size * 2),
      files_bytes: Math.round(chosen.size * 0.6),
      measured_at: nowS() - 1800,
      module_count: 88,
    },
    modules: { added: [], removed: ["website_sale_stock", "sale_loyalty"], same: 86 },
    preflight: {
      ok: needed <= free,
      reasons: [],
      needed_bytes: needed,
      free_disk_bytes: free,
      free_memory_bytes: 6 * 1024 ** 3,
      min_memory_bytes: Number(setting("restore_min_free_memory_mb") ?? 256) * 1024 ** 2,
      enforced: setting("restore_preflight") !== false,
    },
  });
});
route("GET", "/instances/:name/restore-tests", ({ params }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  const seeded = [
    { at: nowS() - 2 * DAY_S, ok: true, source: "local" as const, backup: "daily",
      checks: { database: "ok", login: "ok", modules: "ok" } },
  ]; // prettier-ignore
  const results = restoreTests.get(instance.name) ?? seeded;
  return ok({
    last_verified: results.find((r) => r.ok)?.at ?? null,
    last: results[0] ?? null,
    every_days: Number(setting("restore_test_every_days") ?? 0),
    results,
    production: instance.stage === "production",
  });
});
route("POST", "/instances/:name/restore-tests", ({ params }) => {
  needOn(params.name!, "instances.restore");
  const instance = instanceOf(params.name!);
  if (instance.stage !== "production")
    throw new Problem(409, "Restore tests are for production instances: their backups are the ones that must work.");
  const result = { at: nowS(), ok: true, source: "local" as const, backup: "latest",
    checks: { database: "ok", login: "ok", modules: "ok" } }; // prettier-ignore
  restoreTests.set(instance.name, [result, ...(restoreTests.get(instance.name) ?? [])].slice(0, 10));
  record(ME, "restore test started", { instance: instance.name });
  return ok({ started: true }, undefined, 202);
});
const cutoverView = (name: string) => {
  const saved = cutovers.get(name) ?? null;
  const ticked = (saved?.ticked ?? {}) as Record<string, boolean>;
  const missing = CUTOVER_STEPS().filter((step) => !ticked[step]);
  return {
    mode: String(setting("cutover_checklist") ?? "offer"),
    steps: CUTOVER_STEPS(),
    valid_hours: Number(setting("cutover_checklist_valid_hours") ?? 24),
    saved,
    missing,
  };
};
route("GET", "/instances/:name/cutover", ({ params }) => {
  needOn(params.name!, "instances.view");
  instanceOf(params.name!);
  return ok(cutoverView(params.name!));
});
route("PUT", "/instances/:name/cutover", ({ params, body }) => {
  needOn(params.name!, "instances.upgrade");
  const instance = instanceOf(params.name!);
  if (instance.stage !== "production") throw new Problem(409, "The cutover checklist is for production instances.");
  const operation = String(body.operation ?? "");
  if (!["upgrade", "move"].includes(operation)) throw new Problem(400, "The operation is upgrade or move.");
  const given = (body.ticked ?? {}) as Record<string, unknown>;
  const ticked = Object.fromEntries(CUTOVER_STEPS().map((step) => [step, given[step] === true]));
  const downtime = body.downtime_minutes == null ? null : Number(body.downtime_minutes);
  const complete = Object.values(ticked).every(Boolean) && (downtime != null || !CUTOVER_STEPS().includes("downtime"));
  cutovers.set(instance.name, {
    operation, ticked, downtime_minutes: downtime, notes: String(body.notes ?? "").slice(0, 1000),
    saved_by: ME, saved_at: nowS(), complete,
  }); // prettier-ignore
  record(ME, "cutover checklist saved", { instance: instance.name, detail: operation });
  return ok(cutoverView(instance.name));
});
const ownershipView = (instance: Instance) => {
  const owner = owners.get(instance.name) ?? instance.created_by ?? null;
  const ends = instance.expires_at ? new Date(instance.expires_at) : null;
  const mode = String(setting("instance_owner_change") ?? "owner_and_admins");
  const admin = can("projects.access");
  return {
    owner,
    created_by: instance.created_by,
    stage: instance.stage,
    expires_at: instance.expires_at,
    expires_text: ends ? ends.toISOString().slice(0, 16).replace("T", " ") : null,
    timezone: String(setting("timezone") ?? "UTC"),
    warning_days: Number(setting("expiry_warning_days") ?? 3),
    extend_max_days: Number(setting("expiry_extend_max_days") ?? 30),
    extend_max_count: Number(setting("expiry_extend_max_count") ?? 3),
    may_change_owner:
      instance.stage !== "production" && mode !== "off" && (admin || (mode === "owner_and_admins" && owner === ME)),
  };
};
route("GET", "/instances/:name/ownership", ({ params }) => {
  needOn(params.name!, "instances.view");
  return ok(ownershipView(instanceOf(params.name!)));
});
route("PUT", "/instances/:name/owner", ({ params, body }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  if (instance.stage === "production")
    throw new Problem(409, "A production instance has no owner to change: it belongs to its project.");
  if (!ownershipView(instance).may_change_owner)
    throw new Problem(403, "You may not change the owner of this instance (INSTANCE_OWNER_CHANGE).");
  const owner = String(body.owner ?? "").trim();
  if (!users.some((u) => u.name === owner)) throw new Problem(404, "There is no such account.");
  owners.set(instance.name, owner);
  record(ME, "instance owner changed", { instance: instance.name, detail: owner });
  return ok(ownershipView(instance));
});
route("GET", "/instances/:name/responsibility", ({ params }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  const owner = owners.get(instance.name) ?? instance.created_by ?? null;
  const email = String(setting("support_bundle_email") ?? "");
  return ok({
    owner,
    owner_name: owner,
    project: instance.project?.name ?? null,
    project_admins: instance.project ? ["Sara Haddad", "Omar Nasser"] : [],
    support_contact: String(setting("support_contact") ?? "") || "mailto:support@example.com",
    bundle: {
      available: !!email && can("instances.logs"),
      recipient: email || null,
      parts: ["versions", "changes", "logs"],
    },
  });
});
const bundleParts = (body: Record<string, unknown>) => {
  const parts = Array.isArray(body.parts) ? body.parts.map(String) : [];
  if (!parts.length || parts.some((p) => !["versions", "changes", "logs"].includes(p)))
    throw new Problem(400, "Choose what the bundle includes: one or more of versions, changes, logs.");
  return parts;
};
route("POST", "/instances/:name/support-bundle/preview", ({ params, body }) => {
  needOn(params.name!, "instances.logs");
  const instance = instanceOf(params.name!);
  const texts: Record<string, string> = {
    versions: `Instance: ${instance.name}\nStage: ${instance.stage}\nOdoo: ${odooOf(instance).version} ${odooOf(instance).edition}`,
    changes: `${new Date().toISOString().slice(0, 16)} ${ME}: instance restarted`,
    logs: "2026-12-15 09:12:01,204 7 INFO acme odoo.modules.loading: Modules loaded.",
  };
  const parts = bundleParts(body);
  return ok({ parts: Object.fromEntries(parts.map((p) => [p, texts[p]])), recipient: setting("support_bundle_email") });
});
route("POST", "/instances/:name/support-bundle", ({ params, body }) => {
  needOn(params.name!, "instances.logs");
  const instance = instanceOf(params.name!);
  if (!setting("support_bundle_email"))
    throw new Problem(409, "No support address is set on this panel (SUPPORT_BUNDLE_EMAIL).");
  const parts = bundleParts(body);
  if (body.confirm !== true)
    throw new Problem(400, 'Check what the bundle includes, then confirm it ("confirm": true).');
  record(ME, "support bundle sent", { instance: instance.name, detail: parts.join(", ") });
  return ok({ sent: true, recipient: setting("support_bundle_email"), parts });
});
route("GET", "/instances/:name/inbound-mail", ({ params }) => {
  needOn(params.name!, "instances.view");
  const instance = instanceOf(params.name!);
  const reason = !setting("mail_inbound_test")
    ? "Inbound mail testing is switched off on this panel (MAIL_INBOUND_TEST)."
    : instance.stage === "production"
      ? "Test e-mails are for staging and development instances, never production."
      : null;
  const domain = String(setting("mail_inbound_domain") ?? "");
  return ok({ enabled: !reason, reason, address: !reason && domain ? `${instance.name}@${domain}` : null });
});
route("POST", "/instances/:name/inbound-mail", ({ params, body }) => {
  needOn(params.name!, "instances.operate");
  const instance = instanceOf(params.name!);
  if (!setting("mail_inbound_test") || instance.stage === "production")
    throw new Problem(409, "Test e-mails are for staging and development instances, while MAIL_INBOUND_TEST is on.");
  if (!/^[a-zA-Z0-9][a-zA-Z0-9._+-]{0,63}$/.test(String(body.alias ?? "")))
    throw new Problem(400, "The alias is the part before @ (letters, digits, dots, dashes), for example support.");
  record(ME, "test e-mail delivered into an instance", { instance: instance.name, detail: `to alias ${body.alias}` });
  return ok({ started: true }, undefined, 202);
});
route("GET", "/instances/:name/mail-status", ({ params }) => {
  needOn(params.name!, "instances.logs");
  const instance = instanceOf(params.name!);
  if (instance.stage !== "production" || setting("mail_status_production") === false) return ok({ enabled: false });
  return ok({
    enabled: true,
    days: Number(setting("mail_status_days") ?? 7),
    daily_limit: Number(setting("mail_daily_limit") ?? 0) || null,
    measured: true,
    sent: 1284,
    failed: 3,
    queued: 0,
    sent_today: 162,
    last_error: { at: nowS() - 5 * 3600, text: "550 5.1.1 (address): mailbox unavailable" },
  });
});
route("GET", "/projects/:id/staging-refresh/preview", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  const production = productionInstance(project);
  return ok(
    promotion.stagingBranches(project).map((branch) => ({
      branch: branch.name,
      source: production?.name ?? null,
      source_branch: production?.git.branch ?? null,
      targets: branch.instances.map((name) => ({ name, problem: null })),
      production_backup_at: null,
      replaced: [],
      kept: [],
      neutralised: [],
      lost: "",
      promote: "",
      refresh: "",
    })),
  );
});
const ownerView = (project: DemoProject) => {
  const owner = projectOwners.get(project.id) ?? ME;
  return {
    owner,
    may_transfer: setting("project_transfer") !== false && (owner === ME || can("projects.access")),
    transfer: setting("project_transfer") !== false,
    handoff_export: setting("project_handoff_export") !== false,
  };
};
route("GET", "/projects/:id/owner", ({ params }) => {
  const project = projectOf(params.id!);
  needInProject(project, "instances.view");
  return ok(ownerView(project));
});
route("PUT", "/projects/:id/owner", ({ params, body }) => {
  const project = projectOf(params.id!);
  if (!ownerView(project).may_transfer)
    throw new Problem(403, "Only the project's owner or someone who manages its access may hand it over.");
  if (body.confirm !== project.name) throw new Problem(400, "Type the project's name to confirm the handover.");
  const owner = String(body.owner ?? "").trim();
  if (!users.some((u) => u.name === owner)) throw new Problem(404, "There is no such account.");
  projectOwners.set(project.id, owner);
  record(ME, "project handed over", { detail: `${project.id}: ${owner}` });
  return ok(ownerView(project));
});
route("GET", "/plan/readiness", () => {
  need("settings.manage");
  const ends = Date.now() + 9 * DAY_S * 1000;
  const notice = Number(setting("plan_end_notice_days") ?? 14);
  return ok({
    plan: "business",
    trial: false,
    ends_at: new Date(ends).toISOString(),
    days_left: 9,
    ended: false,
    notice: 9 < notice,
    notice_days: notice,
    stops: [
      { kind: "feature", feature: "custom_domains" },
      { kind: "feature", feature: "offsite_backups" },
      { kind: "production_branches", over: 2, allowed: 1 },
    ],
    export: { enabled: setting("full_export") !== false },
  });
});
route("GET", "/server/costs", () => {
  need("settings.manage");
  const cost = Number(setting("server_monthly_cost") ?? 0);
  if (cost <= 0) return ok({ enabled: false });
  const counts = new Map<string, { name: string | null; n: number }>();
  for (const instance of instances.values()) {
    const key = instance.project?.id ?? "";
    const row = counts.get(key) ?? { name: instance.project?.name ?? null, n: 0 };
    row.n += 1;
    counts.set(key, row);
  }
  const total = [...counts.values()].reduce((sum, row) => sum + row.n, 0);
  const each = Number(setting("cost_per_environment") ?? 0);
  return ok({
    enabled: true,
    currency: String(setting("cost_currency") ?? "USD"),
    monthly_cost: cost,
    instances: total,
    per_instance: total ? Math.round((cost / total) * 100) / 100 : null,
    projects: [...counts.entries()]
      .sort((a, b) => b[1].n - a[1].n)
      .map(([id, row]) => ({
        project: id || null,
        name: row.name,
        instances: row.n,
        monthly_cost: Math.round(((cost * row.n) / total) * 100) / 100,
      })),
    comparison:
      each > 0 ? { per_environment: each, monthly_elsewhere: each * total, difference: each * total - cost } : null,
  });
});
