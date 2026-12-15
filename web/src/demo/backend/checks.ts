// The demo's code checks (src/sudoo/checks/): what a finished build's checks found (made up from the build's id, the
// same on every visit), the summary its card and the branch list show, and each project's Checks card with the
// server's settings and lock (checks/policy.py, layered.py). Nothing runs: the demo has no Docker.

import type {
  BuildCodeChecks,
  CheckSwitch,
  CodeCheckResult,
  CodeChecksSummary,
  ProjectCodeChecks,
  ProjectCodeChecksChange,
  Stage,
} from "@/api/types";
import { setting } from "./state";
import { hash, iso, Problem } from "./util";

const BUILTIN = ["formatting", "lint", "module", "frontend", "tests", "security", "repository"];
const STAGES: Stage[] = ["development", "staging", "production"];

interface Own {
  own: Record<string, CheckSwitch>;
  stages: Partial<Record<Stage, Record<string, CheckSwitch>>>;
  custom: { name: string; command: string; minutes: number }[];
  changed_by?: string;
  changed_at?: number;
}

const projects = new Map<string, Own>();

export function seedChecks() {
  projects.clear();
}

const list = (key: string, fallback: string) =>
  String(setting(key) ?? fallback)
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
const server = () => ({
  enabled: setting("checks_enabled") !== false,
  default: list("checks_default", "formatting,lint,module,frontend,tests,security"),
  stages: list("checks_stages", "development,staging,production") as Stage[],
  locked: list("checks_locked", ""),
  for_maintainers: setting("checks_for_maintainers") === true,
  fetch_network: setting("checks_fetch_network") === true,
  minutes: Number(setting("check_timeout_minutes") ?? 10),
});

const slug = (name: string) =>
  name
    .normalize("NFKD")
    .replace(/[^\x20-\x7e]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40);

function ownOf(project: string): Own {
  return projects.get(project) ?? { own: {}, stages: {}, custom: [] };
}

function checksOf(project: string) {
  const s = server();
  return [
    ...BUILTIN.map((id) => ({ id, name: id, kind: "builtin" as const, level: "server" as const, minutes: s.minutes })),
    ...ownOf(project).custom.map((c) => ({
      id: `project:${slug(c.name)}`,
      name: c.name,
      kind: "custom" as const,
      level: "project" as const,
      minutes: Math.min(c.minutes, s.minutes),
    })),
  ];
}

function serverValue(check: { id: string; kind: string }, stage: Stage): CheckSwitch {
  const s = server();
  if (!s.enabled || !s.stages.includes(stage)) return "off";
  return check.kind === "custom" || s.default.includes(check.id) ? "on" : "off";
}

/** layered.resolve with the order off < on and the server's lock. */
function resolve(project: string, check: { id: string; kind: string }, stage: Stage) {
  const mine = ownOf(project);
  const locked = server().locked.includes(check.id);
  let value = serverValue(check, stage);
  let source: "server" | "project" | "stage" = "server";
  const floor = locked ? value : null;
  for (const [level, own] of [
    ["project", mine.own[check.id]],
    ["stage", mine.stages[stage]?.[check.id]],
  ] as const) {
    if (own && (floor == null || floor === "off" || own === "on")) [value, source] = [own, level];
  }
  return { value, source, locked_by: locked && floor === "on" ? ("server" as const) : null };
}

export function view(project: string, canChange: boolean): ProjectCodeChecks {
  const s = server();
  const mine = ownOf(project);
  return {
    project,
    enabled: s.enabled,
    level: "warning",
    can_change: canChange,
    checks: checksOf(project).map((check) => ({
      ...check,
      server: STAGES.some((stage) => serverValue(check, stage) === "on") ? "on" : "off",
      own: mine.own[check.id] ?? null,
      locked: s.locked.includes(check.id),
      stages: Object.fromEntries(
        STAGES.map((stage) => [
          stage,
          { ...resolve(project, check, stage), own: mine.stages[stage]?.[check.id] ?? null },
        ]),
      ) as ProjectCodeChecks["checks"][number]["stages"],
    })),
    custom: mine.custom.map((c) => ({ ...c })),
    server: {
      default: s.default,
      stages: s.stages,
      locked: s.locked,
      for_maintainers: s.for_maintainers,
      fetch_network: s.fetch_network,
    },
    changed_by: mine.changed_by ?? null,
    changed_at: mine.changed_at ? iso(mine.changed_at * 1000) : null,
  };
}

