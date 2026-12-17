// The demo follows SUB_ADDRESS_POLICY as the real API does (src/sudoo/sub_address.py). Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { answer } from "./api";
import { seedAll, session } from "./state";
import { normalise } from "./sub-address";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  const json = (found.body ?? {}) as { data?: Record<string, unknown>; code?: string; base?: string };
  return { status: found.status, data: json.data, json };
}

const policy = async (value: string) => {
  const done = await call("PATCH", "/settings", { sub_address_policy: value });
  expect(done.status, JSON.stringify(done.json)).toBe(200);
};
type Row = { name: string; email: string | null; sub_address_of?: string | null; sub_address?: boolean };
const listed = async () => (await call("GET", "/users")).data as unknown as Row[];

beforeAll(() => {
  session.signedIn = true;
});

describe("sub-addressed e-mail addresses in the demo", () => {
  beforeEach(() => {
    seedAll();
    session.role = "super_admin";
  });

  test("normalise lower-cases and drops the tag", () => {
    expect(normalise("Mrash+Admin2@Example.com")).toBe("mrash@example.com");
    expect(normalise("jane-doe@example.com")).toBe("jane-doe@example.com");
  });

  test("allow, the default, accepts a tagged address as before", async () => {
    const made = await call("POST", "/invitations", { email: "mrash+client@example.com", role: "viewer" });
    expect(made.status).toBe(201);
  });

  test("refuse answers 422 with the code, for a tag and for a shared inbox", async () => {
    expect((await call("PATCH", "/users/ines", { email: "ines+old@example.com" })).status).toBe(200);
    await policy("refuse");
    const tag = await call("POST", "/invitations", { email: "mrash+admin2@example.com", role: "viewer" });
    expect(tag.status, JSON.stringify(tag.json)).toBe(422);
    expect(tag.json.code).toBe("sub_address_tag");
    expect(tag.json.base).toBe("mrash@example.com");
    const shared = await call("POST", "/invitations", { email: "Ines@example.com", role: "viewer" });
    expect(shared.status).toBe(422);
    expect(shared.json.code).toBe("sub_address_shared");
    expect(shared.json.base).toBeUndefined();
  });

  test("flag marks the account and the list shows it", async () => {
    await policy("flag");
    const changed = await call("PATCH", "/users/ines", { email: "ines+dev@example.com" });
    expect(changed.status).toBe(200);
    const ines = (await listed()).find((u) => u.name === "ines")!;
    expect(ines.email).toBe("ines+dev@example.com");
    expect(ines.sub_address_of).toBe("ines@example.com");
    expect(ines.sub_address).toBe(true);
    const audit = await call("GET", "/audit");
    const entries = audit.data as unknown as { event: string; target?: string }[];
    expect(entries.some((e) => e.event === "account flagged as a sub-address" && e.target === "ines")).toBe(true);
  });
});
