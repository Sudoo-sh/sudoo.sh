// The documents of /api/v1, as docs/PANEL_API.md describes them. Times are ISO 8601 strings in UTC.

import type { Colours, ShowingColours } from "@/lib/colours";
import type { Effect } from "@/visual-effects/types";

export type Role = "super_admin" | "admin" | "maintainer" | "developer" | "viewer" | "member" | "client";
export type Permission =
  | "instances.view"
  | "instances.logs"
  | "instances.update"
  | "instances.operate"
  | "instances.extend_unlimited"
  | "instances.create"
  | "projects.manage"
  | "projects.branding"
  | "projects.access"
  | "teams.manage"
  | "products.manage"
  | "products.sell"
  | "starter_data.manage"
  | "instances.restore"
  | "instances.upgrade"
  | "instances.delete"
  | "instances.credentials"
  | "instances.connect"
  | "deploys.force"
  | "instances.resources"
  | "projects.resources"
  | "branches.create"
  | "caught_mail.view"
  | "caught_mail.manage"
  | "instances.mail_switch"
  | "backups.manage"
  | "domains.manage"
  | "github.manage"
  | "accounts.manage"
  | "tokens.manage"
  | "audit.view"
  | "plugins.view"
  | "settings.manage"
  | "updates.manage"
  | "mail.manage"
  | "offsite.configure"
  | "offsite.restore"
  | "offsite.delete"
  | "instances.shell"
  | "instances.database_shell"
  | "instances.profile"
  | "shells.supervise"
  | "capacity.manage"
  | "servers.manage"
  | "instances.move"
  | "support_access.manage"
  | "clients.manage"
  | "maintenance.manage"
  | "orders.manage"
  | "demos.manage"
  | "subscriptions.manage"
  | "suggestions.manage"
  | "ui.customise";

export interface Profile {
  /** the person's profile picture (src/sudoo/account_pictures.py): its address, or null for the initials */
  picture_url?: string | null;
  first_name: string | null;
  last_name: string | null;
  email: string | null;
  phone: string | null;
}
/** "creating": its creation is queued or running (GET answers before its files exist, with the job as current_job) */
/** "unreachable": an instance of another server whose agent is offline (several servers) */
export type InstanceStatus =
  "creating" | "online" | "starting" | "busy" | "paused" | "switched_off" | "stopped" | "unknown" | "unreachable";
export type JobStatus = "queued" | "running" | "success" | "failed";

export interface Envelope<T> {
  data: T;
  meta?: { total?: number; count?: number; limit?: number; offset?: number; [key: string]: unknown };
}

export interface ToursState {
  seen: string[];
  tips: boolean;
  enabled: boolean;
}

export interface SearchHistorySettings {
  enabled: boolean;
  default: boolean;
}

export interface Session extends Profile {
  user: string;
  display_name: string;
  role: Role;
  role_label: string;
  permissions: Permission[];
  csrf_token: string;
  restricted: "password" | "second_factor" | null;
  must_set_up_second_factor: boolean;
  /** SUPER_ADMIN_REQUIRES_AUTHENTICATOR: the second factor to set up is the authenticator app */
  must_set_up_authenticator?: boolean;
  /** the account uses the authenticator app but has no recovery codes: it is asked to make them */
  recovery_codes_needed: boolean;
  brand_color: string;
  /** PANEL_TEXT_SELECTION: false (the default): the page text of the web app cannot be selected, except where copying is needed */
  text_selection: boolean;
  /** PANEL_CONTEXT_MENU: a right click on a row opens its actions; false: always the browser's own menu */
  context_menu: boolean;
  /** PANEL_EFFECTS: the web app's extra effects (missing from older panels: on) */
  effects?: { on: boolean };
  /** the visual effect that shows on the panel now (docs/PLUGINS.md section 10), and whether people who never chose
   *  see it (VISUAL_EFFECTS_DEFAULT); null for clients, missing from older panels */
  visual_effects?: {
    /** `play`: the effect's snow can be played with, and VISUAL_EFFECTS_PLAY allows it; missing from older panels */
    showing: { id: string; revision: string; play?: boolean } | null;
    default: boolean;
  } | null;
  /** the colour plugin that shows now (docs/PLUGINS.md section 11), and whether people who never chose see it
   *  (COLOUR_PLUGINS_DEFAULT); null for clients, missing from older panels */
  colours?: { showing: ShowingColours | null; default: boolean } | null;
  /** ACCOUNT_PICTURES: this person may set a profile picture (the "Change picture" item of the account menu) */
  account_pictures?: boolean;
  /** ODOO_ENABLED: whether new instances can be made with Odoo, and whether what is only for Odoo has a use here (it is
   *  offered, or something of it exists); missing from older panels: both */
  odoo?: { offered: boolean; shown: boolean };
  /** whether a new project can be made here of a repository that holds one app (AppProject.tsx) */
  app_projects?: boolean;
  /** the web app's language: the account's own choice, or the server's DEFAULT_LANGUAGE */
  language: "en" | "ar";
  /** the guided tours: the ones this person has seen, whether they want tips, and the panel's switch (TOURS_ENABLED) */
  tours: ToursState;
  /** Search's history: the panel's switch (SEARCH_HISTORY_ENABLED) and the default for people who never chose
   *  (SEARCH_HISTORY_DEFAULT); missing from older panels: both on */
  search_history?: SearchHistorySettings;
  /** a super admin must accept the Sudoo.sh Licence Agreement before anything else (/licence) */
  licence_required: boolean;
  /** the address this session belongs to: the panel's, or the client portal's (PORTAL_DOMAIN) */
  address?: "panel" | "portal";
  /** what the project lists show (PROJECT_PINS, PROJECT_TAGS_MAX, PROJECT_CARD_PEOPLE, PROJECT_HEALTH_DOT,
   *  PROJECT_QUICK_ACTIONS); missing from older panels: everything on */
  project_list?: ProjectListSettings;
  /** CONFIRM_BY_TYPING: deleting, upgrading and restoring over an instance ask for its name, typed (missing: on) */
  confirm_by_typing?: boolean;
  /** CONFIRM_BY_TYPING_ACTIONS: which actions ask for it (delete, upgrade, restore, rollback, rebuild, import) */
  confirm_by_typing_actions?: string[];
  /** CONFIRM_PRODUCTION_RESTART: restarting a production instance asks first (missing: on) */
  confirm_production_restart?: boolean;
  /** RESTORE_TO_NEW_INSTANCE: "Restore to a new instance" is offered next to Restore (missing: off) */
  restore_to_new_instance?: boolean;
}

export type LicenceUse = "personal" | "company" | "service_provider";

/** The licence agreement this release bundles (GET /licence/text). */
export interface LicenceText {
  version: string;
  effective: string;
  sha256: string;
  url: string;
  version_url: string;
  statements: { accept: string; company: string };
  summary_html: string;
  summary_ar_html: string;
  html: string;
}

/** What the web app sends to accept it (POST /licence/acceptances, or "licence" in POST /setup). */
export interface LicenceAcceptance {
  accepted: true;
  version: string;
  sha256: string;
  use: LicenceUse;
  on_behalf: boolean;
  language: "en" | "ar";
}

export interface LicenceRecord {
  id?: string;
  version: string;
  sha256: string;
  accepted_at: string;
  user: string;
  user_name?: string;
  user_email?: string;
  use?: LicenceUse;
  on_behalf?: boolean;
  surface: "panel_setup" | "panel" | "installer";
  ip?: string;
  user_agent?: string;
  host?: string;
  via?: string;
  installer_version?: string;
  synced_at?: string | null;
}

/** GET /licence: what is required and who accepted; `history` for those who manage settings. */
export interface LicenceStatus {
  bundled_version: string;
  required_version: string;
  pending: boolean;
  update_needed: boolean;
  accepted: LicenceRecord | null;
  history?: LicenceRecord[];
}

export interface RoleInfo {
  name: Role;
  label: string;
  description: string;
  permissions: Permission[];
}

export interface SecondFactorChallenge {
  methods: { name: string; label: string }[];
  sent_to?: string;
  /** seconds this sign-in still has (SIGN_IN_PENDING_SECONDS); absent from an older panel */
  expires_in?: number;
}

/** The ways to sign in: password, a code by e-mail (no password), GitHub (auth/methods.py) */
export type SignInMethod = "password" | "email_code" | "github";

/** GET /session/options: which ways the sign-in page offers; `passkey`: sign in with a passkey (only in that answer) */
export type SignInOptions = Record<SignInMethod, boolean> & { passkey?: boolean };

/** One of the account's passkeys (GET /account/passkeys): never the key itself */
export interface Passkey {
  id: string;
  name: string;
  created_at: string | null;
  last_used_at: string | null;
  /** kept by a password manager or the device's account, so it is on the person's other devices too */
  synced: boolean;
  transports: string[];
}

/** The account's passkeys in short: how many, the most it may have, whether new ones may be added (PASSKEYS) and
 *  whether the panel can use passkeys at all (it has a public address) */
export interface PasskeyStatus {
  count: number;
  max: number;
  registration_open: boolean;
  available: boolean;
}

/** The options of a passkey ceremony, and the token that names it on the server (works once, for a few minutes) */
export interface PasskeyCeremony {
  ceremony: string;
  options: Record<string, unknown>;
}

/** The GitHub account linked to a panel account (only its id, login and verified address are kept) */
export interface GitHubLink {
  id: number;
  login: string;
  email: string | null;
  linked_at: string | null;
}

/** How an account signs in: its methods (an administrator's choice, or the server's default) and which work now */
export interface SignInMethods {
  methods: SignInMethod[];
  own_choice: boolean;
  usable: SignInMethod[];
  offered: SignInOptions;
  github: GitHubLink | null;
  github_login: string | null;
}

export interface JobRef {
  id: string;
  action: string;
  status: JobStatus;
  progress_percent: number | null;
  /** how many steps the job announced it takes; missing from older panels and for jobs that do not know */
  expected_steps?: number | null;
}

/** One step of a job. While it runs, `progress` says how far it is in plain words ("Downloading Odoo 19.0: 2 of 5
 * parts"), with a percentage when known. A job's technical log is never sent: it stays in the server's log. */
export interface JobStep {
  title: string;
  status: "running" | "done" | "failed";
  /** missing from panels older than this web app */
  started_at?: string | null;
  progress?: string | null;
  progress_percent?: number | null;
}

/** Why a job or a build failed (core/failure.py): the step, the plain reason, and only the lines that explain it */
export interface Failure {
  step: string | null;
  reason: string;
  kind: "repository" | "git" | "requirements" | "tests" | "odoo" | "other";
  /** cleaned lines (no server paths, addresses or secrets), at most 60; empty when nothing explains it */
  details: string[];
  /** for kind "repository": the repository the panel could not read (owner/name) */
  repository: string | null;
  /** the last lines of the failed step the job kept (FAILURE_LOG_LINES), secrets hidden, newest last; empty for
   *  people who may not read the branch's logs and for older entries */
  lines?: string[];
  /** the cause the panel recognised (core/failure_rules.py); missing for older entries and when nothing matched */
  rule?: FailureRule;
  /** a submodule the panel did not download (repos/submodule_guard.py), so the reason can be said in the reader's
   *  language with a way to the fix */
  submodule?: SubmoduleFailure;
  /** code that could not be built (core/build_reasons.py): what was missing and what is in use now */
  build?: BuildFailure;
  /** the page that solves it (a check before a build or a creation): a panel path or an outside page */
  fix?: { url: string; label: string };
  /** the original technical reason, only for administrators with ERRORS_TECHNICAL_DETAILS on */
  technical?: string;
}

/** The code access check before an instance is created (GET /repositories/access-check, repos/access_check.py) */
export interface AccessCheck {
  /** CREATE_ACCESS_CHECK: false when the forms do not check */
  enabled: boolean;
  ok: boolean;
  problems: AccessProblem[];
  checked_at: number | null;
}

export interface AccessProblem {
  code: "access" | "branch" | "submodule" | "submodule_access" | "pinned";
  /** plain words, without tool names */
  message: string;
  /** what to do */
  hint: string;
  fix?: { url: string; label: string };
  /** the original technical reason, only for administrators with ERRORS_TECHNICAL_DETAILS on */
  technical?: string;
  repository?: string;
  branch?: string;
  path?: string;
}

/** Why code could not be built: the words are in i18n/build-reasons.ts, by code */
export interface BuildFailure {
  /** "version": the instance has the version from before; "nothing": no instance was created */
  kept: "version" | "nothing" | null;
  /** each with the values its sentences name (app, package, branch, ...) */
  reasons: ({ code: string } & Record<string, string>)[];
}

/** Why a submodule was not downloaded */
export interface SubmoduleFailure {
  code: "other_project" | "private_address" | "host_not_found" | "bad_address" | "too_deep";
  /** its folder in the repository */
  path: string | null;
  /** its address, without a user or password */
  address: string | null;
  /** owner/name, for other_project */
  repository: string | null;
  host: string | null;
  /** the project whose repository it is (other_project) */
  project: { id: string; name: string } | null;
  /** the project whose code it is (where it can be allowed), or null */
  home: string | null;
}

/** A recognised cause of a failure: its id (the Arabic text is keyed by it), the English text and what the log named */
export interface FailureRule {
  id: string;
  title: string;
  explanation: string;
  fix: string;
  /** what the rule found in the log, already cleaned: module, file, line, package, port */
  captured: Partial<Record<"module" | "file" | "line" | "package" | "port" | "branch", string>>;
  /** 1-based line of the shown error details where the match is (the details only, never the technical log) */
  excerpt_line?: number;
}

export type HealthColour = "green" | "amber" | "red" | "grey";
export type HealthSignalKey =
  | "backups"
  | "restore_test"
  | "code_checks"
  | "errors"
  | "response_time"
  | "growth"
  | "certificate"
  | "odoo_version"
  | "updates"
  | "scheduled_actions";
export interface HealthSignal {
  key: HealthSignalKey;
  /** 0-100, or null when it could not be measured (left out of the score) */
  score: number | null;
  value: string | number | boolean | null;
  weight: number;
  action: HealthSignalKey;
}
export interface HealthFix extends HealthSignal {
  branch: string;
  instance: string;
}
/** GET /projects/<id>/health */
export interface ProjectHealth {
  score: number | null;
  colour: HealthColour;
  coverage: number;
  branches: {
    branch: string;
    instance: string;
    score: number | null;
    colour: HealthColour;
    coverage: number;
    signals: HealthSignal[];
  }[];
  fixes: HealthFix[];
  history: { at: string; score: number | null }[];
  /** of the signals the project's application can have */
  weights: Partial<Record<HealthSignalKey, number>>;
  thresholds: { green: number; amber: number };
}

/** An upgrade rehearsal of an instance (upgrades/rehearsal.py), as GET /instances/<name>/upgrade/rehearsals lists it */
export interface UpgradeRehearsal {
  id: string;
  source: string;
  target: string;
  method: UpgradeMethod;
  /** the temporary instance, and whether it still exists (deleted after UPGRADE_REHEARSAL_KEEP_DAYS) */
  instance: string | null;
  instance_exists: boolean;
  state: "running" | "done" | "failed";
  by: string | null;
  job: string | null;
  started_at: string | null;
  finished_at: string | null;
  verdict: "ready" | "problems" | "failed" | null;
  counts: { checked: number; ok: number; failed: number; missing: number; not_ported: number } | null;
  keep_days: number;
}

/** The ready change for a failed build with a known, fixable cause (projects/build_fixes.py) */
export interface BuildFix {
  id: "missing_dependency" | "version_prefix" | "missing_data_file" | "xml_syntax" | "python_requirement";
  title: string;
  explanation: string;
  captured: Record<string, string>;
  files: { path: string; before: string; after: string; diff: string }[];
  /** every file's diff, as git apply reads it */
  patch: string;
}

/** GET /projects/<id>/builds/<build>/fix */
export interface BuildFixOffer {
  fix: BuildFix | null;
  /** why there is no fix: the setting is off, the build did not fail, its code is gone, nothing certain */
  reason: "off" | "not_failed" | "code_gone" | "none" | null;
  pull_requests: { enabled: boolean; allowed: boolean; missing: string[] };
  pull: { number: number; url: string; branch: string } | null;
}

/** An instance's job in progress: the reference with its steps so far */
export interface CurrentJob extends JobRef {
  steps: JobStep[];
  /** a seamless update's phases (missing from older panels) */
  switch?: SwitchRecord | null;
}

export interface Job extends JobRef {
  instance: string;
  kind: string;
  requested_by: string;
  started_at: string | null;
  finished_at: string | null;
  steps: JobStep[];
  notes: { text: string; level: "info" | "warning" }[];
  error: string | null;
  /** when it failed (missing from panels older than this web app) */
  failure?: Failure | null;
  /** a seamless update's phases (instances/seamless.py); null for other jobs, missing from older panels */
  switch?: SwitchRecord | null;
}

/** The phases of a seamless update, in order */
export const SWITCH_PHASES = ["preparing", "checking", "switching", "finishing", "done"] as const;
/** The phases of an upgrade applied with a hold (instances/seamless_upgrade.py), in order */
export const UPGRADE_PHASES = ["preparing", "rehearsing", "approval", "holding", "upgrading", "done"] as const;
export type SwitchPhase = (typeof SWITCH_PHASES)[number] | (typeof UPGRADE_PHASES)[number];
export type SwitchPhaseStatus = "pending" | "running" | "done" | "failed" | "skipped" | "waiting";

