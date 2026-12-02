// The demo's project list extras, through its own /api/v1 as the web app calls them: pins (PROJECT_PINS), tags set
// by administrators (PROJECT_TAGS_MAX), people on the card (PROJECT_CARD_PEOPLE), the session's project_list, and the
// demo instance of a booked demo. Run with `npm test`.

import { afterAll, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Project } from "@/api/types";
import { answer } from "./api";
import { seedProjects } from "./projects";
import { instances, seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; detail?: string };

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

const listed = async (id: string) =>
  ((await call("GET", "/projects")).body.data as Project[]).find((p) => p.id === id)!;

const role = session.role;
beforeAll(() => {
  session.signedIn = true;
  session.role = "super_admin";
});
afterAll(() => {
  session.role = role;
});
beforeEach(() => {
  seedAll();
  seedProjects();
});

describe("the demo's project list extras", () => {
  test("pins: one project pinned at first, pinning and unpinning, and off", async () => {
    expect((await listed("zahra-clinic")).pinned).toBe(true);
    expect((await call("PUT", "/projects/nile-logistics/pin")).status).toBe(200);
    expect((await listed("nile-logistics")).pinned).toBe(true);
    expect((await call("DELETE", "/projects/nile-logistics/pin")).status).toBe(204);
    expect((await listed("nile-logistics")).pinned).toBe(false);
    await call("PATCH", "/settings", { project_pins: false });
    expect((await listed("zahra-clinic")).pinned).toBe(false);
    expect((await call("PUT", "/projects/nile-logistics/pin")).status).toBe(403);
    await call("PATCH", "/settings", { project_pins: null });
  });

  test("tags: seeded, set by an administrator, checked, and off", async () => {
    expect((await listed("acme-retail")).tags).toEqual(["Retail", "POS"]);
    const saved = await call("PUT", "/projects/acme-retail/tags", { tags: ["Retail", "retail", "Gaza"] });
    expect((saved.body.data as Project).tags).toEqual(["Retail", "Gaza"]);
    expect((await call("PUT", "/projects/acme-retail/tags", { tags: ["<b>"] })).status).toBe(400);
    session.role = "developer";
    expect((await call("PUT", "/projects/acme-retail/tags", { tags: ["Mine"] })).status).toBe(403);
    session.role = "super_admin";
    await call("PATCH", "/settings", { project_tags_max: 0 });
    expect((await listed("acme-retail")).tags).toEqual([]);
    await call("PATCH", "/settings", { project_tags_max: null });
  });

  test("people and the session's switches follow the settings", async () => {
    const people = (await listed("acme-retail")).people!;
    expect(people.shown.length).toBeLessThanOrEqual(4);
    expect(people.total).toBeGreaterThanOrEqual(people.shown.length);
    await call("PATCH", "/settings", { project_card_people: 0, project_health_dot: false });
    expect((await listed("acme-retail")).people).toBeNull();
    const shown = ((await call("GET", "/session")).body.data as { project_list: Record<string, unknown> }).project_list;
    expect(shown.people).toBe(0);
    expect(shown.health).toBe(false);
    await call("PATCH", "/settings", { project_card_people: null, project_health_dot: null });
  });

  test("the booked demo has its demo instance, asleep", () => {
    expect(instances.get("demo-retail-pos")?.status).toBe("paused");
  });
});
