// The demo's guided move from Odoo.sh (GET/POST /projects/<id>/odoosh-move and the rest, web/v1/odoosh_move.py,
// projects/odoosh_move.py): the same steps and the same rules as the panel (development, then staging, production
// last and typed, Enterprise checked first, a cut-over checklist), on the demo's own projects. Nothing is read from
// Odoo.sh: the file is the demo's upload, and the import is the demo's simulated job.

import type { OdooshMove, OdooshStep, Stage } from "@/api/types";
import { membersOf, stageOf, type DemoProject } from "./projects";
import { ME, odooOf, record } from "./state";
import { iso, Problem } from "./util";

export const CHECKLIST = ["users", "mail", "scheduled", "payments", "address", "backups", "old_side"];
const ORDER: Record<string, number> = { development: 0, staging: 1, production: 2 };
const FINISHED = ["healthy", "skipped"];
const moves = new Map<string, OdooshMove[]>();
let counter = 0;

export const listMoves = (project: DemoProject) => moves.get(project.id) ?? [];
export const active = (project: DemoProject) =>
  listMoves(project).find((m) => m.state === "planned" || m.state === "running");

export function find(project: DemoProject, id: string): OdooshMove {
  const found = listMoves(project).find((m) => m.id === id);
  if (!found) throw new Problem(404, "There is no such move.");
  return found;
}

const open = (project: DemoProject, id: string) => {
  const move = find(project, id);
  if (move.state !== "planned" && move.state !== "running") throw new Problem(409, "This move has ended.");
  return move;
};

const stepOf = (move: OdooshMove, branch: string): OdooshStep => {
  const found = move.steps.find((s) => s.branch === branch);
  if (!found) throw new Problem(404, "This project has no such branch in the move.");
  return found;
};

export function plan(project: DemoProject): OdooshMove {
  const members = membersOf(project.id);
  const branches = [...new Set(members.map((i) => i.git.branch).filter((b): b is string => !!b))].sort();
  if (!branches.length)
    throw new Problem(409, "This project has no branch with an instance yet. Create the branches first.");
  if (active(project)) throw new Problem(409, "A move from Odoo.sh is already in progress for this project.");
  const steps: OdooshStep[] = branches.map((branch) => {
    const instance = members.find((i) => i.git.branch === branch)!;
    return {
      branch,
      instance: instance.name,
      stage: stageOf(project, branch),
      version: odooOf(instance).version,
      file: null,
      state: "waiting",
      error: null,
      health: [],
      neutralize: null,
    };
  });
  steps.sort((a, b) => (ORDER[a.stage] ?? 0) - (ORDER[b.stage] ?? 0) || a.branch.localeCompare(b.branch));
  const move: OdooshMove = {
    id: `om${++counter}`,
    project: project.id,
    state: "planned",
    edition: project.edition,
    confirm_production: false,
    checklist: Object.fromEntries(CHECKLIST.map((k) => [k, false])),
    enterprise: null,
    error: null,
    actor: ME,
    created: iso(Date.now()),
    steps,
  };
  moves.set(project.id, [move, ...listMoves(project)]);
  record(ME, "odoo.sh move planned", { detail: `${project.id}: ${steps.length} branches` });
  return move;
}

export function setStage(project: DemoProject, id: string, branch: string, stage: string): OdooshMove {
  const move = open(project, id);
  const step = stepOf(move, branch);
  if (!["development", "staging", "production"].includes(stage))
    throw new Problem(400, "The stage is development, staging or production.");
  if (step.state !== "waiting" && step.state !== "file_ready")
    throw new Problem(409, "The stage can be changed before the import starts.");
  step.stage = stage as Stage;
  return move;
}

export function attachFile(
  project: DemoProject,
  id: string,
  branch: string,
  file: { upload: string; name: string; size: number },
): OdooshMove {
  const move = open(project, id);
  const step = stepOf(move, branch);
  if (!["waiting", "file_ready", "failed"].includes(step.state))
    throw new Problem(409, "This branch has its file already.");
  step.file = { ...file, version: step.version };
  step.state = "file_ready";
  step.error = null;
  return move;
}