/** How an update's new code was switched in (instances/seamless.py): seamless (the relay, no restart page), an
 *  upgrade rehearsed and applied with a hold (rehearse_then_hold), or a restart, with why it was not seamless */
export interface SwitchRecord {
  mode: "seamless" | "rehearse_then_hold" | "restart";
  phase: SwitchPhase | null;
  phases: { id: SwitchPhase; status: SwitchPhaseStatus; started_at: string | null; finished_at: string | null }[];
  /** an upgrade: how long visitors were held */
  downtime_seconds: number | null;
  fallback_reason: string | null;
  /** an upgrade: how long its rehearsal took (missing from older panels) */
  estimate_seconds?: number | null;
}

/** The upgrade rehearsed and waiting for Apply now or Apply at */
export interface PendingUpgrade {
  target: string;
  previous: string;
  modules: string[];
  estimate_seconds: number;
  estimate_minutes: number;
  rehearsed_at: number | null;
  /** Unix time of Apply at; null: not scheduled */
  apply_at: number | null;
  scheduled_by: string | null;
  job: string | null;
}

/** GET /instances/<name>/deploy */
export interface InstanceDeploy {
  mode: "seamless" | "restart";
  mode_source: "branch" | "project" | "server";
  engine_supports: boolean;
  deploy: {
    phase: string | null;
    serving: "normal" | "candidate" | null;
    target: string | null;
    previous: string | null;
    started_at: number | null;
    job: string | null;
    switch: SwitchRecord | null;
    kind?: "relay" | "upgrade";
    hold?: { since: number; seconds: number; minutes: number } | null;
  } | null;
  previous_code: { commit: string; kept_until: number; rollback_possible: boolean } | null;
  /** updates that upgrade modules (missing from older panels) */
  upgrade_mode?: "rehearse_then_hold" | "restart";
  upgrade_mode_source?: "branch" | "project" | "server";
  long_upgrade_action?: "ask" | "proceed";
  long_upgrade_action_source?: "branch" | "project" | "server";
  pending_upgrade?: PendingUpgrade | null;
  /** the update waiting in the deploy queue (missing from older panels) */
  queue?: QueuedDeploy | null;
}

/** Why an update waits in the deploy queue (instances/deploy_queue.py) */
export type QueueReason =
  "room" | "parallel" | "turn" | "busy" | "window" | "locked" | "settling" | "limit" | "memory" | "disk";

/** An update waiting in the deploy queue: GET /deploy-queue, and `queue` of GET /instances/<name>/deploy */
export interface QueuedDeploy {
  id: string;
  kind: "deploy";
  instance: string;
  stage: Stage;
  user: string;
  /** 1 first */
  position: number | null;
  created_at: number;
  since: string;
  updated_at: string | null;
  reason: QueueReason;
  needed_bytes: number | null;
  /** null before the server's first measurement */
  free_bytes: number | null;
  /** pushes (or requests) it coalesced */
  pushes: number;
  /** settling: when the update starts unless another push arrives */
  settles_at?: string | null;
  when_full: "wait" | "wait_then_restart" | "restart";
  when_full_source: "branch" | "project" | "server";
  /** false: its code is prepared on this server first, so "Update now with a restart" is not offered (missing from
   *  older panels) */
  can_restart?: boolean;
  /** wait_then_restart: when it falls back to a restart */
  restart_at: string | null;
  restart_now: boolean;
  status: string;
}

export interface Usage {
  cpu_percent: number;
  memory_bytes: number;
  memory_limit_bytes?: number;
  memory_percent?: number | null;
  requests_per_minute?: number;
  error_rate_percent?: number | null;
  response_ms_avg?: number | null;
  response_ms_p95?: number | null;
  uptime_seconds?: number | null;
  disk_bytes?: number | null;
}

/** The limits an admin can set per stage and per instance (instances/resources.py); 0 is "not set". */
export const RESOURCE_KNOBS = [
  "odoo_workers",
  "odoo_cron_threads",
  "odoo_limit_request",
  "odoo_limit_memory_soft_mb",
  "odoo_limit_memory_hard_mb",
  "odoo_limit_time_cpu",
  "odoo_limit_time_real",
  "odoo_memory_limit",
  "odoo_cpu_limit",
  "db_memory_limit",
  "db_cpu_limit",
  "odoo_limit_time_real_cron",
  "db_max_connections",
] as const;
export type ResourceKnob = (typeof RESOURCE_KNOBS)[number];
export type ResourceLimits = Record<ResourceKnob, number | string>;

/** GET /instances/<name>/resources: priority under load, the limits that apply and where they come from. */
export interface InstanceResources {
  stage: Stage;
  priority: {
    rank: 1 | 2 | 3;
    cpu_weight: number;
    oom_score_adj: number;
    memory_reservation: string;
    db_memory_reservation: string;
  };
  limits: ResourceLimits;
  own: Partial<ResourceLimits>;
  stage_defaults: ResourceLimits;
  odoo_defaults: Partial<Record<ResourceKnob, number>>;
  unlimited: boolean;
  /** the containers run with older values until the instance restarts */
  pending: boolean;
  warnings: { code: string; text: string; values: Record<string, number> }[];
  server: ResourceServer;
  /** the values of the project (for the instance's stage) and of its branch; what applies without the instance's own */
  project?: Partial<ResourceLimits>;
  branch?: Partial<ResourceLimits>;
  inherited?: Partial<ResourceLimits>;
  sources?: Record<ResourceKnob, ResourceLayer>;
  /** container limits computed from the workers (none set) */
  computed?: ResourceKnob[];
  maxima?: ResourceLimits;
  storage?: StorageUse;
  /** a suggestion for the workers and limits: never applied by the panel, only copied into the fields by an admin */
  suggestion?: ResourceSuggestion;
  /** what the limits could be, from the measured peaks; null while it is off or for people who may not change
   *  resources (missing from older panels) */
  right_size?: RightSize | null;
  /** RESOURCE_SIZES: named sizes, a shortcut to the Odoo cores and memory fields (missing from older panels) */
  sizes?: { name: string; cpu: number; memory: string }[];
}

/** Right-size advice (instances/right_size.py): never applied by the panel. */
export interface RightSize {
  advice: {
    knob: "odoo_memory_limit" | "odoo_cpu_limit" | "db_memory_limit" | "db_cpu_limit";
    direction: "lower" | "raise";
    /** bytes, or cores */
    limit: number;
    peak: number;
    /** as the form takes it: "2g", 1.5 */
    value: string | number;
  }[];
  /** why there is no advice */
  reason:
    | "collecting"
    | "sleeps"
    | "no_change"
    | "no_more"
    | "no_limit"
    | "pending"
    | "not_running"
    | "unfinished_copy"
    | "not_adjustable"
    | "not_measured"
    | null;
  /** measured with the limits of now, and needed before anything is advised */
  days: number;
  needed_days: number;
  /** while collecting: the Unix time from which there can be advice */
  advice_from: number | null;
  margin_percent: number;
  /** why the server cannot hold the advised values */
  refusal: string | null;
}

export interface ResourceSuggestion {
  suggestion: Partial<Record<ResourceKnob, number>> | null;
  /** what applying it would warn about (the page's warnings, for the suggested values) */
  warnings?: { code: string; text: string; values: Record<string, number> }[];
  /** why there is none */
  reason?: "no_measurement" | "measurement_too_old" | "room_too_small";
  inputs: {
    cores: number;
    total_bytes: number;
    reserve_bytes: number;
    panel_bytes: number;
    others_reserved_bytes: number;
    fixed_bytes: number;
    room_bytes: number;
    measurement_age_seconds: number | null;
    max_age_seconds: number;
  };
}

/** Where a resource value comes from: the stage's default, the project, the branch, the instance itself. */
export type ResourceLayer = "stage" | "project" | "branch" | "instance" | "own";

export interface ResourceServer {
  cores: number;
  memory_bytes: number | null;
  usable_bytes: number | null;
  reserved_bytes: number;
}

/** An instance's database and files (instances/disk_use.py) against the soft quota of its stage. */
export interface StorageUse {
  database_bytes: number | null;
  files_bytes: number | null;
  total_bytes: number | null;
  measured_at: number | null;
  quota_bytes: number | null;
  percent: number | null;
  level: "none" | "ok" | "warning" | "over";
}

/** One stage of a project's resources, or a branch's: its own values, what it inherits and what applies. */
export interface ResourceLayerView {
  own: Partial<ResourceLimits>;
  inherited: Partial<ResourceLimits>;
  applies: ResourceLimits;
  computed: ResourceKnob[];
  sources: Record<ResourceKnob, ResourceLayer>;
}

export interface ResourceInstance {
  name: string;
  branch: string;
  stage: Stage;
  limits: ResourceLimits;
  pending: boolean;
  storage: StorageUse;
}

/** What a change would reserve on the server (PUT ... "preview": true). */
export interface ResourcePlan {
  before_bytes: number;
  after_bytes: number;
  usable_bytes: number | null;
  refusal: string | null;
}

/** GET /projects/<id>/resources */
export interface ProjectResources {
  project: string;
  stages: Record<Stage, ResourceLayerView & { quota_bytes: number | null }>;
  maxima: ResourceLimits;
  odoo_defaults: Partial<Record<ResourceKnob, number>>;
  instances: ResourceInstance[];
  storage: {
    instances: Record<string, StorageUse & { stage: Stage }>;
    by_stage: Record<Stage, number>;
    total_bytes: number;
  };
  server: ResourceServer;
  changed: { by: string; at: number } | null;
}

/** GET /projects/<id>/branches/<branch>/resources */
export interface BranchResources extends ResourceLayerView {
  project: string;
  branch: string;
  stage: Stage;
  maxima: ResourceLimits;
  odoo_defaults: Partial<Record<ResourceKnob, number>>;
  instances: ResourceInstance[];
  quota_bytes: number | null;
  server: ResourceServer;
  changed: { by: string; at: number } | null;
}

/** PUT answer: the resources, what was started, and the instances that apply them at their next start. */
export interface ResourcesChange {
  plan: ResourcePlan;
  jobs: Job[];
  waiting: string[];
}

/** production: never paused or deleted automatically, backed up every day, updated safely; staging and development:
 *  the panel's own rules (instances/stages.py) */
export type Stage = "production" | "staging" | "development";

/** The server an instance runs on: "main" (where the panel runs), or another server with several servers. */
export interface ServerReference {
  id: string;
  name: string;
  region: string;
  online: boolean;
}

/** A server a new instance may go to (GET /instance-plan "servers"; the main one first). */
export interface ServerChoice {
  id: string;
  name: string;
  region: string;
}

/** An instance's name under Sudoo.sh's domain (managed subdomains, every plan): its address once served. */
export interface ManagedName {
  hostname: string;
  /** waiting_dns, issuing, active, renewing, failed, expiring (as custom domains) */
  status: string;
  reason: string | null;
  serving: boolean;
  url: string | null;
}

/** GET /settings/tunnel-switch: the guided switch from the quick tunnel to your own domain (never the token). */
export interface TunnelSwitch {
  step: "idle" | "started" | "confirmed";
  exposure: string;
  token_set: boolean;
  token_problem: string | null;
  domain: string | null;
  domain_ok: boolean;
  panel: { current_address: string | null; new_address: string | null };
  instances: { name: string; current_address: string | null; new_address: string | null }[];
  old_connectors: string[];
  connector_running: boolean;
  can_start: boolean;
  can_confirm: boolean;
  can_cancel: boolean;
}

/** GET /server/managed-subdomains */
export interface ManagedSubdomains {
  setting: boolean;
  linked: boolean;
  enabled: boolean;
  active: boolean;
  base_domain: string | null;
  company: string | null;
  limit: number | null;
  used: number | null;
  held: number;
  checked_at: number | null;
  error: string | null;
  pending_release: string[];
  addresses: { public_ipv4?: string; public_ipv6?: string };
  custom_domains: string;
}

/** Where an instance's Odoo and PostgreSQL run (src/sudoo/engines/) */
export type Engine = "docker" | "kubernetes";

/** A node of the Kubernetes engine's cluster (GET /kubernetes) */
export interface KubernetesNode {
  name: string;
  roles: string[];
  ready: boolean;
  schedulable: boolean;
  version: string;
  address: string;
  cpu: number;
  memory_bytes: number;
  cpu_used: number | null;
  memory_used_bytes: number | null;
  created: string | null;
}

/** GET /kubernetes: the Kubernetes engine (beta) and its cluster */
export interface KubernetesOverview {
  enabled: boolean;
  engines: Engine[];
  nodes: KubernetesNode[];
  reachable: boolean;
  problem: string | null;
  join: { url_set: boolean; minutes: number };
}

/** POST /kubernetes/join-command: shown once */
export interface KubernetesJoin {
  command: string;
  /** Unix time the token stops working */
  expires: number;
  version: string;
}

export interface Instance {
  name: string;
  status: InstanceStatus;
  /** the server it runs on (premium/servers.py) */
  server?: ServerReference;
  /** where it runs on its server: docker, or kubernetes (beta) */
  engine?: Engine;
  stage: Stage;
  /** the project (GitHub repository) it belongs to; null: standalone (plain Odoo) */
  project: ProjectReference | null;
  /** its branch's lock (projects/access.py), or null */
  lock?: BranchLock | null;
  /** its client's switch of its branch (projects/clients.py), or null: the project has no client */
  client_access?: ClientAccess | null;
  url: string | null;
  /** its managed name (every plan), or null */
  managed_name?: ManagedName | null;
  /** null for another framework: `runtime` says what every instance runs (lib/runs.ts) */
  odoo: { version: string; edition: "community" | "enterprise"; database: string } | null;
  /** what it runs, whatever that is; missing from a server of an earlier version */
  runtime?: {
    framework: string;
    name: string;
    version: string;
    edition: string | null;
    database: string | null;
  };
  /** the apps it is built from, for a framework whose code is a set of apps */
  apps?: {
    name: string;
    url: string;
    ref: string;
    commit: string;
    /** whether a push updates it, and whether people may choose that; on the instance's own page only */
    followed?: boolean;
    can_follow?: boolean;
  }[];
  /** what its framework supports beyond what every one does (docs/FRAMEWORKS.md, section 6) */
  capabilities?: string[];
  /** "plain": the official Odoo only, created without a repository (no code to update, no branch, no submodules) */
  source: "repository" | "plain";
  git: {
    repository: string | null;
    branch: string | null;
    branch_deleted_on_github: boolean;
    /** backed up and switched off because the branch was deleted (the project's branch_deleted option); "at" in
     *  seconds since 1970, "backup" the file made (null: unknown) */
    branch_archived?: { at: number | null; backup: string | null } | null;
    commit: { sha: string; subject: string; author: string; age: string } | null;
  };
  settings: {
    auto_update: boolean;
    /** whether auto_update may be turned on; missing from an older panel */
    auto_update_possible?: boolean;
    auto_upgrade: boolean;
    auto_pause: boolean;
    delete_after_days: number;
  };
  usage: Usage | null;
  uptime: string | null;
  gateway_error: string | null;
  /** changes made outside the panel: what they are, and whether the panel puts its configuration back */
  drift: { detected_at: string | null; items: string[]; action: "restore" | "warn" } | null;
  /** the last code update failed (until one works): what happened, and whether the instance was put back */
  update_failure: {
    message: string;
    failed_at: string | null;
    rolled_back: boolean;
    job: string | null;
    /** what was missing when the code could not be built: `message` in the reader's language */
    build?: BuildFailure | null;
    /** when it is tried again by itself */
    next_try?: string | null;
  } | null;
  created_at: string | null;
  last_visit_at: string | null;
  pauses_at: string | null;
  expires_at: string | null;
  /** stopped at the end of its lifetime (not yet deleted): when, and when it will be deleted */
  expired_at?: string | null;
  /** how long its creation took, in seconds (null: not measured) */
  built_seconds?: number | null;
  deletes_at?: string | null;
  current_job: CurrentJob | null;
  created_by: string | null;
  /** who owns it: who made it unless the owner was changed (instances/ownership.py) */
  owner?: string | null;
  /** the backup it was started from (Restore to a new instance, New instance from a backup); `taken_at`: ISO 8601 */
  from_backup?: { file: string; instance: string | null; taken_at: string | null } | null;
  /** a safe copy of a production instance (missing from older panels): when its data was taken, whether its making
   * failed (it stays off until it is refreshed) and whether a refresh keeps what it holds for a rollback */
  safe_copy?: {
    refreshed_at: string | null;
    unfinished: boolean;
    keeps_state: boolean;
    last_state_at?: string | null;
  } | null;
  /** an Odoo instance that stays off: another instance's data was not made ready in it (missing from older panels).
   * Whether a rebuild from production finishes it (restoring a backup does too), and the last state a deletion keeps */
  /** it runs and answers nobody: whether it works or hangs, on which module, and why; null otherwise */
  not_answering?: {
    state: "looking" | "working" | "long" | "stuck";
    since: string | null;
    moved_at: string | null;
    progress: { module: string; number: number; of: number; since: string | null } | null;
    cause: { kind: string; module?: string; file?: string; line?: number; function?: string; seconds?: number } | null;
    /** what the action "unblock" can do about it, the least first (missing from older panels) */
    ways?: string[];
  } | null;
  /** the modules that are being installed from its page, and whether a backup is taken first; null otherwise (missing
   * from older panels) */
  installing?: { modules: string[]; stopping: boolean; backup: boolean } | null;
  unfinished_copy?: { can_rebuild: boolean; last_state_at: string | null } | null;
  /** whether data made elsewhere can be imported (missing from older panels) */
  importable?: boolean;
  /** an import replaced its data and did not end: it stays off until it is rolled back, restored or imported again */
  import_unfinished?: boolean;
  /** then: when the last state was taken that a deletion keeps (missing from older panels) */
  import_last_state_at?: string | null;
  // only on GET /instances/<name>
  disk?: { database_bytes: number | null; files_bytes: number | null } & Partial<StorageUse>;
  /** `when`: ISO 8601 in UTC; `full_sha`: the whole hash (missing from panels older than this web app) */
  recent_commits?: { sha: string; full_sha?: string; subject: string; when: string; author: string }[];
  submodules?: { path: string; sha: string; url: string }[];
  recent_jobs?: JobRef[];
  backups?: InstanceBackup[];
  /** the backup "Restore the latest backup" puts back */
  restorable_backup?: string | null;
  /** How often it is backed up automatically (instances/backup_schedule.py) */
  backup_schedule?: BackupSchedule;
  /** while the state before the last restore is kept (ROLLBACK_HOURS): what Rollback puts back, and until when */
  rollback?: { backups: string[]; taken_at: string; until: string } | null;
  /** a newer Odoo of its version is on this server: "Update Odoo" moves it there */
  newer_odoo_image?: boolean;
  /** automatic Odoo updates of this instance (instances/odoo_updates.py); missing from older panels */
  odoo_updates?: InstanceOdooUpdates | null;
  /** for callers who may open a shell or see the credentials: the names a command needs (never a password) */
  containers?: { odoo: string; db: string; db_user: string; host: string | null };
}

