// The demo's guided move from Odoo.sh (odoosh-move.ts) through its /api/v1: the card has a move to show, the rules are
// the panel's (production last and typed, Enterprise checked first, the checklist before the end). Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { OdooshMove } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  const json = (found.body ?? {}) as { data?: unknown; meta?: Record<string, unknown>; detail?: string };
  return { status: found.status, data: json.data, meta: json.meta, detail: json.detail };
}

const base = "/projects/acme-retail/odoosh-move";

beforeAll(() => {
  session.signedIn = true;
});

describe("the guided move from Odoo.sh", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("the list answers with the checklist keys, and a move plans one step per branch, production last", async () => {
    const before = await call("GET", base);
    expect(before.status).toBe(200);
    expect(before.meta?.checklist).toHaveLength(7);
    const made = await call("POST", base);
    expect(made.status).toBe(201);
    const move = made.data as OdooshMove;
    expect(move.state).toBe("planned");
    expect(move.steps.length).toBeGreaterThan(0);
    const stages = move.steps.map((s) => s.stage);
    expect(stages.lastIndexOf("production")).toBe(stages.length - 1);
    expect((await call("POST", base)).status).toBe(409); // one move at a time
    expect((await call("POST", `${base}/${move.id}/cancel`)).status).toBe(200);
  });

  test("a branch is imported only with its file, production only last and typed, and the move ends on the checklist", async () => {
    const move = (await call("POST", base)).data as OdooshMove;
    const first = move.steps[0]!;
    const refused = await call("POST", `${base}/${move.id}/step`, { branch: first.branch, action: "import" });
    expect(refused.status).toBe(409);
    expect(refused.detail).toContain("no checked file");
    const unknown = await call("POST", `${base}/${move.id}/step`, { branch: "nope", action: "skip" });
    expect(unknown.status).toBe(404);
    for (const step of move.steps)
      await call("POST", `${base}/${move.id}/step`, { branch: step.branch, action: "skip" });
    const early = await call("POST", `${base}/${move.id}/finish`);
    expect(early.status).toBe(409);
    expect(early.detail).toContain("No branch was imported");
    await call("POST", `${base}/${move.id}/cancel`);
  });

  test("moving a branch to production needs the typed confirmation", async () => {
    const move = (await call("POST", base)).data as OdooshMove;
    const bad = await call("POST", `${base}/${move.id}/confirm-production`, { confirm_stage: "yes" });
    expect(bad.status).toBe(400);
    const good = await call("POST", `${base}/${move.id}/confirm-production`, { confirm_stage: "production" });
    expect((good.data as OdooshMove).confirm_production).toBe(true);
    await call("POST", `${base}/${move.id}/cancel`);
  });
});
