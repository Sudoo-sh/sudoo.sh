// The demo's whole-project move (projectMove.ts) through its /api/v1. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { ProjectMove } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { setFilesForTests, setPlan } from "./premium";
import { seedProjects } from "./projects";
import { seedServers } from "./servers";
import { seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(""), body);
  const json = (found.body ?? {}) as { data?: unknown; meta?: Record<string, unknown>; detail?: string };
  return { status: found.status, data: json.data, meta: json.meta, detail: json.detail };
}
const turnOn = (on: boolean) => {
  settings.find((s) => s.key === "project_move")!.value = on;
};
type Meta = { servers: { id: string }[]; current: string[] };

/** The first project whose instances all run on one server, and the id of another server to move it to. */
async function movable() {
  const listed = (await call("GET", "/projects")).data as { id: string }[];
  for (const { id } of listed) {
    const meta = (await call("GET", `/projects/${id}/move`)).meta as unknown as Meta;
    const target = meta.servers.find((s) => !meta.current.includes(s.id));
    if (meta.current.length === 1 && target) return { id, target: target.id, url: `/projects/${id}/move` };
  }
  throw new Error("no project can be moved in the demo");
}
const order = (stage: string) => ({ development: 0, staging: 1, production: 2 })[stage as "production"] ?? 0;

beforeAll(() => {
  session.signedIn = true;
});

describe("project move", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
    // the Business plan with the servers package: a second server exists to move to
    setFilesForTests({
      servers: {
        version: "1.0.0",
        routes: [],
        sections: [],
        styles: [],
        strings: "ui/strings.json",
        files: { "ui/servers.js": "a".repeat(64), "ui/strings.json": "b".repeat(64) },
      },
    });
    setPlan("business");
    seedServers();
    turnOn(false);
  });

  test("is off until an administrator turns it on", async () => {
    const { url, target } = await movable();
    const read = await call("GET", url);
    expect(read.status).toBe(200);
    expect(read.meta?.enabled).toBe(false);
    const refused = await call("POST", url, { server: target, confirm_production: true });
    expect(refused.status).toBe(403);
  });

  test("a move now ends with every instance on the other server, and can be moved back", async () => {
    turnOn(true);
    const { url, target } = await movable();
    const planned = await call("POST", url, { server: target, confirm_production: true });
    expect(planned.status, JSON.stringify(planned)).toBe(202);
    const move = planned.data as ProjectMove;
    expect(move.state).toBe("done");
    const stages = move.steps.map((s) => order(s.stage));
    expect(stages).toEqual([...stages].sort());
    expect(((await call("GET", url)).meta as unknown as Meta).current).toEqual([target]);
    const back = await call("POST", `${url}/${move.id}/back`, {});
    expect(back.status).toBe(202);
    expect((back.data as ProjectMove).target).toBe(move.source);
  });

  test("a move planned for later can be cancelled once", async () => {
    turnOn(true);
    const { url, target } = await movable();
    const later = Math.floor(Date.now() / 1000) + 86400;
    const planned = await call("POST", url, { server: target, when: later, confirm_production: true });
    expect(planned.status, JSON.stringify(planned)).toBe(202);
    const move = planned.data as ProjectMove;
    expect(move.state).toBe("planned");
    expect((await call("POST", url, { server: target, confirm_production: true })).status).toBe(409);
    expect((await call("POST", `${url}/${move.id}/cancel`, {})).status).toBe(200);
    expect((await call("POST", `${url}/${move.id}/cancel`, {})).status).toBe(409);
  });
});