export interface ProjectReference {
  id: string;
  name: string;
  links: { self: string };
}

export interface ProjectOptions {
  auto_development: boolean;
  max_auto_development: number;
  /** the Odoo version of a new branch's instance: its modules' or the project's */
  new_branch_version: "modules" | "project";
  development_demo_data: boolean;
  staging_on_push: "rebuild" | "keep_data";
  branch_deleted: "keep" | "archive" | "delete";
  upgrade_test_on_push: boolean;
  /** personal data masked in copies of production (STAGING_MASK_PERSONAL_DATA; missing from older panels) */
  mask_personal_data?: boolean;
  development_lifetime_days: number;
  staging_lifetime_days: number;
  /** build options: the defaults of every branch (BranchBuildOptions) */
  development_on_new_commit: OnNewCommit;
  module_install: ModuleInstall;
  /** comma-separated module names, for module_install "list" */
  modules: string;
  test_suite: TestSuite;
  /** Odoo's --test-tags, for test_suite "custom" */
  test_tags: string;
  /** the modules of the repository's submodules in a new database: off, all, or the chosen paths */
  submodule_modules: SubmoduleModules;
  /** comma-separated submodule paths, for submodule_modules "chosen" */
  submodule_paths: string;
  /** builds install the code's requirements.txt (INSTALL_PYTHON_REQUIREMENTS; missing from older panels) */
  python_requirements?: boolean;
  /** how a code-only update is applied: the server's setting, seamless or restart (missing from older panels) */
  update_mode?: UpdateMode;
  /** how an update that upgrades modules is applied (missing from older panels) */
  upgrade_mode?: UpgradeMode;
  /** what a long upgrade does after its rehearsal (missing from older panels) */
  long_upgrade_action?: LongUpgradeAction;
  /** what a seamless update does while the server has no room for it (missing from older panels) */
  when_full?: WhenFull;
  /** staging builds run the tests too, on a throw-away copy of the database */
  staging_tests: boolean;
  /** builds are reported on GitHub as commit statuses (when the GitHub App may write them) */
  commit_statuses: boolean;
  /** a failed deployment of a push e-mails the person who pushed (projects/push_failed.py) */
  email_pusher: boolean;
  /** pull requests get a development instance of their branch (projects/previews.py) */
  pr_previews: boolean;
  /** previews at the same time; 0: no limit */
  pr_preview_limit: number;
  /** pull requests from forks get previews too (their code is untrusted) */
  pr_previews_forks: boolean;
  /** automatic Odoo updates: follow the server, on or off (instances/odoo_updates.py) */
  odoo_auto_update?: OdooAutoUpdateChoice;
  /** branches made from the New branch dialog start an instance: true (development and staging), development_only, false */
  branch_create_start_instance: "true" | "development_only" | "false";
  /** restore tests of production's latest backup every N days; 0: off (instances/restore_test.py) */
  restore_test_every_days?: number;
}

/** A project's choice of automatic Odoo updates; "server" follows ODOO_AUTO_UPDATE */
export type OdooAutoUpdateChoice = "server" | "on" | "off";
export type OdooAutoUpdateMode = "off" | "automatic" | "per_project";

/** A project's automatic Odoo updates: its choice, the server's mode (which decides unless per_project) and what
 *  applies in each stage */
export interface ProjectOdooUpdates {
  choice: OdooAutoUpdateChoice;
  server_mode: OdooAutoUpdateMode;
  production_follows_server: boolean;
  applies: Record<Stage, boolean>;
}

/** An instance's automatic Odoo updates. reason: server_off, server_automatic, project_on, project_off,
 *  server_default, undone_before. next_window: when the next automatic update runs, while a newer Odoo waits */
export interface InstanceOdooUpdates {
  automatic: boolean;
  reason: string;
  next_window: string | null;
  failure: { message: string; failed_at: string | null; rolled_back: boolean; job: string | null } | null;
}

/** What a new commit does: the same database updated, a new build from scratch, or only a line in the history */
export type OnNewCommit = "new_build" | "update" | "nothing";
/** Modules of a new development database: the repository's, every module (no tests), or a list */
export type ModuleInstall = "repository" | "all" | "list" | "none";
/** The modules of submodules in a new database: none (as before), every submodule's, or the chosen paths' */
export type SubmoduleModules = "off" | "all" | "chosen";
/** Tests of a build: none, the repository's installed modules, or custom --test-tags */
export type TestSuite = "off" | "selection" | "custom";

/** A branch's build options (GET/PUT /projects/<id>/branches/<branch>/options) */
export interface BuildOptionValues {
  on_new_commit: OnNewCommit;
  module_install: ModuleInstall;
  modules: string;
  test_suite: TestSuite;
  test_tags: string;
  demo_data: boolean;
  submodule_modules: SubmoduleModules;
  submodule_paths: string;
  /** builds install the Python libraries of the code's requirements.txt files */
  python_requirements: boolean;
  /** how a code-only update is applied (instances/seamless.py); "server" follows SEAMLESS_UPDATES_<STAGE> */
  update_mode: UpdateMode;
  /** how an update that upgrades modules is applied (instances/seamless_upgrade.py) */
  upgrade_mode: UpgradeMode;
  /** what a long upgrade does after its rehearsal */
  long_upgrade_action: LongUpgradeAction;
  /** what a seamless update does while the server has no room for its second copy (instances/deploy_queue.py) */
  when_full: WhenFull;
}

export type UpdateMode = "server" | "seamless" | "restart";
export type UpgradeMode = "server" | "rehearse_then_hold" | "restart";
export type LongUpgradeAction = "server" | "ask" | "proceed";
export type WhenFull = "server" | "wait" | "wait_then_restart" | "restart";

/** Where a branch's option comes from: its own value, the project's, or why it is forced */
export type BuildOptionSource =
  "branch" | "project" | "production" | "module_install" | "empty_list" | "empty_tags" | "empty_paths";

export interface BranchBuildOptions {
  project: string;
  branch: string;
  stage: Stage;
  /** what applies to the branch now */
  options: BuildOptionValues;
  sources: Record<keyof BuildOptionValues, BuildOptionSource>;
  /** the values the branch sets itself */
  own: Partial<BuildOptionValues>;
  /** what the branch gets without its own values */
  project_defaults: BuildOptionValues;
  changed_by: string | null;
  changed_at: string | null;
  commit_statuses: { enabled: boolean; available: boolean; context: string };
  links: { self: string };
}

/** What Open Odoo asks before it signs in to production (instances/open_odoo.py), weakest first */
export type OpenConfirmation = "off" | "any_second_factor" | "passkey_only";
// ---------------------------------------------------------------- deploy windows (projects/deploy_windows.py)

export interface DeployWindow {
  /** 0 (Monday) to 6 (Sunday) */
  days: number[];
  /** HH:MM */
  start: string;
  /** HH:MM or 24:00; not after the start: the window crosses midnight */
  end: string;
}
export interface DeployFreeze {
  /** YYYY-MM-DD, both days included */
  start: string;
  end: string;
  reason: string;
}
export interface DeployPolicy {
  /** an IANA name; null: the server's DEPLOY_WINDOW_TIMEZONE (else TIMEZONE) */
  timezone: string | null;
  windows: DeployWindow[];
  freezes: DeployFreeze[];
}
export type DeployStatus = "open" | "waiting" | "frozen" | "no_opening";
export type DeployLevel = "server" | "project" | "stage" | "branch";
/** how an update was applied: at the window's opening, at a scheduled time, forced while closed, or Apply now */
export type DeployKind = "window" | "scheduled" | "forced" | "now";
/** What a policy means now */
export interface DeployState {
  restricted: boolean;
  open: boolean;
  status: DeployStatus;
  freeze: DeployFreeze | null;
  /** UTC; null: no opening within a year */
  next_opening: string | null;
  timezone: string;
  /** "+02:00" */
  utc_offset: string;
  enabled: boolean;
}
export interface DeployCommit {
  sha: string;
  full_sha: string;
  subject: string;
  author: string;
  when: string;
}
export interface DeployWaiting {
  instance: string;
  since: string | null;
  head: string | null;
  pushes: number;
  /** commits waiting (the pushes when they could not be read) */
  count: number;
  commits: DeployCommit[];
  scheduled: { at: string; by: string; reason: string; forced: boolean } | null;
}
export interface DeployLogEntry {
  at: string | null;
  branch: string;
  instance: string;
  kind: DeployKind;
  by: string;
  reason: string;
  commits: number;
  head: string | null;
  job?: string;
}
/** GET /projects/<id>/branches/<branch>/deploy-windows (web/v1/deploy_windows.py) */
export interface DeployWindowsBranch extends DeployState {
  project: string;
  branch: string;
  stage: Stage;
  policy: DeployPolicy;
  source: DeployLevel;
  locked_by: DeployLevel | null;
  ignored: DeployLevel[];
  waiting: DeployWaiting | null;
  own: { policy: DeployPolicy | null };
  /** the level above whose lock keeps this branch on its policy */
  bound: DeployLevel | null;
  instances: string[];
  log: DeployLogEntry[];
  requires_reason: boolean;
  can_change: boolean;
  can_apply: boolean;
  can_force: boolean;
  changed_by: string | null;
  changed_at: string | null;
}
export interface DeployStageView extends DeployState {
  policy: DeployPolicy | null;
  locked: boolean;
  applies: DeployPolicy;
  source: DeployLevel;
  bound: DeployLevel | null;
}
/** GET /projects/<id>/deploy-windows */
export interface DeployWindowsProject extends DeployState {
  project: string;
  own: { policy: DeployPolicy | null; locked: boolean };
  applies: DeployPolicy;
  source: DeployLevel;
  stages: Record<Stage, DeployStageView>;
  waiting: (DeployWaiting & { branch: string })[];
  log: DeployLogEntry[];
  server: { enabled: boolean; timezone: string; requires_reason: boolean };
  can_change: boolean;
  changed_by: string | null;
  changed_at: string | null;
}

/** The level a layered value comes from (layered.py) */
export type SettingLevel = "server" | "project" | "branch";

/** GET /projects/<id>/open-odoo and /projects/<id>/branches/<branch>/open-odoo (web/v1/open_odoo.py) */
export interface OpenOdooSettings {
  project: string;
  branch?: string;
  stage?: Stage;
  server: {
    default_user: string;
    production_confirmation: OpenConfirmation;
    production_confirmation_locked: boolean;
    confirm_non_production: boolean;
  };
  /** the level's own values (null: inherit) */
  own: {
    default_user: string | null;
    production_confirmation: OpenConfirmation | null;
    production_confirmation_locked?: boolean;
  };
  default_user: { value: string; source: SettingLevel };
  production_confirmation: {
    value: OpenConfirmation;
    source: SettingLevel;
    /** levels whose own value a lock above them does not allow */
    ignored: SettingLevel[];
    /** the weakest value this level may choose, and the level that locks it */
    floor: OpenConfirmation | null;
    locked_by: SettingLevel | null;
  };
  /** what the level gets without its own values */
  inherited: {
    default_user: { value: string; source: SettingLevel };
    production_confirmation: { value: OpenConfirmation; source: SettingLevel };
  };
  order: OpenConfirmation[];
  can_change: boolean;
  can_change_production: boolean;
  changed_by: string | null;
  changed_at: string | null;
  links: { self: string };
}

/** PUT .../open-odoo: a value sets it, null inherits */
export interface OpenOdooChange {
  default_user?: string | null;
  production_confirmation?: OpenConfirmation | null;
  production_confirmation_locked?: boolean;
}

/** PUT /projects/<id>/branches/<branch>/options: a value sets it, null follows the project again */
export type BuildOptionsChange = { [K in keyof BuildOptionValues]?: BuildOptionValues[K] | null };

/** A project allowed as a submodule of another */
export interface SubmoduleProject {
  id: string;
  name: string | null;
  repository: string | null;
  hidden: boolean;
}

/** A project: one GitHub repository (GET /projects) */
export interface Project {
  id: string;
  /** the servers its instances may go on (sales/placement.py); empty: any */
  pinned_servers?: string[];
  /** other projects whose repository this project's code may use as a submodule (PUT /projects/<id>/submodule-projects);
   *  one the reader does not see has only its id, with hidden: true */
  submodule_projects?: SubmoduleProject[];
  name: string;
  /** "repository": a GitHub repository (or a Workspace's Product code); "plain": no repository of its own */
  kind?: "repository" | "plain";
  repository: { full_name: string; url: string } | null;
  /** what its instances run ("odoo" without it), and its name; for another framework `odoo` is null (lib/runs.ts) */
  framework?: string;
  framework_name?: string;
  /** what that supports beyond what every framework does (docs/FRAMEWORKS.md, section 6); missing from older panels */
  capabilities?: string[];
  odoo: { version: string; edition: "community" | "enterprise" } | null;
  /** of a project whose repository is one app (capability "repository_app"): that app, and what new instances get */
  code?: ProjectCode;
  /** linked: an existing repository; created: a new, empty one made from the panel; adopted: from existing instances */
  origin: "linked" | "created" | "adopted";
  created_at: string | null;
  created_by: string | null;
  branches: { total: number } & Record<Stage, number>;
  instances: { total: number; by_status: Partial<Record<InstanceStatus, number>>; names: string[] };
  /** instances with a failed update, changes made by hand or a branch deleted on GitHub */
  attention: string[];
  /** a Workspace's project of the store: its customer company and Product (no repository of its own); else null */
  workspace?: { customer: string | null; product: string | null } | null;
  /** the newest build of a branch the caller sees, or null (none yet) */
  last_deploy?: {
    branch: string;
    status: BuildStatus;
    at: string | null;
    by: string | null;
    commit: { sha: string; subject: string; author: string } | null;
  } | null;
  /** the last recorded health score and its colour (projects/health.py); null: off or not recorded yet */
  health?: { score: number | null; colour: HealthColour } | null;
  production_branches: string[];
  options: ProjectOptions;
  own_options: Partial<ProjectOptions>;
  /** automatic Odoo updates; null: its instances do not run Odoo (missing from older panels) */
  odoo_updates?: ProjectOdooUpdates | null;
  /** where its new instances go when nobody chooses ("main", or another server's id) */
  default_server?: string;
  /** panel_roles: everyone's role applies; restricted: only the teams and people granted see it */
  access: { mode: AccessMode; grants: number; restricted_branches: string[]; locked_branches: string[] };
  /** the client's switch of the project as a whole (projects/clients.py), or null: no client */
  client_access?: ClientAccess | null;
  /** set when the project is shut to the caller (the admin setting closed_projects_shut): only this card is shown */
  shut?: { state: "closed" | "locked"; by: string | null; at: number | null; reason: string; ask_for_access: boolean };
  /** where the uploaded icon and banner are served (with a digest to refetch on change), or null: the web app draws them */
  images?: { icon: string | null; banner: string | null };
  /** whether the caller may change the icon and the banner here (projects.branding, or a company head: projects/branding.py) */
  can_change_pictures?: boolean;
  /** the stored pictures' size (pixels; 0 for an SVG), bytes and type, or null: the drawn one */
  image_details?: { icon: PictureDetails | null; banner: PictureDetails | null };
  /** the caller's own star (PROJECT_PINS) */
  pinned?: boolean;
  /** the project's tags, set by administrators (PROJECT_TAGS_MAX) */
  tags?: string[];
  /** people with access, for the card (PROJECT_CARD_PEOPLE), or null: not shown */
  people?: { shown: { name: string; display_name: string; picture_url?: string | null }[]; total: number } | null;
  links: { self: string };
}

/** An app of a project's instances: its name, its repository, and a release or a branch. */
export type AppChoice = { name: string; url: string; ref: string };

export interface ProjectCode {
  app: string;
  /** the versions the app says it works with; empty when it does not say */
  supports: string[];
  version: string;
  /** the other apps */
  apps: AppChoice[];
}