function switches(values: unknown, known: Set<string>, what: string): Record<string, CheckSwitch | null> {
  if (!values || typeof values !== "object" || Array.isArray(values))
    throw new Problem(400, `${what}: an object of checks, each "on", "off" or null.`);
  for (const [check, value] of Object.entries(values)) {
    if (!known.has(check)) throw new Problem(400, `${what}: unknown check ${check.slice(0, 40)}.`);
    if (value !== "on" && value !== "off" && value !== null)
      throw new Problem(400, `${what}: ${check} is "on", "off" or null.`);
  }
  return values as Record<string, CheckSwitch | null>;
}

function merged(saved: Record<string, CheckSwitch> | undefined, changes: Record<string, CheckSwitch | null>) {
  const found: Record<string, CheckSwitch> = { ...saved };
  for (const [check, value] of Object.entries(changes)) {
    if (value) found[check] = value;
    else delete found[check];
  }
  return found;
}

/** PUT /projects/<id>/checks, as checks/policy.change checks it. */
export function change(project: string, body: ProjectCodeChecksChange & Record<string, unknown>, user: string) {
  const keys = Object.keys(body);
  if (!keys.length || keys.some((k) => !["own", "stages", "custom"].includes(k)))
    throw new Problem(400, "Send one or more of: own, stages, custom.");
  const before = projects.get(project);
  const next: Own = structuredClone(ownOf(project));
  if (body.custom !== undefined) {
    if (!Array.isArray(body.custom) || body.custom.length > 20)
      throw new Problem(400, "custom checks: a list of checks");
    const names = new Set<string>();
    next.custom = body.custom.map((c) => {
      const name = String(c?.name ?? "").trim();
      const command = String(c?.command ?? "").trim();
      const minutes = c?.minutes ?? server().minutes;
      if (!name || name.length > 60 || !slug(name))
        throw new Problem(400, "custom checks: a name of 1 to 60 characters with a letter or digit");
      if (!command || command.length > 2000) throw new Problem(400, `custom checks: ${name} needs a command`);
      if (!Number.isInteger(minutes) || minutes < 1)
        throw new Problem(400, `custom checks: the minutes of ${name} are a whole number from 1`);
      if (names.has(slug(name))) throw new Problem(400, "custom checks: two checks have the same name");
      names.add(slug(name));
      return { name, command, minutes };
    });
  }
  projects.set(project, next);
  const known = new Set(checksOf(project).map((c) => c.id));
  const locked = server().locked;
  try {
    if (body.own !== undefined) {
      const own = switches(body.own, known, "own");
      const off = Object.keys(own).find((c) => own[c] === "off" && locked.includes(c));
      if (off)
        throw new Problem(400, `The server's setting keeps ${off} on (CHECKS_LOCKED): it cannot be switched off.`);
      next.own = merged(next.own, own);
    }
    if (body.stages !== undefined) {
      if (
        !body.stages ||
        typeof body.stages !== "object" ||
        Object.keys(body.stages).some((s) => !STAGES.includes(s as Stage))
      )
        throw new Problem(400, `stages: an object with ${STAGES.join(", ")}.`);
      for (const [stage, values] of Object.entries(body.stages)) {
        const own = switches(values, known, `stages.${stage}`);
        const off = Object.keys(own).find((c) => own[c] === "off" && locked.includes(c));
        if (off)
          throw new Problem(400, `The server's setting keeps ${off} on (CHECKS_LOCKED): it cannot be switched off.`);
        next.stages[stage as Stage] = merged(next.stages[stage as Stage], own);
      }
    }
  } catch (error) {
    if (before) projects.set(project, before);
    else projects.delete(project);
    throw error;
  }
  next.changed_by = user;
  next.changed_at = Math.floor(Date.now() / 1000);
  projects.set(project, next);
}

