// The demo's masking of personal data in copies through its /api/v1. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(""), body);
  return { status: found.status, data: ((found.body ?? {}) as { data?: Record<string, unknown> }).data };
}

beforeAll(() => {
  session.signedIn = true;
});

describe("masking personal data in copies", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a project's choice and rules are read and changed, bad rules refused", async () => {
    const before = await call("GET", "/projects/acme-retail/masking");
    expect(before.data?.enabled).toBe(false);
    const changed = await call("PUT", "/projects/acme-retail/masking", {
      mask: true,
      rules: [{ model: "x_club.member", field: "x_phone", kind: "phone" }],
    });
    expect(changed.status).toBe(200);
    expect(changed.data?.enabled).toBe(true);
    expect(
      (await call("PUT", "/projects/acme-retail/masking", { rules: [{ model: "x", field: "a b", kind: "name" }] }))
        .status,
    ).toBe(400);
  });
});