/** GET /projects/repository-app: what a repository holds, before a project gets it */
export interface RepositoryAppInfo {
  app: string;
  supports: string[];
  requires: string[];
  versions: string[];
  repository: string;
  default_branch: string;
  suggested: { version: string; apps: AppChoice[] };
  /** the project's instances that become a branch's when it is connected */
  adopts: { instance: string; branch: string }[];
}

export interface PictureDetails {
  width: number;
  height: number;
  bytes: number;
  media_type: string;
}

/** What the project lists show (session.project_list) */
export interface ProjectListSettings {
  pins: boolean;
  tags: boolean;
  tags_max: number;
  people: number;
  health: boolean;
  quick_actions: boolean;
}

/** A client's switch of a project or a branch (projects/clients.py). "timed": open until `until`. */
export type SwitchState = "open" | "closed" | "timed";
export interface ClientAccess {
  state: SwitchState;
  until: string | null;
  /** "branch": the branch's own switch; "project": it follows the project's */
  scope: "project" | "branch";
  changed_by: string | null;
  changed_at: string | null;
  /** why the client closed it (optional), or "" */
  reason?: string;
  emergency_allowed: boolean;
  clients: number;
  /** a closure lets the caller through (a client, someone it named, an approved request, an emergency) */
  lets_you_through?: boolean;
  /** the client's lock of the branch or of the whole project, or null */
  locked?: { by: string | null; at: string | null; reason: string; scope: "project" | "branch" } | null;
}
/** A client's major change waiting for its confirmation by e-mail (projects/client_confirm.py). */
export interface ClientConfirmation {
  id: string;
  kind: "switch" | "lock" | "emergency" | "approve" | "allow" | "maintenance_window" | "maintenance_approve";
  summary: string;
  asked_at: string;
  expires_at: string;
  status: "pending" | "confirmed" | "expired" | "cancelled";
  /** only in the demo, where no e-mail is sent: the code */
  demo_code?: string;
}
/** What a client's change answers: done at once, or waiting for the e-mail confirmation (202). */
export interface ClientActionAnswer {
  done: boolean;
  confirmation?: ClientConfirmation;
}
export interface PersonRef {
  name: string;
  display_name: string;
  picture_url?: string | null;
  role?: string;
}
export interface AccessRequest {
  id: string;
  project: string;
  branch: string | null;
  by: PersonRef;
  reason: string;
  hours: number;
  status: "pending" | "approved" | "refused" | "lapsed";
  asked_at: string;
  decided_by: string | null;
  decided_at: string | null;
  people: PersonRef[];
  until: string | null;
  note: string | null;
}
/** Who a closure lets through until when: an approved request or an emergency. */
export interface AccessPass {
  id: string;
  kind: "request" | "emergency";
  branch: string | null;
  people: PersonRef[];
  by: string;
  at: string;
  until: string;
  reason: string | null;
}
/** GET /projects/<id>/clients: what staff see of a project's clients. */
export interface ProjectClients {
  clients: (PersonRef & {
    email: string | null;
    backups: boolean;
    shell: boolean;
    /** may choose the project's automatic Odoo updates (missing from older panels) */
    updates?: boolean;
    added_by: string | null;
    added_at: string | null;
  })[];
  invited: { id: string; email: string | null; expires_at: string | null }[];
  project: ClientAccess | null;
  branches: Record<string, ClientAccess | null>;
  allow: PersonRef[];
  emergency_allowed: boolean;
  passes: AccessPass[];
  requests: AccessRequest[];
}
export interface ProjectClientsMeta {
  may_manage: boolean;
  may_force: boolean;
  emergency_minutes: number;
  request_hours: number;
  request_max_hours: number;
  portal_url: string | null;
}
/** GET /portal: what the sign-in page needs to look like the client portal. */
export interface PortalInfo {
  address: "panel" | "portal";
  portal: boolean;
  portal_configured: boolean;
  name: string | null;
  /** the company's own name and logo from the Selling settings (the ones its customers see on their e-mails) */
  company?: { name: string | null; logo_url: string | null };
  brand_color: string;
  default_language: "en" | "ar";
}
export interface ClientProjectSummary {
  id: string;
  name: string;
  switch: ClientAccess | null;
  closed_branches: string[];
  pending_requests: number;
  emergency_active: boolean;
  instances: number;
}
export interface ClientInstance {
  name: string;
  status: InstanceStatus;
  stage: Stage | null;
  url: string | null;
  /** its Odoo version; null for another framework, whose name and version `runs` has ("ERPNext 16") */
  odoo: string | null;
  runs?: string | null;
  branch: string | null;
  current_job?: string | null;
}
export interface ClientBranch {
  name: string;
  stage: Stage;
  switch: ClientAccess | null;
  instances: ClientInstance[];
}
export interface ClientProject extends ClientProjectSummary {
  branches: ClientBranch[];
  allow: PersonRef[];
  people: PersonRef[];
  emergency_allowed: boolean;
  passes: AccessPass[];
  requests: AccessRequest[];
  notices: AccessPass[];
  /** updates: the client may choose the project's automatic Odoo updates (missing from older panels) */
  given: { backups: boolean; shell: boolean; updates?: boolean };
  /** the project's automatic Odoo updates; null: its instances do not run Odoo (missing from older panels) */
  odoo_updates?: ProjectOdooUpdates | null;
  /** the client's lock of the whole project, or null */
  locked: ClientAccess["locked"];
  confirmations: ClientConfirmation[];
}
export interface ClientProjectMeta {
  open_hours: number[];
  open_max_hours: number;
  request_max_hours: number;
  emergency_minutes: number;
  confirmations: boolean;
  confirm_minutes: number;
  /** the admin settings CLIENT_CLOSING, PROJECT_LOCKS and BRANCH_LOCKS (on when missing) */
  closing?: boolean;
  project_locks?: boolean;
  branch_locks?: boolean;
}
export interface ClientBackup {
  file: string;
  instance: string;
  kind: BackupKind;
  size_bytes: number;
  created_at: string;
}
export interface ActivityEntry {
  at: string;
  user: string;
  event: string;
  allowed: boolean;
  branch: string | null;
  instance: string | null;
  detail: string | null;
  address: string | null;
  emergency: boolean;
}

export type AccessMode = "panel_roles" | "restricted";
export type AccessLevel = "none" | "view" | "tester" | "developer" | "maintainer" | "admin";
export interface AccessSubject {
  /** github_team: a team of a GitHub organisation, "org/slug" (its members are read from GitHub) */
  type: "team" | "user" | "github_team";
  id: string;
  /** the team's or account's name; null when it no longer exists */
  name?: string | null;
}
export interface Grant extends AccessSubject {
  level: AccessLevel;
}
/** A locked branch: nobody but whoever `allow` names may open, change, deploy, back up, restore or delete it */
export interface BranchLock {
  locked_by: string | null;
  locked_at: number | null;
  reason: string;
  allow: AccessSubject[];
}
/** GET /projects/<id>/access */
export interface ProjectAccess {
  mode: AccessMode;
  grants: Grant[];
  branches: Record<string, { restricted: boolean; grants: Grant[] }>;
  locks: Record<string, BranchLock>;
  levels: AccessLevel[];
  /** project access from GitHub repository permissions (auth/github_access.py) */
  github: {
    enabled: boolean;
    repository: string;
    people: {
      user: string;
      name: string;
      github_login: string;
      applies: boolean;
      permission: string | null;
      level: AccessLevel | null;
      covered: boolean | null;
      checked: number | null;
      /** the repository's team that gives the permission, when one does */
      via?: string | null;
    }[];
  };
  /** what GitHub's read permission gives in this project: viewer, or tester (projects made before the setting) */
  github_read_role: "viewer" | "tester";
  /** project_roles: per-stage roles; legacy: the panel role limited by the level (projects made before them) */
  model: "project_roles" | "legacy";
  roles: ProjectRoles;
  requests_enabled: boolean;
  request_max_hours: number;
}

export type RoleScope = "production" | "staging" | "development" | "project";
/** What each project role may do in each stage (projects/project_roles.py); `changed`: rows this project changed */
export interface ProjectRoles {
  levels: AccessLevel[];
  editable: AccessLevel[];
  stages: RoleScope[];
  rights: { stage: Permission[]; project: Permission[] };
  labels: Record<string, string>;
  matrix: Record<string, Record<RoleScope, Permission[]>>;
  changed: Record<string, RoleScope[]>;
}

/** GET /projects/<id>/access/people: who can do what */
export interface AccessPerson {
  user: string;
  name: string;
  panel_role: Role;
  level: AccessLevel;
  source: "admin" | "grant" | "team" | "github" | "role" | "none";
  source_label: string;
  stages: Record<"production" | "staging" | "development", Permission[]>;
  project: Permission[];
  temporary: { id: string; stage: Stage; level: AccessLevel; expires: number | null }[];
}

/** Temporary access asked for in a project (a higher project role in one stage, projects/elevation.py) */
export interface RoleRequest {
  id: string;
  user: string;
  name: string;
  stage: Stage;
  level: AccessLevel;
  hours: number;
  reason: string;
  status: "pending" | "approved" | "refused" | "withdrawn" | "expired";
  asked_at: string | null;
  decided_by: string | null;
  decided_at: string | null;
  expires_at: string | null;
  note: string;
}

/** A team: a named group of accounts that project access is given to (GET /teams) */
export interface Team {
  id: string;
  name: string;
  description: string;
  members: { name: string; display_name: string; picture_url?: string | null; role: Role }[];
  projects: { id: string; name: string }[];
  created_at: string | null;
  created_by: string | null;
  changed_at: string | null;
  changed_by: string | null;
}

export interface ProjectBranch {
  name: string;
  stage: Stage;
  default: boolean;
  /** null: GitHub could not be read */
  on_github: boolean | null;
  commit: { sha: string; full_sha: string; subject: string; when: string; author: string } | null;
  instances: string[];
  auto_created: string | null;
  /** the branch's own Odoo version, which its new instances get; null: the project's */
  odoo_version: string | null;
  lock: BranchLock | null;
  /** the client's switch of this branch (projects/clients.py), or null: the project has no client */
  client_access?: ClientAccess | null;
  /** seen only by the teams and people its own grants name */
  restricted: boolean;
  /** what the caller may do in this branch (role ∩ access, the lock) */
  permissions?: Permission[];
  /** the code checks of the branch's newest build (checks/); null when none ran */
  checks?: CodeChecksSummary | null;
}

export type BuildStatus = "building" | "success" | "warning" | "failed" | "dropped";
/** what started a build: the instance's creation, a push, someone (Get latest code), a rebuild from production */
export type BuildTrigger = "create" | "push" | "manual" | "rebuild";

interface HistoryEntryBase {
  id: string;
  project: string;
  branch: string;
  /** when the entry was recorded (ISO 8601) */
  at: string | null;
  /** account name, or "system" */
  by: string | null;
  /** picture_url of the account `by` (null: none, or it is not an account) */
  by_picture_url?: string | null;
  links: { self: string; job: string | null; instance?: string | null };
}

/** A build of a branch: one commit an instance was built from (projects/builds.py) */
export interface Build extends HistoryEntryBase {
  type: "build";
  instance: string;
  trigger: BuildTrigger;
  status: BuildStatus;
  /** null until the job has the code */
  commit: {
    sha: string;
    full_sha: string;
    subject: string;
    author: string;
    author_picture_url?: string | null;
    when: string;
  } | null;
  action: string | null;
  /** a sentence: "Instance created", "1 warning in Odoo's log while loading the modules", the failure */
  result: string;
  /** Odoo's warning and error lines (the first ten) */
  messages: string[];
  /** what happened to the modules the build upgraded, next to its code (projects/module_outcome.py) */
  modules?: ModuleOutcome | null;
  /** the job (its steps) while the panel keeps it (the last 300 jobs) */
  job: string | null;
  /** why it failed; null unless it did */
  failure?: Failure | null;
  /** a build of a push that failed: whether the person who pushed was e-mailed (projects/push_failed.py) */
  notified?: {
    emailed: boolean;
    reason?: "option_off" | "no_address" | "already" | "mail_failed" | "no_project";
    at?: number;
  } | null;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
  dropped_at: string | null;
  /** the build's tests (projects/testing.py); null when it ran none */
  tests?: BuildTests | null;
  /** how a deploy window applied it (projects/deploy_windows.py); absent for an update applied as it came */
  deploy?: { kind: DeployKind; by: string; reason: string } | null;
  /** the summary of its code checks (checks/results.py); null when none ran */
  checks?: CodeChecksSummary | null;
  /** how the new code was switched in (instances/seamless.py); null when the build did not try a seamless update */
  switch?: SwitchRecord | null;
  /** several pushes in one run: how many, the commits it covers (oldest first; empty until the build ends) and how many
   *  they are in all; null for a build of one push */
  merged?: { pushes: number; commits: NonNullable<CommitEntry["commit"]>[]; total: number } | null;
}

/** The code checks of a build as lists show them (checks/results.py) */
export interface CodeChecksSummary {
  status: "running" | "pass" | "warning" | "unavailable" | "replaced";
  /** checks that ran (not those with nothing to check) */
  total: number;
  passed: number;
  /** warnings and checks that took too long */
  warnings: number;
  not_run: number;
  unavailable: number;
}

export type CodeCheckStatus =
  "queued" | "running" | "pass" | "warning" | "timed_out" | "not_run" | "unavailable" | "replaced";

/** One check of a build: GET /projects/<id>/builds/<build>/checks (web/v1/checks.py) */
export interface CodeCheckResult {
  id: string;
  name: string;
  kind: "builtin" | "custom";
  status: CodeCheckStatus;
  seconds: number | null;
  summary: string;
  /** plain text, cut to CHECKS_OUTPUT_KB and scrubbed; empty without the right to read the branch's logs */
  output: string;
  cut: boolean;
}

export interface BuildCodeChecks {
  build: string;
  status: "running" | "done" | "none";
  stage?: Stage;
  started_at?: string | null;
  finished_at?: string | null;
  summary: CodeChecksSummary | null;
  results: CodeCheckResult[];
}

export type CheckSwitch = "on" | "off";

/** GET /projects/<id>/checks (web/v1/checks.py, checks/policy.py) */
export interface ProjectCodeChecks {
  project: string;
  enabled: boolean;
  /** "warning": checks only report in this version */
  level: "warning";
  can_change: boolean;
  checks: {
    id: string;
    name: string;
    kind: "builtin" | "custom";
    /** "server": a built-in check or a custom check of the server; "project": the project's own */
    level: "server" | "project";
    minutes: number;
    server: CheckSwitch;
    own: CheckSwitch | null;
    locked: boolean;
    stages: Record<
      Stage,
      {
        value: CheckSwitch;
        source: "server" | "project" | "stage";
        own: CheckSwitch | null;
        locked_by: "server" | null;
      }
    >;
  }[];
  custom: { name: string; command: string; minutes: number }[];
  server: { default: string[]; stages: Stage[]; locked: string[]; for_maintainers: boolean; fetch_network: boolean };
  changed_by: string | null;
  changed_at: string | null;
}

export interface ProjectCodeChecksChange {
  own?: Record<string, CheckSwitch | null>;
  stages?: Partial<Record<Stage, Record<string, CheckSwitch | null>>>;
  custom?: { name: string; command: string; minutes?: number }[];
}

/** What a build's tests found: the counts of Odoo's summary and the modules with a failing test */
export interface BuildTests {
  status: "success" | "warning" | "failed";
  tests: number;
  failed: number;
  errors: number;
  warnings: number;
  modules: string[];
}

/** A change of a branch's stage */
export interface StageChange extends HistoryEntryBase {
  type: "stage";
  from: Stage;
  to: Stage;
  /** what the new stage does */
  explanation: string;
  /** null for the branch's own stage change; else what made it (a database upgrade, an instance's stage) */
  reason: string | null;
}

/** A backup restored into an instance of the branch (or a restore rolled back) */
export interface RestoreEntry extends HistoryEntryBase {
  /** "refresh": a scheduled refresh of staging from production (projects/refresh.py) */
  type: "restore" | "refresh";
  instance: string;
  status: "success" | "failed";
  action: string | null;
  result: string;
  job: string | null;
  failure?: Failure | null;
}

/** A commit pushed to a branch that builds nothing on new commits (on_new_commit "nothing"); the history lists
 * these only with ?commits=1, which the branch's timeline asks for */
export interface CommitEntry extends HistoryEntryBase {
  type: "commit";
  instance: string | null;
  /** skipped: the branch builds nothing on new commits; included: a later update that coalesced it built it */
  status: "skipped" | "included";
  commit: { sha: string; full_sha: string; subject: string; author: string; when: string } | null;
  result: string;
}

export type HistoryEntry = Build | StageChange | RestoreEntry | CommitEntry;

/** GET /projects/<id>/builds: the last builds of each branch, newest first */
export interface BranchBuilds {
  branch: string;
  stage: Stage;
  builds: Build[];
}

/** The "build" live event: an entry, or an update that found nothing new (no build) */
export type BuildEvent = HistoryEntry | { id: string; project: string; branch: string; removed: true };

/** GET /projects/<id>: the project with its branches */
export interface ProjectDetail extends Project {
  branches_list: ProjectBranch[];
  /** instances of plain Odoo that stay in a project after a repository was connected to it: no branch (the panel's
   *  branches.plain_instances) */
  plain_instances?: string[];
}