export function skip(project: DemoProject, id: string, branch: string): OdooshMove {
  const move = open(project, id);
  const step = stepOf(move, branch);
  if (step.state !== "waiting" && step.state !== "file_ready")
    throw new Problem(409, "Only a branch that is not imported yet can be left out.");
  step.state = "skipped";
  return move;
}

export function checkEnterprise(project: DemoProject, id: string): OdooshMove {
  const move = open(project, id);
  move.enterprise =
    move.edition === "enterprise"
      ? { needed: true, ok: true, message: "Enterprise is available for the versions of this project's branches." }
      : { needed: false, ok: true, message: "" };
  return move;
}

export function confirmProduction(project: DemoProject, id: string, typed: unknown): OdooshMove {
  const move = open(project, id);
  if (typed !== "production") throw new Problem(400, 'Type "production" to confirm.');
  move.confirm_production = true;
  return move;
}

/** What stops this branch's import, as the panel words it; an empty list when it may start. */
export function blockers(move: OdooshMove, step: OdooshStep): string[] {
  const reasons: string[] = [];
  if (step.state !== "file_ready" && step.state !== "failed")
    reasons.push("This branch has no checked file, or is already imported.");
  if (move.edition === "enterprise") {
    if (!move.enterprise) reasons.push("Check that Enterprise is available first.");
    else if (!move.enterprise.ok) reasons.push(move.enterprise.message);
  }
  if (step.stage === "production") {
    const waiting = move.steps.filter((s) => s.stage !== "production" && !FINISHED.includes(s.state));
    if (waiting.length) reasons.push(`Production comes last. Still to do: ${waiting.map((s) => s.branch).join(", ")}.`);
    if (!move.confirm_production) reasons.push('Production needs your confirmation: type "production".');
  }
  return reasons;
}

export function beginImport(project: DemoProject, id: string, branch: string, neutralize: unknown): OdooshStep {
  const move = open(project, id);
  const step = stepOf(move, branch);
  const reasons = blockers(move, step);
  if (reasons.length) throw new Problem(409, reasons.join(" "));
  step.neutralize = neutralize === undefined ? step.stage !== "production" : neutralize === true;
  step.state = "importing";
  step.error = null;
  move.state = "running";
  record(ME, "odoo.sh move: import started" + (step.stage === "production" ? " (production)" : ""), {
    detail: branch,
  });
  return step;
}

/** The simulated import ended: the branch is imported and its health checks pass. */
export function importDone(step: OdooshStep) {
  step.health = [
    { check: "database", ok: true },
    { check: "odoo", ok: true },
  ];
  step.state = "healthy";
}

export function recheck(project: DemoProject, id: string, branch: string): OdooshMove {
  const move = open(project, id);
  const step = stepOf(move, branch);
  if (step.state !== "needs_attention" && step.state !== "healthy")
    throw new Problem(409, "This branch is not imported yet.");
  importDone(step);
  return move;
}

export function tick(project: DemoProject, id: string, item: unknown, done: unknown): OdooshMove {
  const move = open(project, id);
  if (typeof item !== "string" || !CHECKLIST.includes(item))
    throw new Problem(400, "This is not an item of the checklist.");
  move.checklist[item] = done === true;
  return move;
}

export function finish(project: DemoProject, id: string): OdooshMove {
  const move = open(project, id);
  const left = move.steps.filter((s) => !FINISHED.includes(s.state));
  if (left.length) throw new Problem(409, `Not finished: ${left.map((s) => s.branch).join(", ")}.`);
  if (!move.steps.some((s) => s.state === "healthy")) throw new Problem(409, "No branch was imported.");
  const open_items = CHECKLIST.filter((k) => !move.checklist[k]);
  if (open_items.length) throw new Problem(409, `The cut-over checklist is not complete: ${open_items.join(", ")}.`);
  move.state = "done";
  record(ME, "odoo.sh move finished", { detail: project.id });
  return move;
}

export function cancel(project: DemoProject, id: string): OdooshMove {
  const move = open(project, id);
  if (move.steps.some((s) => s.state === "importing"))
    throw new Problem(409, "An import is running. Wait for it to end.");
  move.state = "cancelled";
  record(ME, "odoo.sh move cancelled", { detail: project.id });
  return move;
}
