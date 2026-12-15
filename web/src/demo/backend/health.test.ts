// The demo's project health score through its /api/v1, as the web app reads it. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Project, ProjectHealth } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { colour, projectHealth } from "./health";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown };

async function call(method: string, path: string) {
  const found = await answer(method, path, new URLSearchParams(""), undefined);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

beforeAll(() => {
  session.signedIn = true;
});

describe("project health", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a project with production has a score, fixes and history, and the list shows it", async () => {
    const { status, body } = await call("GET", "/projects/acme-retail/health");
    expect(status).toBe(200);
    const health = body.data as ProjectHealth;
    expect(health.score).not.toBeNull();
    expect(health.branches.length).toBeGreaterThan(0);
    expect(health.fixes.length).toBeLessThanOrEqual(3);
    expect(health.history.at(-1)?.score).toBe(health.score);
    const listed = (await call("GET", "/projects")).body.data as Project[];
    expect(listed.find((p) => p.id === "acme-retail")?.health?.score).toBe(health.score);
  });

  test("colours follow the thresholds, and nothing to score gives grey", () => {
    const setting = () => undefined;
    expect(colour(80, setting)).toBe("green");
    expect(colour(50, setting)).toBe("amber");
    expect(colour(49, setting)).toBe("red");
    expect(colour(null, setting)).toBe("grey");
    expect(projectHealth([], setting).score).toBeNull();
  });
});