export interface ProjectMeta {
  default_branch: string | null;
  branches_error: string | null;
  branches_read_at: string | null;
  capacity: {
    comfortable: number;
    running: number;
    headroom: number;
    warning: boolean;
    message: string | null;
    overloaded: boolean;
  } | null;
  production_limit: number | null;
  server_production_limit: number | null;
  /** whether the GitHub App may write commit statuses in the repository */
  commit_statuses?: { available: boolean };
  /** what the caller may do in the project as a whole */
  permissions?: Permission[];
}

/** GET /projects/repository-owners: where a new, empty repository can be created */
export interface RepositoryOwner {
  account: string;
  account_type: string;
  possible: boolean;
  reason: "ok" | "no_app" | "not_installed" | "suspended" | "personal_account" | "permission_missing";
  message: string;
  url: string;
  label: string;
  accept_url?: string;
}

export interface Credentials {
  login: string;
  /** "own", "legacy", "pending" or "uncertain"; the passwords themselves are read by POST and never kept */
  admin_password_state?: string;
  ports: Record<string, number>;
}

export interface ServerFigures {
  cpu_percent: number;
  cores: number;
  load_1m: number;
  memory_used_bytes: number;
  memory_total_bytes: number;
  memory_percent: number;
  disk_used_bytes: number;
  disk_total_bytes: number;
  disk_percent: number;
  uptime_seconds: number;
  instances_running: number;
  instances_total: number;
  /** the panel's own use: backend, web service and Cloudflare connectors; now and at most over the history */
  panel_cpu_percent: number;
  panel_memory_bytes: number;
  panel_cpu_peak_percent: number;
  panel_memory_peak_bytes: number;
}

/** GET /server/capacity, and `capacity` of the metrics: how many instances the server runs comfortably. */
export interface Capacity {
  comfortable: number;
  running: number;
  headroom: number;
  limited_by: "memory" | "processor";
  warning: boolean;
  message: string | null;
  overloaded: boolean;
  alert: string | null;
  memory_percent: number | null;
  warning_percent: number;
  hard_limit: number | null;
  blocked: boolean;
  /** how many of the running instances are production ones (never refused by a limit) */
  running_production?: number;
  memory: {
    total_bytes: number;
    reserve_bytes: number;
    panel_bytes: number;
    usable_bytes: number;
    per_instance_bytes: number;
    per_instance_source: "measured" | "default";
    instance_average_bytes: number | null;
    instance_peak_bytes: number | null;
    instance_largest_bytes: number | null;
    measured_instances: number;
    instances: number;
  };
  processor: { cores: number; panel_percent: number; per_instance_percent: number | null; instances: number | null };
  disk: { free_bytes: number; instance_average_bytes: number | null; more_instances: number | null };
  by_version: { version: string; instances: number; average_bytes: number; peak_bytes: number }[];
  /** memory reserved under load by all instances (their stage's mem_reservation), by stage */
  reservations?: { total_bytes: number; by_stage: Record<Stage, number> };
  panel: {
    cpu_percent: number | null;
    cpu_peak_percent: number | null;
    memory_bytes: number | null;
    memory_peak_bytes: number | null;
    parts: Record<string, { cpu_percent: number; memory_bytes: number; containers: number }>;
  };
}

export interface Metrics {
  at: number | null;
  interval_seconds: number;
  server: Partial<ServerFigures>;
  instances: Record<string, Usage & { running: boolean }>;
  capacity: Capacity | null;
  /** may this person see resource figures (administrators, while SHOW_RESOURCE_FIGURES is on) */
  figures?: boolean;
}

export type Columns = { t: number[] } & Record<string, (number | null)[]>;

export interface MetricsHistory {
  server: Columns;
  instances: Record<string, Columns>;
}

/** The instance chart's longer ranges (GET /metrics/ranges), kept on disk for METRICS_HISTORY_DAYS. */
export type RangeCode = "1h" | "6h" | "24h" | "2d" | "7d" | "30d";
export interface MetricRange {
  range: RangeCode;
  seconds: number;
  available: boolean;
  /** why it is not available (longer than the days kept); null when it is */
  reason: string | null;
  kept_days: number;
}
/** One instance's figures over a range (GET /instances/<name>/metrics/history?range=); a time not measured has one
 *  point with empty figures, so the line breaks there. */
export interface RangeHistory extends MetricRange {
  /** seconds between two points: every measurement, 300 (5 minutes) or 3600 (an hour) */
  step_seconds: number;
  history: Columns;
}

export interface Server {
  version: string;
  panel_url: string | null;
  plugins: { exposure: string; enterprise_source: string; update_triggers: string[] };
  /** how people reach this server (EXPOSURE) and the panel's own address */
  public_address?: {
    mode: string;
    url: string | null;
    domain: string | null;
    /** where the panel's name comes from */
    source?: "panel_domain" | "public_host" | "managed" | null;
    status: "waiting" | "active" | "failed" | null;
    reason: string | null;
    server_addresses: string[];
    /** the panel's own managed name from Sudoo.sh (panel.<company>.<base>) */
    managed_name?: {
      setting: boolean;
      wanted: boolean;
      offered: boolean;
      hostname: string | null;
      held: string | null;
      counts: boolean;
      checked_at: number | null;
      error: string | null;
    };
  };
  metrics: Partial<ServerFigures>;
  live_clients: number;
}

export interface Setting {
  key: string;
  env: string;
  value: string | number | boolean;
  env_value: string | number | boolean;
  changed_in_panel: boolean;
  editable: boolean;
  applies: "now" | "restart" | "env";
  pending_restart: boolean;
  secret: boolean;
  type: "boolean" | "integer" | "number" | "string";
  minimum: number | null;
  description: string | null;
  /** a wrong value in .env: why it was not taken (its default is used meanwhile); null when the value is fine */
  problem: string | null;
  /** what .env holds for that setting (never for a secret) */
  invalid_value: string | null;
}

/** An alert (GET /api/v1/alerts, live event "alert"): something that needed attention, or the notice it is over. */
export interface Alert {
  id: string;
  key: string;
  type:
    | "job_failed"
    | "update_failed"
    | "backup_failed"
    | "instance_down"
    | "disk"
    | "memory"
    | "drift"
    | "public_link"
    | "certificate"
    | "mail_blocked"
    | "test"
    | "default_admin_password"
    | "country_database";
  severity: "problem" | "recovered" | "info";
  title: string;
  text: string;
  hint: string | null;
  details: string[];
  instance: string | null;
  /** a path of the web app, e.g. /i/shop/activity?job=abc */
  link: string | null;
  at: number;
  last_at: number;
  count: number;
  resolved_at: number | null;
  delivery: string[];
}

export interface Version {
  version: string;
  enterprise: boolean;
}

/** GET /frameworks: what instances can run here; `offered`: new ones can be made with it; `runs_on`: the framework
 *  under it, when the name is an application's */
export interface ServerProblem {
  code: string;
  detail: string;
  needed_bytes: number;
  free_bytes: number;
}
export interface FrameworkInfo {
  id: string;
  name: string;
  runs_on: string | null;
  offered: boolean;
  /** why this server cannot make one now (for those who may create); `code`: "server_version", "build_tool", "memory", "disk" */
  problem?: ServerProblem | null;
  versions: string[];
  editions: string[];
  capabilities: string[];
}

/** GET /instances/<name>/releases: an app at a release and the newer ones it can go to; `problem`: why none are known */
export interface AppReleases {
  name: string;
  ref: string;
  releases: string[];
  problem: string | null;
}

/** GET /frameworks/<id>/apps: an app the form lists, its newest release first; `problem`: why it has none */
export interface OfferedApp {
  name: string;
  url: string;
  required: boolean;
  releases: string[];
  problem: string | null;
}

export interface Plan {
  name: string;
  database: string;
  login: string;
  defaults: PlanDefaults;
  /** what a new instance of each stage starts with */
  stage_defaults: Record<Stage, PlanDefaults>;
  /** how many production instances there may be (0: no limit) and are, and why one more is refused */
  production: { limit: number; instances: string[]; refusal: string | null };
  /** where a new instance may go: the main server, and with several servers every online one with room */
  servers?: ServerChoice[];
  /** the engines a new instance may run on: "docker", and "kubernetes" while its beta is on */
  engines?: Engine[];
}

/** Whether a new instance may keep the data of its backup as it is (GET /instance-plan/keep-data); `code`: why not. */
export interface KeepDataOffer {
  offered: boolean;
  /** the instance the backup was taken from */
  instance: string;
  code: "off" | "exists" | "name" | "project" | "stage" | "masked" | "rights" | null;
  reason: string | null;
}

export type PlanDefaults = {
  delete_after_days: number;
  auto_update: boolean;
  auto_upgrade: boolean;
  auto_pause: boolean;
};

export interface Quota {
  instances: number;
  max_instances: number | null;
  own_instances: number;
  max_instances_per_user: number | null;
  cooldown_minutes: number | null;
  next_creation_at: number | null;
  /** running or starting now, in all, of them production, and the ones of the caller (not production) */
  running?: number;
  running_production?: number;
  running_own?: number;
  max_running?: number | null;
  max_running_own?: number | null;
}

export interface Factor {
  name: string;
  label: string;
  enrolled: boolean;
  added_at: string | null;
}

export interface Account extends Profile {
  /** false: the account signs in without a password, so the identity check (password and code) cannot be given */
  has_password?: boolean;
  name: string;
  display_name: string;
  role: Role;
  role_label: string;
  email: string | null;
  password_managed_here: boolean;
  second_factors: Factor[];
  /** missing from older panels */
  passkeys?: PasskeyStatus;
  second_factor_required: boolean;
  /** SUPER_ADMIN_REQUIRES_AUTHENTICATOR applies to this account (a super admin) / and it has no authenticator app yet */
  authenticator_required?: boolean;
  authenticator_needed?: boolean;
  require_second_factor: "none" | "admins" | "everyone";
  recovery_codes: RecoveryCodes | null;
  recovery_codes_needed: boolean;
  sign_in_email: SignInEmail;
  /** The person's own choice for the e-mails about instances that expire; null: the default (on). */
  expiry_email: boolean | null;
  sign_in_methods: SignInMethods;
  /** the web app's language: in use, the person's own choice (null: the server's default) and that default */
  language: { value: "en" | "ar"; own_choice: "en" | "ar" | null; default: "en" | "ar" };
  tours: ToursState;
}

/** The account's recovery codes: how many are left of how many made, and when */
export interface RecoveryCodes {
  left: number;
  total: number;
  created_at: string | null;
}

/** POST /account/recovery-codes: the new codes, shown this once */
export interface NewRecoveryCodes extends RecoveryCodes {
  codes: string[];
}

/** Whether the account gets the "new sign-in" e-mail, and what the person may change */
export interface SignInEmail {
  enabled: boolean;
  own_choice: boolean | null;
  default: boolean;
  can_turn_off: boolean;
  mail_ready: boolean;
}

export type PlaceholderKind = "text" | "link" | "block";

/** One e-mail the panel sends, on the E-mail templates page (GET /mail-templates) */
export interface MailTemplate {
  key: string;
  name: string;
  description: string;
  recipients: string;
  subject: string;
  title: string;
  body: string;
  default: { subject: string; title: string; body: string };
  customized: boolean;
  changed_at: string | null;
  changed_by: string | null;
  placeholders: { name: string; description: string; kind: PlaceholderKind }[];
  required: string[];
}

export interface MailPreview {
  subject: string | null;
  html: string | null;
  text: string | null;
  problems: string[];
}

/** A pending (or expired) invitation, as Accounts lists it: GET /invitations. */
export interface Invitation {
  id: string;
  email: string;
  first_name: string | null;
  last_name: string | null;
  role: Role;
  role_label: string;
  invited_by: string;
  sent_count: number;
  expired: boolean;
  invited_at: string;
  sent_at: string;
  expires_at: string;
  github_login?: string | null;
  /** only in the demo, where no e-mail is sent: the invitation's link */
  link?: string;
}
export interface InvitationPolicy {
  mail_ready: boolean;
  /** whether a password may be set instead of inviting (INVITATION_PASSWORD_FALLBACK) */
  password_allowed: boolean;
  invitation_hours: number;
}
/** What an invitee sees before accepting: POST /invitation. */
export interface InvitationPreview {
  email: string;
  first_name: string | null;
  last_name: string | null;
  role: Role;
  role_label: string;
  invited_by: string;
  expires_at: string;
  second_factor_required: boolean;
}

export interface User extends Profile {
  name: string;
  display_name: string;
  role: Role;
  role_label: string;
  last_sign_in_at: string | null;
  password_changed_at: string | null;
  must_change_password: boolean;
  /** the most non-production instances this person runs at once: null: the setting applies; 0: no limit */
  running_limit?: number | null;
  running_limit_default?: number | null;
  second_factors: string[];
  /** REQUIRE_SECOND_FACTOR applies to this account */
  second_factor_required?: boolean;
  sign_in_methods: SignInMethod[];
  /** false: the server's default (SIGN_IN_METHODS) applies */
  sign_in_methods_chosen: boolean;
  github: GitHubLink | null;
  /** the GitHub user name an administrator expects, linked at the first sign-in with GitHub */
  github_login: string | null;
  has_password: boolean;
  /** Disabled: it cannot sign in, its sessions ended and the API tokens it owns stopped working; its data stays */
  disabled?: boolean;
  /** why an administrator disabled it (shown to the other administrators) */
  disabled_reason?: string | null;
  disabled_at?: string | null;
  disabled_by?: string | null;
  /** marked under SUB_ADDRESS_POLICY=flag: the address whose inbox this account's address reaches */
  sub_address_of?: string | null;
  /** marked, or its address is a sub-address (whatever the policy): listed under Accounts, Sub-addresses */
  sub_address?: boolean;
}

/** A person who asked for an account from the sign-in page and confirmed their address: GET /access-requests. */
export interface AccountRequest {
  id: string;
  email: string;
  first_name: string | null;
  last_name: string | null;
  status: "pending" | "approved" | "rejected";
  reason?: string | null;
  role?: Role | null;
  decided_by?: string | null;
  requested_at: string | null;
  confirmed_at: string | null;
  decided_at: string | null;
}
export interface AccountRequestPolicy {
  /** the allowed e-mail domains (ACCESS_REQUEST_DOMAINS); empty: requests are off */
  domains: string[];
  enabled: boolean;
  /** how many requests wait for the e-mail confirmation: a count only */
  awaiting_confirmation?: number;
}

export interface DocsContents {
  index: string;
  sections: { title: string; pages: { path: string; title: string }[] }[];
}

export interface DocPage {
  path: string;
  title: string;
  html: string;
  headings: { level: number; id: string; text: string }[];
}

export interface Token {
  id: string;
  name: string;
  scope: "read" | "instances" | "developer" | "write" | "orders.write";
  /** it also works at /mcp, by itself, without a signature */
  mcp?: boolean;
  created: number;
  created_by: string;
  last_used: number | null;
}

export type BackupKind =
  | "manual"
  | "daily"
  | "hourly"
  | "deletion"
  | "before-restore"
  | "before-rollback"
  | "before-repair"
  | "before-update"
  | "staging-copy"
  | "before-upgrade";
/** Where off-site copies go (OFFSITE_PROVIDER): S3-compatible storage, an SFTP server, a WebDAV folder or Google Drive */
export type OffsiteProvider = "s3" | "sftp" | "webdav" | "gdrive";

/** GET /offsite: where off-site copies go, and the panel's signing key (never the storage's secret) */
export interface OffsiteState {
  enabled: boolean;
  /** the storage new copies go to */
  provider: OffsiteProvider;
  /** the chosen storage's settings are filled in (for S3: address, bucket, access key ID and secret) */
  configured: boolean;
  /** enabled and configured: backups are being copied */
  active: boolean;
  /** where copies go, as people read it (bucket/folder, user@host:folder, the folder's address...), never a secret */
  location: string | null;
  endpoint: string | null;
  other_stages: boolean;
  kinds: string[];
  /** PEM; null before off-site copies were first switched on */
  public_key: string | null;
  /** SHA256:<hex of the DER public key> */
  fingerprint: string | null;
  last_scan: { at: number; found: number; missing: number } | null;
}

export type OffsiteStatus = "uploading" | "stored" | "verifying" | "verified" | "failed";

export interface OffsiteCopy {
  /** <instance>__<stamp>__<kind> */
  id: string;
  instance: string;
  stage: string | null;
  kind: BackupKind;
  stamp: string;
  /** when the backup was taken (seconds) */
  created: number | null;
  status: OffsiteStatus;
  /** why it failed, or why its last check could not finish */
  reason: string | null;
  size: number;
  files: { name: string; db: string | null; size: number | null }[];
  /** the storage it is in (copies made before the storage was changed stay in the earlier one) */
  provider: OffsiteProvider;
  location: string;
  uploaded_at: number | null;
  verified_at: number | null;
  /** the fingerprint of the key it was last verified with */
  verified_with: string | null;
  /** the job that last copied or checked it */
  job: string | null;
  /** found by reading the bucket's list (after a rebuild) rather than copied by this panel */
  found_in_bucket: boolean;
}

export interface Backup {
  file: string;
  instance: string;
  db: string;
  stamp: string;
  kind: BackupKind;
  size: number;
  created: number;
  /** from the backup's manifest.json; null when it does not say */
  version: string | null;
  /** the Odoo series the database belongs to ("17.0"): it only goes into an instance of the same series */
  series: string | null;
  edition: "community" | "enterprise" | null;
  /** the commit the instance's code was at, from the manifest */
  revision?: string | null;
  /** given with a manual backup */
  comment?: string | null;
  /** its instance is in production: deleting it asks for the production confirmation and "Confirm it's you" */
  production?: boolean;
  /** why deleting it by hand would be refused (web/v1/backups.py), or null */
  delete_refusal?: BackupDeleteRefusal | null;
}

