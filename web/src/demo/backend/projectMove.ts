// The demo's whole-project move (GET/POST /projects/<id>/move and the rest): a move that starts now ends at once with
// every instance on the other server (development and staging first, production last); one planned for a later time
// waits and can be cancelled. Nothing real moves. Off, as on a real panel, until PROJECT_MOVE is turned on.

import type { ProjectMove, ProjectMoveStepState } from "@/api/types";
import { membersOf, type DemoProject } from "./projects";
import { choices, MAIN, place, serverOf, serversActive } from "./servers";
import { ME, record, setting } from "./state";
import { iso, Problem } from "./util";

const moves = new Map<string, ProjectMove[]>();
let counter = 0;
const ORDER: Record<string, number> = { development: 0, staging: 1, production: 2 };

export const namesOf = (project: DemoProject) =>
  membersOf(project.id)
    .slice()
    .sort((a, b) => (ORDER[a.stage] ?? 0) - (ORDER[b.stage] ?? 0) || a.name.localeCompare(b.name));

export function listMoves(project: DemoProject) {
  const found = namesOf(project);
  const current = [...new Set(found.map((i) => serverOf(i.name)))].sort();
  return {
    data: moves.get(project.id) ?? [],
    meta: {
      enabled: setting("project_move") === true,
      servers: serversActive()
        ? (choices() ?? [])
        : [{ id: MAIN, name: String(setting("server_name") || "Main"), region: "" }],
      current,
      max_instances: Number(setting("project_move_max_instances") ?? 20),
    },
  };
}

function finish(move: ProjectMove) {
  for (const step of move.steps) {
    place(step.instance, move.target);
    step.state = "moved";
  }
  move.state = "done";
}

export function planMove(project: DemoProject, body: Record<string, unknown>): ProjectMove {
  if (setting("project_move") !== true)
    throw new Problem(403, "Moving projects is switched off. An administrator turns it on in Settings (PROJECT_MOVE).");
  const found = namesOf(project);
  if (!found.length) throw new Problem(409, "This project has no instances to move.");
  const target = typeof body.server === "string" ? body.server : "";
  if (!target) throw new Problem(400, '"server" is the server to move to.');
  const where = new Set(found.map((i) => serverOf(i.name)));
  if (where.size !== 1)
    throw new Problem(409, "The instances of this project are not all on one server. Put them on one server first.");
  const source = [...where][0]!;
  if (source === target) throw new Problem(409, "The project is on that server already.");
  if (found.some((i) => i.stage === "production") && body.confirm_production !== true)
    throw new Problem(
      409,
      'This project has a production instance, which is switched off for a short time while it moves. Send {"confirm_production": true} to go on.',
    );
  const list = moves.get(project.id) ?? [];
  if (list.some((m) => m.state === "planned" || m.state === "running"))
    throw new Problem(409, "This project is being moved already.");
  const later = typeof body.when === "number" && body.when * 1000 > Date.now() + 60_000;
  const move: ProjectMove = {
    id: `mv${++counter}`,
    project: project.id,
    source,
    target,
    state: "planned",
    error: null,
    actor: ME,
    start_at: later ? iso(Number(body.when) * 1000) : body.when === "window" ? iso(Date.now() + 6 * 3600_000) : null,
    steps: found.map((i) => ({
      instance: i.name,
      stage: i.stage,
      state: "pending" as ProjectMoveStepState,
      error: null,
    })),
  };
  moves.set(project.id, [move, ...list]);
  record(ME, "project move planned", { detail: `${project.id}: ${source} to ${target}` });
  if (!move.start_at) finish(move);
  return move;
}

export function cancelMove(project: DemoProject, id: string): ProjectMove {
  const move = (moves.get(project.id) ?? []).find((m) => m.id === id);
  if (!move) throw new Problem(404, "There is no such move.");
  if (move.state !== "planned") throw new Problem(409, "Only a move that has not started can be cancelled.");
  move.state = "cancelled";
  record(ME, "project move cancelled", { detail: project.id });
  return move;
}

export function moveBack(project: DemoProject, id: string): ProjectMove {
  const list = moves.get(project.id) ?? [];
  const move = list.find((m) => m.id === id);
  if (!move) throw new Problem(404, "There is no such move.");
  if (move.state !== "done") throw new Problem(409, "Only a finished move can be moved back.");
  if (list[0]!.id !== id) throw new Problem(409, "A later move of this project exists; move back from the latest one.");
  return planMove(project, { server: move.source, when: "now", confirm_production: true });
}
