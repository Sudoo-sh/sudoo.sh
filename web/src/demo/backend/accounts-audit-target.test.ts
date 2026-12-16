// The demo names the account an audit entry is about (target), as the real API does, and invites a client as a
// client. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { answer } from "./api";
import { roleInfo, seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown, query = "") {
  const found = await answer(method, path, new URLSearchParams(query), body);
  const json = (found.body ?? {}) as { data?: unknown; meta?: Record<string, unknown> };
  return { status: found.status, data: json.data as Record<string, unknown>, meta: json.meta };
}
type Entry = { event: string; target?: string; detail?: string };
const entries = async (query: string) => (await call("GET", "/audit", undefined, query)).data as unknown as Entry[];

beforeAll(() => {
  session.signedIn = true;
});

describe("the account an audit entry is about", () => {
  beforeEach(() => {
    seedAll();
  });

  test("a role change and a disable name the account", async () => {
    const users = (await call("GET", "/users")).data as unknown as { name: string; role: string; disabled?: boolean }[];
    const person = users.find((u) => u.role === "developer" && !u.disabled && u.name !== "sara")!;
    expect((await call("PATCH", `/users/${person.name}`, { role: "maintainer" })).status).toBe(200);
    const [changed] = await entries("event=account+changed");
    expect(changed!.target).toBe(person.name);
    expect(changed!.detail).toContain("Developer to Maintainer");
    await call("POST", `/users/${person.name}/disable`, { reason: "On leave" });
    expect((await entries(`target=${person.name}`)).map((e) => e.event)).toEqual([
      "account disabled",
      "account changed",
    ]);
    expect((await entries(`q=${person.name}`)).length).toBeGreaterThanOrEqual(2);
  });

  test("an invitation as a client stays a client; no role is never Viewer", async () => {
    const made = await call("POST", "/invitations", { email: "new.client@example.com", role: "client" });
    expect(made.status).toBe(201);
    expect(made.data.role).toBe("client");
    expect((await entries("event=invitation+sent"))[0]!.target).toBe("new.client@example.com");
    expect((await call("POST", "/invitations", { email: "nobody@example.com" })).status).toBe(400);
    expect(roleInfo("unknown" as never).name).toBe("member");
  });
});