/** A backup (or an off-site copy) kept from deletion by hand: the newest of its instance, or younger than
 *  BACKUP_DELETE_PROTECT_HOURS ("hours", and from when it can be deleted, "deletable_at"). */
export interface BackupDeleteRefusal {
  code: "backup_newest" | "backup_too_new";
  detail: string;
  hours?: number;
  deletable_at?: string;
}

/** A backup as an instance lists it. */
export interface InstanceBackup {
  file: string;
  kind: BackupKind;
  database: string;
  size_bytes: number;
  created_at: string;
  /** the commit the instance's code was at (recorded since backups have it) */
  revision?: string | null;
  /** given with a manual backup */
  comment?: string | null;
}

export interface DeployKey {
  repo: string;
  spelling: string;
  public_key: string;
  created: number;
  github_url: string;
}

/** Instant updates of a repository: its own webhook, and whether its push messages arrive (GET /push-messages). */
export interface PushRepository {
  repo: string;
  name: string;
  set_up: boolean;
  address: string | null;
  address_changed: boolean;
  state: "off" | "waiting" | "ready" | "working" | "missed" | "failing";
  via: "repository" | "app" | "shared" | null;
  last_push: { at: number; branch: string } | null;
  last_refused: { at: number; reason: string } | null;
  missed: { at: number; branch: string } | null;
  /** what is left of a guided setup that was begun (Connect a repository); null: nothing */
  setup: "github" | "key" | "messages" | null;
  connected_by: "github-app" | "deploy-key" | "public";
  /** the GitHub App tells the panel about this repository's pushes: it needs no webhook of its own */
  app_tells: boolean;
  check_minutes: number;
  page_url: string;
  status: "connected" | "unfinished" | "attention";
  /** why it needs attention: GitHub refuses the code, messages are refused or missed, or the panel's address changed */
  problem: "unread" | "refused" | "missed" | "address" | null;
}

/** Connecting one repository, step by step (POST and GET /repository-setup). */
export interface RepositorySetup {
  repo: string;
  name: string;
  way: "github" | "key" | null;
  /** choose a way; github, key: the panel cannot read the code that way yet; messages: pushes do not arrive at once */
  step: "choose" | "github" | "key" | "messages" | "done";
  started: boolean;
  /** what GitHub said when it was asked just now */
  reading: { ok: boolean; reason: string | null } | null;
  github: {
    action: "ready" | "choose" | "install" | "resume" | "create" | "ask" | "elsewhere" | "missing" | "unknown";
    url: string;
    possible: boolean;
    app_owner: string | null;
    owner_type: "Organization" | "User" | null;
    public: boolean;
  } | null;
  /** pushes arrive at once */
  instant: boolean;
  key: { public_key: string; page_url: string } | null;
  messages: PushRepository & { new_page_url: string; address_public: boolean; secret?: string };
}
export interface RepositorySetupMeta {
  /** how often an open page asks by itself (0: never), and for how long */
  check_seconds: number;
  check_minutes: number;
}

/** The answer that shows a repository's secret, once: setting it up, or a new secret. */
export interface PushSecret extends PushRepository {
  address: string;
  secret: string;
  new_page_url: string;
}

export interface AuditEntry {
  ts: number;
  user: string;
  ip: string | null;
  event: string;
  ok: boolean;
  instance?: string;
  detail?: string;
  /** the account the entry is about (its user name, or the e-mail address of an invitation), when there is one */
  target?: string;
  /** the project and branch the entry is about, when there is one */
  project?: string;
  branch?: string;
  /** done by Sudoo.sh support through support access */
  support?: boolean;
  /** picture_url of the account `user` (null: none) */
  picture_url?: string | null;
}

/** GET /audit/facets: what the audit log's filters can offer. */
export interface AuditFacets {
  users: string[];
  events: string[];
  projects: { id: string; name: string }[];
  /** AUDIT_EXPORT_MAX_ROWS */
  export_max_rows: number;
}

export interface GitHubInstallation {
  id: number;
  account: string;
  account_type: "User" | "Organization" | string;
  repository_selection: "all" | "selected" | string;
  settings_url: string;
  suspended: boolean;
  added: number;
}

export interface GitHubApp {
  id: number;
  slug: string;
  name: string;
  client_id: string;
  html_url: string;
  owner: { login: string; type: string };
  created: number;
  hook_url: string | null;
  settings_url: string;
  install_url: string;
  /** anybody can install it (only installations the panel accepted count); else only the account that owns it */
  public: boolean;
  /** why somebody who only manages a repository cannot install it: "private", or a permission only an owner may give */
  only_owners: string[];
  installations: GitHubInstallation[];
}

export interface GitHubAppState {
  connected: boolean;
  app: GitHubApp | null;
  trigger_running: boolean;
  expected_hook_url: string | null;
  deploy_keys: number;
}

export interface GitHubRepository {
  full_name: string;
  url: string;
  /** null: not known (GitHub tells it only through the GitHub App) */
  private: boolean | null;
  default_branch: string | null;
  description: string;
  pushed_at: string | null;
  account: string;
  connected_by: PushRepository["connected_by"];
  status: PushRepository["status"];
  /** the caller may finish or change the connection */
  can_connect: boolean;
  /** the project that uses it already */
  project: { id: string; name: string } | null;
}

export interface RepoAccess {
  repositories: {
    url: string;
    role: "main" | "submodule";
    ok: boolean;
    problem: string | null;
    via?: "deploy-key" | "github-app" | "public";
    /** owner/name, for creating a deploy key */
    repo?: string | null;
    /** what keeps the GitHub App from this repository and where to fix it; url is a panel path when it starts with "/" */
    fix?: { reason: string; url: string; label: string } | null;
  }[];
  all_ok: boolean;
}

// ---------------------------------------------------------------- plugins and the marketplace (docs/MARKETPLACE.md)

export interface Publisher {
  name: string;
  slug: string;
  verified: boolean;
  official: boolean;
}

export interface PricePlan {
  id: string;
  kind: "monthly" | "yearly" | "fixed_term" | "one_time";
  price_cents: number;
  currency: string;
  period_days: number | null;
  interval: "month" | "year" | "days" | null;
  perpetual: boolean;
  monthly_equivalent_cents: number | null;
  savings_percent: number | null;
}

export interface PluginVersionInfo {
  version: string;
  min_sudoo_version?: string;
  max_sudoo_version?: string | null;
  published_at?: string | null;
}

export type CatalogAction = "install" | "update" | "installed" | "buy" | "renew" | "incompatible" | "coming_soon";

/** One plugin of GET /marketplace/catalog: the hub's catalogue for this panel. */
export interface CatalogPlugin {
  id: string;
  name: string;
  description: string;
  /** The Arabic name and text, when the publisher gave them. */
  name_ar?: string | null;
  description_ar?: string | null;
  type: string;
  /** null while the plugin is announced only (action "coming_soon"): it has no price yet. */
  tier: "free" | "paid" | null;
  tags: string[];
  icon_url?: string | null;
  avg_rating: number;
  rating_count?: number;
  install_count: number;
  publisher: Publisher | null;
  countries?: string[];
  languages?: string[];
  odoo_versions?: string[];
  local?: boolean | null;
  requires: { id: string; version: string | null }[];
  plans: PricePlan[];
  latest_version: PluginVersionInfo | null;
  compatible_version: PluginVersionInfo | null;
  installed_version: string | null;
  license: { state: string; expires_at: string | null; grace_until: string | null; perpetual?: boolean } | null;
  action: CatalogAction;
}

/** GET /marketplace/recommendations: a plugin the hub suggests, and why. */
export interface Recommendation {
  plugin: Omit<
    CatalogPlugin,
    "plans" | "latest_version" | "compatible_version" | "installed_version" | "license" | "action"
  >;
  score: number;
  reasons: string[];
}

/** GET /marketplace/catalog/<id>: the plugin's public page. */
export interface CatalogPluginDetail {
  id: string;
  homepage?: string | null;
  permissions: string[];
  plans?: PricePlan[];
}

export interface Billing {
  payments_enabled: boolean;
  linked: boolean;
  account_name: string | null;
  can_buy: boolean;
  reason: "payments_disabled" | "link_required" | "fingerprint_mismatch" | "installation_suspended" | null;
  currency: string;
  manage_url: string | null;
}

export type LicencePhase =
  "active" | "perpetual" | "expiring" | "grace" | "ended" | "no_lease" | "withheld" | "unlicensed";

export interface InstalledPlugin {
  id: string;
  name: string;
  version: string;
  type: string | null;
  tier: "free" | "paid";
  description: string;
  /** as the store gives it, through the panel (missing from older panels) */
  icon_url?: string | null;
  publisher: Publisher | null;
  permissions: string[];
  enabled: boolean;
  status: "active" | "disabled" | "modified" | "blocked" | "withheld" | "switched_off" | "unlicensed";
  loaded: boolean;
  restart_pending: boolean;
  licence: {
    state: string | null;
    standing: string | null;
    expires_at: string | null;
    grace_until: string | null;
    run_until: string | null;
    perpetual: boolean;
    phase: LicencePhase | null;
  } | null;
  latest_version: string | null;
  update_available: boolean;
  installed_at: string | null;
  installed_by: string | null;
}

/** One effect of GET /visual-effects: installed, or offered by the marketplace. */
export interface VisualEffectItem {
  id: string;
  name: { en: string; ar: string };
  version: string | null;
  publisher: Publisher | null;
  tier: "free" | "paid";
  installed: boolean;
  on: boolean;
  status: "showing" | "off" | "not_allowed" | "refused" | "out_of_season" | "behind" | "available" | "marketplace";
  show: "dates" | "always";
  strength: number;
  /** its description, checked by the panel; null when it is not known before installing */
  effect: Effect | null;
  images: Record<string, string>;
}

/** One colour plugin of GET /colours: installed, or offered by the marketplace. */
export interface ColoursItem {
  id: string;
  name: { en: string; ar: string };
  version: string | null;
  publisher: Publisher | null;
  tier: "free" | "paid";
  installed: boolean;
  on: boolean;
  status: "showing" | "off" | "not_allowed" | "refused" | "behind" | "available" | "marketplace";
  /** its strength in each theme, in percent */
  dark: number;
  light: number;
  /** its description, checked by the panel; null when it is not known before installing */
  colours: Colours | null;
}

/** One setting of a plugin, as its manifest declares it; a secret says only whether it is saved. */
export interface PluginSetting {
  key: string;
  type: "string" | "integer" | "number" | "boolean" | "secret" | "choice";
  label: string;
  label_ar: string | null;
  description: string;
  description_ar: string | null;
  choices: string[];
  minimum: number | null;
  maximum: number | null;
  max_length: number;
  required: boolean;
  editable: boolean;
  default: string | number | boolean | null;
  value: string | number | boolean | null;
  is_set: boolean | null;
  /** a secret whose saved value was only for requests to an address: the plugin does not get it until it is entered
   *  again (missing from older panels) */
  ask_again?: boolean;
}

/** Where a plugin's requests go, and with which credential: what an administrator approves. */
export interface PluginDestination {
  host: string;
  port: number;
  paths: string[];
  /** the key of the secret setting that is sent with each request */
  secret: string | null;
  /** the header it is sent in, and the text before it (missing from older panels) */
  header?: string;
  prefix?: string;
}

/** GET /plugins/<id>/settings: everything an administrator decides about an installed plugin. */
export interface PluginSettingsPage {
  id: string;
  name: string;
  settings: PluginSetting[];
  projects: { all: boolean; projects: string[] };
  hosts: (PluginDestination & {
    name: string;
    purpose: string;
    purpose_ar: string;
    approved: boolean;
    fingerprint: string;
    /** it was approved, and changed since; `was` is what was approved, null when that is not known */
    changed?: boolean;
    was?: PluginDestination | null;
  })[];
  missing: string[];
  ready: boolean;
}

/** One question to "Ask AI" (core: ask_ai/service.py). */
export interface AskAiQuestion {
  id: string;
  project: string;
  branch: string;
  kind: "build" | "check" | "instance";
  target: string;
  user: string;
  question: string;
  language: "en" | "ar";
  status: "running" | "done" | "stopped" | "failed";
  /** why it stopped or failed, a code; null when it is done or stopped by itself with an answer */
  reason: string | null;
  step: string;
  started_at: string;
  finished_at: string | null;
  answer?: {
    outcome: "found" | "not_found" | "stopped";
    summary: string;
    cause: string;
    fix: string;
    patch: string;
    confidence: "low" | "medium" | "high" | "";
    files: { path: string; line: number | null; note: string }[];
    lines: { number: number; note: string }[];
  } | null;
  usage?: { input_tokens: number; output_tokens: number } | null;
}

export interface AskAiState {
  available: boolean;
  reason: string | null;
  helper: string | null;
  sent_to: string[];
  latest: AskAiQuestion | null;
}

export interface AskAiUsage {
  plugin: string;
  name: string;
  month: string;
  questions: number;
  questions_limit: number;
  tokens: number;
  input_tokens: number;
  output_tokens: number;
  tokens_limit: number;
}

export interface PluginNotice {
  plugin: string | null;
  kind: string;
  level: "info" | "warning" | "danger";
  text: string;
  date: string | null;
}

/** GET /health: what is wrong with the panel right now (administrators). */
export interface PanelProblem {
  kind: "config" | "plugin" | "startup" | "background" | string;
  key: string;
  title: string;
  detail: string;
  level: "warning" | "danger";
  since: string | null;
  last: string | null;
  count: number;
}

export interface FailedPlugin {
  group: string;
  name: string;
  label: string;
  failures: number;
  stage: "load" | "call" | null;
  error: string;
  disabled: boolean;
  since: string | null;
  last: string | null;
}

export interface PanelHealth {
  status: "ok" | "degraded";
  problems: PanelProblem[];
  plugins: FailedPlugin[];
}

export interface MarketplaceStatus {
  enabled: boolean;
  /** MARKETPLACE_RECOMMENDED_ABOVE (missing from older panels: 6) */
  recommended_above?: number;
  hub_url: string;
  installation_id: string | null;
  registered: boolean;
  reachable: boolean | null;
  error: string | null;
  error_code: string | null;
  hub_status: string | null;
  hub_keys: string[];
  flags: string[];
  linked: { account_name: string | null; linked_at?: string | null } | null;
  key_revoked_at: string | null;
  removing_paid_plugins: boolean;
  last_heartbeat_at: string | null;
  next_heartbeat_at: string | null;
  lease_expires_at: string | null;
  lease_valid: boolean;
  lease_ending_soon: boolean;
}

/** A checkout session: the account owner pays it on app.sudoo.sh (`url`); the panel never charges anything. */
export interface CheckoutSession {
  id: string;
  plugin_id: string | null;
  plugin_name: string | null;
  plan_id: string | null;
  plan_kind: string | null;
  plan: PricePlan | null;
  amount_cents: number | null;
  currency: string | null;
  status: "open" | "processing" | "checkout_required" | "succeeded" | "expired" | "cancelled" | "failed" | null;
  method: "saved_card" | "checkout" | null;
  reason: string | null;
  url: string | null;
  expires_at: string | null;
  receipt_number: string | null;
  requested_by: { name: string | null; email: string | null };
  created_at: string | null;
  completed_at: string | null;
}

export interface Receipt {
  id: string;
  kind: "receipt" | "credit_note";
  number: string;
  issued_at: string | null;
  plugin_id: string | null;
  plugin_name: string | null;
  plan_kind: string | null;
  payment_kind: "purchase" | "renewal" | null;
  total_cents: number;
  currency: string;
  requested_by_name: string | null;
}

// ---------------------------------------------------------------- custom domains (GET /instances/<name>/domains)

export type DomainStatus = "waiting_dns" | "issuing" | "active" | "renewing" | "expiring" | "failed";

export interface DnsRecord {
  type: "CNAME" | "A" | "AAAA";
  name: string;
  value: string;
}

export interface CustomDomain {
  domain: string;
  primary: boolean;
  status: DomainStatus;
  reason: string | null;
  tls: "acme" | "external";
  dns_records: DnsRecord[];
  addresses: string[];
  added_at: string | null;
  added_by: string | null;
  checked_at: string | null;
  next_check_at: string | null;
  renews_at: string | null;
  certificate: { issued_at: string | null; expires_at: string | null; issuer: string | null; staging: boolean } | null;
  url: string | null;
  /** The server the domain moved here from with its instance (several servers), or null. */
  moved_from?: string | null;
  /** Its DNS does not point at this server yet: `reason` says where to point it, `dns_records` are this server's. */
  dns_pending?: boolean;
}

export interface Domains {
  mode: "off" | "acme" | "external";
  limit: number;
  default_url: string | null;
  target: { host: string; record_type: "CNAME" | "A" | "AAAA" } | null;
  exposure: string;
  listener_error: string | null;
  authority: "production" | "staging" | "custom";
  domains: CustomDomain[];
  managed?: boolean;
  premium?: string | null;
}

// ---------------------------------------------------------------- web shell (GET /api/v1/instances/<name>/shell)

export type ShellTarget = "shell" | "odoo-shell" | "psql" | "console" | "database";
export type ShellChoice =
  { allowed: true; user: string; recorded: boolean } | { allowed: false; code: string; reason: string };