// ---------------------------------------------------------------- a build's results

const OUTPUT: Record<string, string> = {
  formatting: "$ black\nAll done! 12 files would be left unchanged.\n$ isort\nSkipped 2 files\n",
  lint: "$ ruff\nAll checks passed!\n$ pylint-odoo\n",
  module: "$ module\nNo problem found.\n",
  security: "$ secrets\nNo problem found.\n$ debug\nNo problem found.\n",
};

/** The demo's results of a finished build's checks: most pass, now and then lint or formatting warns. */
export function resultsOf(buildId: string): CodeCheckResult[] {
  const seed = hash(buildId);
  const warn = seed % 5 === 1 ? "lint" : seed % 7 === 2 ? "formatting" : null;
  const tests = 40 + (seed % 120);
  return ["formatting", "lint", "module", "frontend", "tests", "security"].map((id, index) => {
    const seconds = Math.round((2 + ((seed >> index) % 30) / 3) * 10) / 10;
    if (id === "frontend" && seed % 3 !== 0)
      return {
        id,
        name: id,
        kind: "builtin",
        status: "not_run",
        seconds: 0,
        summary: "No static/ folder: nothing for the front-end checks.",
        output: "",
        cut: false,
      };
    if (id === "tests")
      return {
        id,
        name: id,
        kind: "builtin",
        status: "pass",
        seconds: 60 + (seed % 240),
        summary: `${tests} tests passed.`,
        output: `INFO checks odoo.tests.result: 0 failed, 0 error(s) of ${tests} tests when loading database 'checks'\n`,
        cut: false,
      };
    if (id === warn)
      return id === "lint"
        ? {
            id,
            name: id,
            kind: "builtin",
            status: "warning",
            seconds,
            summary: "ruff: Found 2 errors.",
            output:
              "$ ruff\nacme_sale/models/sale_order.py:4:1: F401 [*] `datetime` imported but unused\nacme_sale/models/sale_order.py:31:80: E501 Line too long (104 > 79)\nFound 2 errors.\n",
            cut: false,
          }
        : {
            id,
            name: id,
            kind: "builtin",
            status: "warning",
            seconds,
            summary: "black: Oh no! 1 file would be reformatted.",
            output:
              "$ black\nwould reformat acme_sale/models/sale_order.py\nOh no! 1 file would be reformatted, 11 files would be left unchanged.\n",
            cut: false,
          };
    if (id === "frontend")
      return {
        id,
        name: id,
        kind: "builtin",
        status: "pass",
        seconds,
        summary: "No problem found.",
        output: "$ prettier\nAll matched files use Prettier code style!\n$ eslint\n",
        cut: false,
      };
    return {
      id,
      name: id,
      kind: "builtin",
      status: "pass",
      seconds,
      summary: "No problem found.",
      output: OUTPUT[id] ?? "",
      cut: false,
    };
  });
}

export function summaryOf(results: CodeCheckResult[]): CodeChecksSummary {
  const count = (status: string) => results.filter((r) => r.status === status).length;
  const warnings = count("warning") + count("timed_out");
  return {
    status: warnings ? "warning" : count("unavailable") ? "unavailable" : "pass",
    total: results.length - count("not_run"),
    passed: count("pass"),
    warnings,
    not_run: count("not_run"),
    unavailable: count("unavailable"),
  };
}

/** The summary of a finished, successful build's checks; null when checks are off or the build did not finish. */
export function buildSummary(buildId: string, finished: boolean): CodeChecksSummary | null {
  if (!finished || setting("checks_enabled") === false) return null;
  return summaryOf(resultsOf(buildId));
}

export function buildChecks(buildId: string, finished: boolean, stage: Stage, showOutput: boolean): BuildCodeChecks {
  if (!finished || setting("checks_enabled") === false)
    return { build: buildId, status: "none", summary: null, results: [] };
  const results = resultsOf(buildId).map((r) => (showOutput ? r : { ...r, output: "" }));
  return {
    build: buildId,
    status: "done",
    stage,
    started_at: null,
    finished_at: null,
    summary: summaryOf(results),
    results,
  };
}