export interface ShellOptions {
  enabled: boolean;
  production: boolean;
  running: boolean;
  status: string;
  /** what this instance has to open; which ones depends on what it runs */
  targets: Partial<Record<ShellTarget, ShellChoice>>;
  root: { allowed: true; recorded: boolean } | { allowed: false; code: string; reason: string };
  limits: { idle_minutes: number; max_minutes: number; per_user: number; per_instance: number };
  open: number;
  open_mine: number;
}
export interface ShellTicket {
  ticket: string;
  expires_in: number;
  socket: string;
  protocol: string;
  target: ShellTarget;
  container: string;
  container_user: string;
  root: boolean;
  production: boolean;
  recorded: boolean;
}
/** An open or past shell (GET /api/v1/shells, super admins) */
export interface ShellSession {
  id: string;
  instance: string;
  target: ShellTarget;
  container_user: string;
  root: boolean;
  production: boolean;
  user: string;
  ip: string | null;
  started_at: string;
  ended_at: string | null;
  duration_seconds: number | null;
  reason: string | null;
  recorded: boolean;
  /** a recording can be played */
  recording: boolean;
  open: boolean;
}
/** asciicast v2: seconds since the start, "o" output, "r" new size, "m" a note; "i" (input) only in recordings made by
 *  3.10.3 and earlier: what is typed is no longer recorded */
export type ShellEvent = [number, "o" | "i" | "r" | "m", string];
export interface ShellRecording {
  session: ShellSession | null;
  header: { version: number; width: number; height: number; timestamp: number; title?: string };
  events: ShellEvent[];
}

/** GET /help: what the help panel shows besides its own texts. */
export interface HelpInfo {
  version: string;
  docs_url: string;
  support: { kind: "hub" | "link" | "email" | "none"; url: string | null; name?: string };
}

/** One e-mail caught from a staging or development instance (GET /instances/<name>/mail). */
export interface CaughtMail {
  id: string;
  /** seconds since 1970 */
  received_at: number;
  subject: string;
  from: string;
  to: string[];
  cc: string[];
  mail_from: string;
  rcpt_to: string[];
  date: string;
  size: number;
  has_html: boolean;
  attachments: number;
  snippet: string;
}

export interface CaughtMailAttachment {
  index: number;
  filename: string;
  content_type: string;
  size: number;
}

export interface CaughtMailDetail extends CaughtMail {
  headers: [string, string][];
  text: string;
  attachment_list: CaughtMailAttachment[];
  /** the demo only: the HTML itself (the real panel serves it on its own address, for a sandboxed frame) */
  html?: string;
}

export interface CaughtMailMeta {
  total: number;
  count: number;
  limit: number;
  offset: number;
  catcher: { running: boolean; exists: boolean };
  usage: { messages: number; bytes: number };
  limits: { retention_days: number; max_messages: number; max_mb: number; max_message_mb: number };
  release: boolean;
}

/** GET /plan: the panel's Sudoo.sh plan from the hub's signed licence (src/sudoo/entitlements.py) */
export interface PlanStatus {
  plan: string;
  /** hub: heard recently; grace: the hub cannot be reached, the last licence still applies; expired: no new
   *  production until the hub is heard again; unlinked / default: the Free plan of the licence */
  source: "hub" | "grace" | "expired" | "unlinked" | "default";
  linked: boolean;
  account_name: string | null;
  received_at: string | null;
  valid_until: string | null;
  entitlements: {
    max_production_branches: number | null;
    max_servers: number | null;
    /** Additional servers joined to this panel (the main server is never counted); absent or unknown on an older hub. */
    max_additional_servers?: number | null;
    additional_servers_known?: boolean;
    max_projects: number | null;
    teams: boolean;
    features: { per_project_access: boolean; custom_domains: boolean; offsite_backups: boolean; selling?: boolean };
    support_level: string;
    addons: Record<string, number>;
    period?: string;
    renews_at?: string | number;
    trial_plan?: string | null;
  };
  production_withheld: string | null;
  banned: boolean;
  over_limit: string[];
  usage: {
    servers: number;
    additional_servers?: number;
    projects: number;
    production_branches: number;
    production_branch_names: string[];
    instances_by_stage: Record<Stage, number>;
  };
  production_refusal: string | null;
  /** after a downgrade: the production branches the account keeps (null: no choice to apply) */
  production_keep: string[] | null;
  /** the production branches that are not kept and become development branches */
  leaving_production: string[];
  links: { pricing: string; account: string; keep: string };
  checked_at: string | null;
  /** linking the panel to a Sudoo.sh account within LINK_DEADLINE_DAYS of its first run (src/sudoo/link_deadline.py);
   *  null for everyone but super admins and administrators */
  link_deadline: LinkDeadline | null;
}

export interface LinkDeadline {
  linked: boolean;
  first_run: string;
  deadline_days: number;
  deadline: string;
  /** started days left (1 on the last day); 0 once linked or past the deadline */
  days_left: number;
  /** the deadline passed while unlinked: no new instances, no moves to production, no updates */
  restricted: boolean;
}

export type UpgradeMethod = "enterprise" | "openupgrade";
export type UpgradeState =
  "checked" | "testing" | "tested" | "test_failed" | "promoting" | "promoted" | "promotion_failed" | "rolled_back";
export type UpgradeModuleStatus = "ready" | "version_mismatch" | "unknown_version" | "not_installable" | "missing";
export interface UpgradeFinding {
  code: string;
  text: string;
}
/** The pre-check of an upgrade (POST /instances/<name>/upgrade/check) */
export interface UpgradeReport {
  instance: string;
  from_version: string;
  target: string;
  edition: "community" | "enterprise";
  method: UpgradeMethod;
  repository: string | null;
  branch: string | null;
  branch_exists: boolean | null;
  installed: string[];
  installed_count: number;
  modules: { name: string; version: string; target_version: string | null; status: UpgradeModuleStatus }[];
  warnings: UpgradeFinding[];
  blocking: UpgradeFinding[];
  checked_at: string | null;
}
/** GET /instances/<name>/upgrade: the database upgrade of an instance to a newer Odoo version */
export interface Upgrade {
  instance: string;
  /** days an upgrade rehearsal's temporary instance is kept (UPGRADE_REHEARSAL_KEEP_DAYS; missing from older panels) */
  rehearsal_keep_days?: number;
  from_version: string;
  edition: "community" | "enterprise";
  method: UpgradeMethod;
  allowed: boolean;
  targets: string[];
  next: string | null;
  skips_versions: boolean;
  terms_url: string | null;
  openupgrade_source: string | null;
  refusal: string | null;
  state: UpgradeState | null;
  target: string | null;
  branch: string | null;
  report: UpgradeReport | null;
  checked_at: string | null;
  staging: string | null;
  tested_at: string | null;
  test_job: string | null;
  promotion: {
    job?: string;
    at?: string | null;
    by?: string;
    target?: string;
    backup?: string[];
    rollback_until?: string | null;
    finished_at?: string | null;
    rolled_back_at?: string | null;
    rolled_back_by?: string;
    reason?: string | null;
  } | null;
  rollback_open: boolean;
  rollback_minutes: number;
  history: { at: string | null; user: string; event: string; detail: string }[];
}

/** Support access (GET /support-access, src/sudoo/web/v1/support_access.py). */
export type SupportLevel = "view" | "admin" | "admin_shell";
export interface SupportSession {
  id: string;
  grant_id: string;
  staff_name: string;
  opened_at: string | null;
  expires_at: string | null;
}
export interface SupportGrant {
  id: string;
  level: SupportLevel;
  scope: { all: boolean; projects: { id: string; name: string }[]; instances: string[] };
  ticket: string | null;
  hours: number | null;
  created_by: string | null;
  created_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
  revoked_by: string | null;
  state: "active" | "withdrawn" | "expired";
  sessions: SupportSession[];
}
export interface SupportOverview {
  enabled: boolean;
  unavailable: "off" | "not_connected" | null;
  max_hours: number;
  durations: number[];
  levels: SupportLevel[];
  shell_enabled: boolean;
  grants: SupportGrant[];
  sessions: SupportSession[];
  channel: { last_ok: string | null; error: string | null };
}
export interface SupportStatus {
  connected: boolean;
  sessions: SupportSession[];
  active_grants: number;
  can_end: boolean;
}

// ---------------------------------------------------------------- promotion (web/v1/promotion.py)

export type CheckStatus = "ok" | "warning" | "blocked";
export type CheckKey = "build" | "ci" | "backup" | "modules" | "migrations" | "odoo" | "version" | "lock" | "capacity";

export interface ModuleVersion {
  name: string;
  version: string;
}
export interface ModuleChange {
  name: string;
  from: string;
  to: string;
  /** how the version changed; "unknown" when GitHub answered without the manifests */
  bump: "up" | "down" | "same" | "unknown";
}
export interface ModuleChanges {
  added: ModuleVersion[];
  removed: ModuleVersion[];
  changed: ModuleChange[];
  /** false: found from the changed paths only, without versions */
  known: boolean;
}
export interface PendingMigration {
  module: string;
  version: string;
  scripts: string[];
}

/** One item of the pre-promotion checklist, with what it found */
export interface CheckItem {
  key: CheckKey;
  status: CheckStatus;
  text: string;
  build?: {
    id: string;
    status: string;
    at: number | string | null;
    commit: { sha: string; subject?: string } | null;
    tests: Record<string, unknown> | null;
  };
  backup?: { file: string; created: number } | null;
  instance?: string;
  max_hours?: number;
  busy?: boolean;
  modules?: ModuleChanges;
  app?: AppChange;
  ahead?: number | null;
  behind?: number | null;
  migrations?: PendingMigration[];
  branch_series?: string[];
  production_series?: string[];
  branches?: string[];
  /** the "ci" item: the CI results of the latest build's commit (repository guard) */
  ci?: { state: string; total?: number; failed?: number; pending?: number; url?: string } | null;
}

/** GET /projects/<id>/branches/<branch>/promotion-check */
export interface PromotionCheck {
  branch: string;
  /** "move": the branch becomes production; "merge": it is merged into production's branch (no capacity item) */
  mode: "move" | "merge";
  production: { branch: string | null; instance: string | null };
  items: CheckItem[];
  blocked: CheckKey[];
  /** red items stop the move into production (PROJECT_PROMOTION_BLOCKS) */
  blocking: boolean;
  compare: {
    ahead: number;
    behind: number;
    files_changed: number;
    github_url: string;
    source: "git" | "github";
  } | null;
  checked_at: string | null;
}

export interface CompareCommit {
  sha: string;
  full_sha: string;
  subject: string;
  author: string;
  when: string;
}

/** GET /projects/<id>/compare?base=&head= */
export interface BranchCompare {
  ahead: number;
  behind: number;
  commits: CompareCommit[];
  files_changed: number;
  modules: ModuleChanges;
  migrations: PendingMigration[];
  source: "git" | "github";
  base: { branch: string; sha: string };
  head: { branch: string; sha: string };
  github_url: string;
  app?: AppChange;
  odoo_series: string;
}

export type RefreshFrequency = "off" | "daily" | "weekly";

/** GET/PUT /projects/<id>/staging-refresh */
export interface StagingRefresh {
  frequency: RefreshFrequency;
  /** "HH:MM" in the panel's time zone */
  time: string;
  /** 0 Monday to 6 Sunday */
  weekday: number;
  /** empty: every staging branch */
  branches: string[];
  last_run: string | null;
  next_run: string | null;
  changed_by?: string | null;
}
export interface StagingRefreshMeta {
  branches: { name: string; instances: string[] }[];
  timezone?: string;
}
export interface StagingRefreshRun {
  started: string[];
  skipped: { instance: string; reason: string }[];
}

export type ProjectMoveState = "planned" | "running" | "done" | "rolled_back" | "needs_attention" | "cancelled";
export type ProjectMoveStepState = "pending" | "moving" | "moved" | "moving_back" | "back" | "failed";

/** GET /projects/<id>/move: one move of the whole project to another server */
export interface ProjectMove {
  id: string;
  project: string;
  source: string;
  target: string;
  state: ProjectMoveState;
  error: string | null;
  actor: string | null;
  start_at: string | null;
  steps: { instance: string; stage: string; state: ProjectMoveStepState; error: string | null }[];
}
export interface ProjectMoveMeta {
  enabled: boolean;
  servers: ServerChoice[];
  /** the servers the project's instances run on now (more than one: it cannot be moved) */
  current: string[];
  max_instances: number;
}

export type PreviewStatus = "creating" | "building" | "ready" | "failed" | "deleted" | "refused";

/** GET /projects/<id>/previews: one pull request's preview */
export interface Preview {
  number: number;
  title: string;
  url: string;
  branch: string;
  repository: string;
  fork: boolean;
  head_sha: string | null;
  instance: string | null;
  instance_exists: boolean;
  /** the branch's instance existed before the pull request: it is not deleted with it */
  existing: boolean;
  status: PreviewStatus;
  reason: string | null;
  commented: boolean;
  opened_at: string | null;
}
export interface PreviewsMeta {
  enabled: boolean;
  limit: number;
  forks: boolean;
  app_connected: boolean;
  can_comment: boolean;
  created: number;
}

// ---------------------------------------------------------------- code profiler (web/v1/profiler.py)

/** A recording being made: preparing (image, checks), recording, saving. */
export interface ProfilerRun {
  id: string;
  phase: "preparing" | "recording" | "saving";
  minutes: number;
  user: string;
  started_at: string;
  recording_since: string | null;
  ends_at: string;
  stopping: boolean;
  production: boolean;
}
export interface ProfileRecording {
  id: string;
  user: string;
  minutes: number;
  seconds: number;
  samples: number;
  threads: number;
  rate: number;
  size: number;
  started_at: string;
  ended_at: string;
  stopped_early: boolean;
  production: boolean;
  links: { self: string; download: string };
}
export interface ProfilerState {
  enabled: boolean;
  production: boolean;
  production_allowed: boolean;
  running: boolean;
  status: string;
  max_minutes: number;
  keep: number;
  rate: number;
  current: ProfilerRun | null;
  last_error: { message: string; code: string; at: number } | null;
  recordings: ProfileRecording[];
}
/** A node of the flame graph: name, where (file:line), samples, children. */
export interface ProfileNode {
  n: string;
  w?: string;
  v: number;
  c?: ProfileNode[];
}
export interface ProfileTree {
  total: number;
  seconds: number;
  threads: { name: string; samples: number }[];
  root: ProfileNode;
  top: { name: string; where: string; self: number; total: number }[];
}
export type ProfileDetail = ProfileRecording & { tree: ProfileTree };

// ---------------------------------------------------------------- GitHub link checks (repos/github_check.py)

export type GitHubCheckStatus = "ok" | "warning" | "error" | "skipped";
export interface GitHubCheck {
  id: "repository" | "installation" | "permissions" | "webhook" | "submodules";
  status: GitHubCheckStatus;
  message: string;
  fix: { url: string; label: string } | null;
}
export interface GitHubCheckResult {
  status: "ok" | "warning" | "error";
  checks: GitHubCheck[];
  checked_at: string;
}

/** A module of a repository's branch (GET /repositories/modules): its folder holds a __manifest__.py. */
export interface RepositoryModule {
  name: string;
  title: string;
  summary: string;
  application: boolean;
  path: string;
  /** the submodule it comes from, or null for the repository's own */
  submodule: string | null;
}

export interface RepositoryModules {
  repository: string;
  branch: string;
  commit: string;
  modules: RepositoryModule[];
  problems: string[];
}

/** A standard Odoo app offered by the module picker (GET /odoo-apps). */
export interface OdooApp {
  name: string;
  title: string;
  enterprise: boolean;
  /** several versions asked for: the ones that lack the app (empty: all have it) */
  missing_in?: string[];
}

// ---------------------------------------------------------------- first-run setup wizard (web/v1/setup_wizard.py)
// (Engine, "docker" | "kubernetes", is declared with the instances above)

/** The three questions that choose the engine: more servers later, stronger separation, a team runs it. */
export interface SetupNeeds {
  grow: boolean | null;
  separation: boolean | null;
  team: boolean | null;
}
export type SetupStep = "welcome" | "server" | "address" | "email" | "github" | "account" | "admin" | "done";

export interface DockerNetworking {
  live_restore: boolean | null;
  address_pools: "built_in" | "custom" | "not_reported" | "unknown";
}

/** GET /setup/server-check: what this server has and the engine recommended for it (read only). */
export interface ServerCheck {
  docker_networking?: DockerNetworking;
  memory_mb: number;
  processors: number;
  disk_free_gb: number;
  system: { name: string; id: string; version: string };
  virtualisation: { name: string; kind: "none" | "vm" | "container" | "unknown"; from_installer: boolean };
  ports: Record<"80" | "443", { free: boolean; sudoo: boolean }>;
  needs: SetupNeeds;
  recommendation: {
    fits: boolean;
    recommended: Engine;
    default: Engine;
    reason: string;
    reason_code: "minimum" | "grow" | "separation" | "unanswered" | "team" | "one";
    reasons: string[];
    beta: boolean;
  };
  /** the minimum for Kubernetes (k3s's own plus room for Odoo); "measured" false while they are placeholders */
  figures: {
    min_cpus: number;
    min_memory_mb: number;
    k3s_min_memory_mb: number;
    odoo_room_memory_mb: number;
    measured: boolean;
    source: string;
  };
  engine: { current: Engine; wanted: Engine | null; available: Engine[]; switch_command: string };
  checked_at: number;
}

/** GET /setup/draft: the wizard's choices so far; nothing of it is applied before the final confirm. */
export interface SetupDraft {
  step: SetupStep;
  language: "en" | "ar";
  /** what new instances can be made with */
  runs: "odoo" | "erpnext" | "both";
  engine: Engine;
  needs: SetupNeeds;
  exposure: "direct" | "proxy" | "tunnel";
  name: { kind: "server" | "domain" | "managed"; domain: string };
  mail: {
    enabled: boolean;
    host: string;
    port: number;
    security: "starttls" | "ssl" | "none";
    username: string;
    sender: string;
    password_set: boolean;
  };
  github: { connect: boolean };
  account: { link: boolean; link_code: string; company_label: string; from_install_code?: boolean };
  admin: Profile;
}

/** The "setup" part of POST /setup's answer: what the final confirm applied. */
export interface SetupResult {
  settings: string[];
  restart_needed: boolean;
  linked: { account_name: string | null } | null;
  link_error: string | null;
  github: boolean;
  engine: { chosen: Engine; current: Engine; command: string | null };
}

// ---------------------------------------------------------------- maintenance windows (src/sudoo/maintenance.py)

export type MaintenanceStatus = "proposed" | "scheduled" | "running" | "done" | "failed" | "cancelled";
export type MaintenancePreset = "tonight" | "weekend" | "default";
export interface MaintenanceItem {
  id: string;
  kind: "panel_update" | "odoo_images" | "restart" | "custom";
  scope: "panel" | "server" | "instance" | "project";
  targets: string[];
  version: string | null;
  title: { en: string; ar: string };
  reason: { en: string; ar: string };
  estimated_minutes: number;
  earliest_start: string;
  deadline: string;
  required: boolean;
  status: MaintenanceStatus;
  window: {
    start: string;
    end: string;
    source: "panel" | "client" | "account" | "default";
    chosen_by: string | null;
    chosen_at: string | null;
  } | null;
  choose_from: string | null;
  choose_until: string | null;
  presets: { id: MaintenancePreset; start: string; end: string }[];
  auto_at: string | null;
  default_start: string | null;
  instances: { name: string; stage: string; project: string | null; held: string | null }[];
  approvals: string[];
  steps: {
    name: string;
    instance?: string | null;
    stage?: string | null;
    status: string;
    job?: string | null;
    detail?: string | null;
  }[];
  detail: string | null;
  received_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  /** the client portal only: the client's projects it works on, and those closed or locked */
  projects?: { id: string; name: string }[];
  held?: string[];
}
export interface MaintenanceMeta {
  timezone: string;
  lead_minutes: number;
  default_window: string;
  default_days: string;
  tonight_time: string;
  weekend_day: string;
  reminder_hours: number[];
  client_choice: boolean;
  default_minutes: number;
  default_start: string;
  may_choose: boolean;
  confirmations?: boolean;
}
export interface PublicMaintenance {
  kind: MaintenanceItem["kind"];
  title: { en: string; ar: string };
  status: "scheduled" | "running";
  window_start: string | null;
  window_end: string | null;
}

/** An instance that was deleted (GET /deleted-instances): who deleted it, or that its lifetime ended */
export interface DeletedInstance {
  name: string;
  project: { id: string; name: string } | null;
  branch: string | null;
  stage: Stage;
  created_at: string | null;
  deleted_at: string;
  /** null when its lifetime ended */
  deleted_by: string | null;
  expired: boolean;
}

/** A request that waits for room under a running-instances limit (CAPACITY_QUEUE, GET /capacity-queue). The answer of
 *  a start or a creation that has to wait is this, not a job. */
export interface WaitingRequest {
  id: string;
  kind: "create" | "start" | "deploy";
  instance: string;
  user: string;
  charged?: string | null;
  stage: string | null;
  position: number | null;
  created_at: number;
  status: string;
}
export const isWaiting = (answer: unknown): answer is WaitingRequest =>
  typeof answer === "object" &&
  answer !== null &&
  "position" in answer &&
  "kind" in answer &&
  !("requested_by" in answer);

/** The guided move from Odoo.sh (GET /projects/<id>/odoosh-move, web/v1/odoosh_move.py) */
export type OdooshMoveState = "planned" | "running" | "done" | "cancelled";
export type OdooshStepState =
  | "waiting"
  | "file_ready"
  | "pulling"
  | "importing"
  | "imported"
  | "healthy"
  | "needs_attention"
  | "failed"
  | "skipped";
export interface OdooshStep {
  branch: string;
  /** where the branch's file is uploaded (web/v1/imports.py) */
  instance: string | null;
  stage: "development" | "staging" | "production";
  version: string | null;
  file: { upload: string; name: string; size: number; version: string | null } | null;
  state: OdooshStepState;
  error: string | null;
  health: { check: string; ok: boolean }[];
  neutralize: boolean | null;
}
/** GET /projects/<id>/odoosh-ssh (web/v1/odoosh_ssh.py): the SSH route to the person's Odoo.sh. Never the private key. */
export interface OdooshSsh {
  enabled: boolean;
  notice_accepted: boolean;
  public_key: string | null;
  panel_ip: string | null;
  commands: string[];
  branches: Record<string, { address: string | null; fingerprint: string | null; tested: boolean | null }>;
}
export interface OdooshMove {
  id: string;
  project: string;
  state: OdooshMoveState;
  edition: string;
  confirm_production: boolean;
  checklist: Record<string, boolean>;
  enterprise: { needed: boolean; ok: boolean; message: string } | null;
  error: string | null;
  actor: string | null;
  created: string | null;
  steps: OdooshStep[];
}
export interface OdooshMoveMeta {
  checklist: string[];
}

/** GET /projects/<id>/branches/create-access: whether the New branch dialog may offer Create branch. Anything but
 *  "write" keeps the git commands. */
export interface BranchCreateAccess {
  available: boolean;
  state: "write" | "read_only" | "repo_not_in_installation" | "unknown" | "off" | "no_right";
  stages: Stage[];
  /** what the Fork dialog adds to the branch's name to suggest a new one (BRANCH_FORK_SUFFIX) */
  fork_suffix?: string;
}

/** Whether the merge review may draw one of its writes (projects/merge_review.py). */
export interface MergeAction {
  available: boolean;
  state: "write" | "read_only" | "repo_not_in_installation" | "unknown" | "off" | "no_right" | "production";
  message: string;
}

/** GET /projects/<id>/merge-review?source=&target= */
/** What a change to a project's one app needs (projects/compare.py): whether its data is migrated, and because of what */
export interface AppChange {
  name: string;
  migration: "no" | "unsure" | "yes";
  reasons: { path: string; why: string }[];
  /** files with merge conflict marks left in them */
  conflicts: string[];
}

export interface MergeReview {
  /** of a project whose repository is one app, which has no modules */
  app?: AppChange;
  source: { branch: string; sha: string };
  target: { branch: string; sha: string; stage: Stage };
  ahead: number;
  behind: number;
  commits: CompareCommit[];
  files_changed: number;
  modules: ModuleChanges;
  migrations: PendingMigration[];
  mergeable: { state: "clean" | "conflicts" | "unknown" | "up_to_date"; conflicts: string[] };
  target_build: CheckItem;
  production: boolean;
  checklist: Pick<PromotionCheck, "items" | "blocked" | "blocking"> | null;
  links: { compare: string; pull_request: string };
  commands: string;
  actions: { pull_request: MergeAction; merge: MergeAction };
  rollback: string;
}
export interface MergeDone {
  merged: boolean;
  sha: string;
  message: string;
}
export interface PullRequestOpened {
  number: number;
  url: string;
}

/** GET /projects/<id>/branches/<branch>/production-switch: "Use this branch for production" */
export interface ProductionSwitchOffer {
  available: boolean;
  reason: "" | "off" | "production_already" | "no_production" | "same_branch" | "busy";
  reason_text: string;
  may: boolean;
  branch: string;
  production: { branch: string | null; instance: string | null; address: string | null };
  checklist: Pick<PromotionCheck, "items" | "blocked" | "blocking"> | null;
  maintenance: boolean;
  warning: string;
  default_branch: { url: string; steps: string[] };
}

/** GET /projects/<id>/address: the production address and whether it can be renamed */
export interface ProjectAddress {
  supported: boolean;
  reason: "" | "off" | "exposure" | "no_production";
  may: boolean;
  instance: string | null;
  address: string | null;
  label: string | null;
  suggested: string;
  domain: string | null;
  redirect_days: number;
  risks: string[];
}
export interface AddressCheck {
  ok: boolean;
  url: string | null;
  checks: { key: "name" | "dns" | "routing" | "certificate"; status: CheckStatus; text: string }[];
}
export interface AddressChanged {
  address: string;
  old_address: string | null;
  redirect_until: number | null;
  job: string;
}
/** POST /projects/<id>/branches */
export interface BranchCreated {
  branch: string;
  stage: Stage;
  base: string;
  sha: string;
  instance: string | null;
  /** what was started and from what, or why nothing was */
  instance_note: string;
  /** the start was refused (limits, capacity): Try again starts it without creating the branch twice */
  instance_retry: boolean;
}

/** GET /instances/<name>/restore-to-new: where a backup of the instance may go as a new instance. */
export interface RestoreTargets {
  available: boolean;
  reason: string | null;
  /** the name the new instance gets unless another is typed */
  name: string;
  /** the instance's own branch */
  branch: string;
  branches: { name: string; stage: Stage; problem: string | null }[];
}

/** GET /backups/keep-policy: what local backup retention keeps (BACKUP_RETENTION, BACKUP_KEEP_*). */
export interface KeepPolicy {
  retention: boolean;
  production: { daily: number; weekly: number; monthly: number };
  other: { daily: number; weekly: number; monthly: number };
  manual_days: number;
  safety_days: { production: number; other: number };
  /** BACKUP_KEEP_BEFORE_UPGRADE_DAYS: days the backups before an Odoo upgrade are kept; 0 or missing: the safety days */
  before_upgrade_days?: number;
  /** BACKUP_KEEP_WEEK_START: the day a week starts on (missing from older panels: Monday) */
  week_start?: string;
}

// ---------------------------------------------------------------- recovery, cutover, ownership, mail checks, costs

/** A build's module result (projects/module_outcome.py) */
export interface ModuleOutcome {
  state: "not_run" | "upgraded" | "failed" | "unknown";
  requested: string[];
  upgraded: string[];
  failed: string[];
  skipped: string[];
  view_errors: string[];
  schema_errors: string[];
}

/** GET /instances/<name>/restore-preview (instances/restore_preview.py) */
export interface RestorePreview {
  backup: {
    file: string;
    created: number;
    kind: string;
    instance: string;
    archive_bytes: number;
    version: string | null;
    revision: string | null;
    database_bytes: number | null;
    files_bytes: number | null;
    files: number;
    modules: string[] | null;
    module_count: number | null;
  };
  current: {
    version: string | null;
    database_bytes: number | null;
    files_bytes: number | null;
    measured_at: number | null;
    module_count: number | null;
  };
  modules: { added: string[]; removed: string[]; same: number } | null;
  preflight: {
    ok: boolean;
    reasons: string[];
    needed_bytes: number;
    free_disk_bytes: number;
    free_memory_bytes: number | null;
    min_memory_bytes: number;
    enforced: boolean;
  };
}

export interface RestoreTestResult {
  at: number;
  ok: boolean;
  source?: "local" | "offsite";
  backup?: string;
  reason?: string | null;
  checks?: Partial<Record<"database" | "login" | "modules", "ok" | "failed" | "unknown">>;
}

/** GET /instances/<name>/restore-tests (instances/restore_test.py) */
export interface RestoreTests {
  last_verified: number | null;
  last: RestoreTestResult | null;
  every_days: number;
  results: RestoreTestResult[];
  production: boolean;
}

export type CutoverStep = "downtime" | "freeze" | "final_backup" | "notify" | "verify" | "backout";

/** GET /instances/<name>/cutover (instances/cutover.py) */
export interface Cutover {
  mode: "off" | "offer" | "require";
  steps: CutoverStep[];
  valid_hours: number;
  saved: {
    operation: "upgrade" | "move";
    ticked: Partial<Record<CutoverStep, boolean>>;
    downtime_minutes: number | null;
    notes: string;
    saved_by: string;
    saved_at: number;
    complete: boolean;
  } | null;
  missing: CutoverStep[];
}

/** GET /instances/<name>/ownership (instances/ownership.py) */
export interface Ownership {
  owner: string | null;
  created_by: string | null;
  stage: Stage;
  expires_at: string | null;
  expires_text: string | null;
  timezone: string;
  warning_days: number;
  extend_max_days: number;
  extend_max_count: number;
  may_change_owner: boolean;
}

/** GET /projects/<id>/owner (projects/handoff.py) */
export interface ProjectOwner {
  owner: string | null;
  may_transfer: boolean;
  transfer: boolean;
  handoff_export: boolean;
}

/** GET /projects/<id>/staging-refresh/preview (projects/refresh_preview.py) */
export interface RefreshPreview {
  branch: string;
  source: string | null;
  source_branch: string | null;
  targets: { name: string; problem: string | null }[];
  production_backup_at: number | null;
  replaced: string[];
  kept: string[];
  neutralised: string[];
  lost: string;
  promote: string;
  refresh: string;
}

/** GET /instances/<name>/inbound-mail (mailcatcher/inbound.py) */
export interface InboundMail {
  enabled: boolean;
  reason: string | null;
  address: string | null;
}

/** GET /instances/<name>/mail-status (instances/mail_status.py) */
export interface MailStatus {
  enabled: boolean;
  days?: number;
  daily_limit?: number | null;
  measured?: boolean;
  sent?: number | null;
  failed?: number | null;
  queued?: number | null;
  sent_today?: number | null;
  last_error?: { at: number; text: string | null } | null;
}

export type SupportPart = "versions" | "changes" | "logs";

/** GET /instances/<name>/responsibility (instances/support.py) */
export interface Responsibility {
  owner: string | null;
  owner_name: string | null;
  project: string | null;
  project_admins: string[];
  support_contact: string | null;
  bundle: { available: boolean; recipient: string | null; parts: SupportPart[] };
}

/** GET /plan/readiness (plan_readiness.py) */
export interface PlanReadiness {
  plan: string | null;
  trial: boolean;
  ends_at: string | null;
  days_left: number | null;
  ended: boolean;
  notice: boolean;
  notice_days: number;
  stops: (
    { kind: "feature"; feature: string } | { kind: "production_branches" | "servers"; over: number; allowed: number }
  )[];
  export: { enabled: boolean };
}

/** GET /server/costs (costs.py) */
export interface ServerCosts {
  enabled: boolean;
  currency?: string;
  monthly_cost?: number;
  instances?: number;
  per_instance?: number | null;
  projects?: { project: string | null; name: string | null; instances: number; monthly_cost: number }[];
  comparison?: { per_environment: number; monthly_elsewhere: number; difference: number } | null;
}

/** A backup schedule: daily, or every N hours (instances/backup_schedule.py), from the least to the most often */
export type BackupScheduleValue = "daily" | "12h" | "8h" | "6h" | "4h" | "3h" | "2h" | "1h";

/** An instance's automatic backups, for the Backups tab's sentence */
export interface BackupSchedule {
  schedule: BackupScheduleValue;
  every_hours: number | null;
  daily_time: string;
  timezone: string;
  source: "server" | "project" | "branch";
  automatic: boolean;
  production: boolean;
  keep_hourly: number;
}

/** GET /projects/<id>/backup-schedule and /projects/<id>/branches/<branch>/backup-schedule */
export interface BackupScheduleSettings {
  project: string;
  server: Record<"production" | "staging" | "development", BackupScheduleValue>;
  own: BackupScheduleValue | null;
  order: BackupScheduleValue[];
  can_change: boolean;
  changed_by: string | null;
  changed_at: string | null;
  floor: BackupScheduleValue;
  /** a branch: what applies and where it comes from; a project: the same per stage */
  effective:
    { value: BackupScheduleValue; source: string } | Record<string, { value: BackupScheduleValue; source: string }>;
  branch?: string;
  stage?: string;
  ignored?: string[];
  daily_time?: string;
}

/** The last copy made to a backup storage destination */
export interface StorageLastCopy {
  ok: boolean;
  file: string | null;
  instance: string | null;
  error: string | null;
  reason: "full" | "unreachable" | "error" | null;
  at: string | null;
}

/** GET /backup-storage */
export interface BackupStorageOverview {
  entitled: boolean;
  encrypt: boolean;
  bandwidth_kbps: number;
  kinds: string[];
  keep_days: number;
  destinations: { name: string; label: string; last: StorageLastCopy | null }[];
  available: string[];
}

/** A copy kept in a backup storage destination (GET /backup-storage/<name>/copies) */
export interface StorageCopy {
  file: string;
  instance: string;
  database: string;
  kind: BackupKind;
  size_bytes: number;
  created_at: string;
  encrypted: boolean;
  destination: string;
  production?: boolean;
  delete_refusal?: BackupDeleteRefusal | null;
}

/** POST /backup-storage/<name>/test and /copies/<file>/verify */
export interface StorageCheck {
  ok: boolean;
  steps?: string[];
  sha256?: string | null;
  size?: number | null;
  error: string | null;
  reason: "full" | "unreachable" | "error" | null;
  /** The panel has no record of its own for this copy: it was checked against the checksum beside it. */
  notice?: string | null;
}
