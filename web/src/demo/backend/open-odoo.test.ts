// The demo's Open Odoo (open-odoo.ts, api.ts) through its /api/v1: the default user and its fallback, the project's
// and branch's settings with the server's lock, and the sign-in link. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { OpenOdooSettings } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; code?: string; login?: string; detail?: string };

async function call(method: string, path: string, body?: unknown) {
  const [route, search] = path.split("?");
  const found = await answer(method, route!, new URLSearchParams(search ?? ""), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

const set = (key: string, value: unknown) => {
  const found = settings.find((s) => s.key === key)!;
  found.value = value as typeof found.value;
};

beforeAll(() => {
  session.signedIn = true;
});

describe("Open Odoo in the demo", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("a project's settings follow the server until it sets its own", async () => {
    const read = (await call("GET", "/projects/acme-retail/open-odoo")).body.data as OpenOdooSettings;
    expect(read.default_user).toEqual({ value: "admin", source: "server" });
    expect(read.production_confirmation.value).toBe("any_second_factor");
    const changed = await call("PUT", "/projects/acme-retail/open-odoo", { default_user: "lena@acme.example" });
    expect(changed.status).toBe(200);
    expect((changed.body.data as OpenOdooSettings).default_user).toEqual({
      value: "lena@acme.example",
      source: "project",
    });
    const branch = (await call("GET", "/projects/acme-retail/branches/main/open-odoo")).body.data as OpenOdooSettings;
    expect(branch.default_user.source).toBe("project");
  });

  test("a server lock refuses a weaker value and allows a stricter one", async () => {
    set("open_production_confirmation_locked", true);
    const weaker = await call("PUT", "/projects/acme-retail/open-odoo", { production_confirmation: "off" });
    expect(weaker.status).toBe(400);
    const stricter = await call("PUT", "/projects/acme-retail/open-odoo", { production_confirmation: "passkey_only" });
    expect(stricter.status).toBe(200);
    expect((stricter.body.data as OpenOdooSettings).production_confirmation.locked_by).toBe("server");
    set("open_production_confirmation_locked", false);
  });

  test("Open Odoo signs in as the default user, and asks to choose one when it is missing", async () => {
    const instances = (await call("GET", "/instances")).body.data as { name: string; stage: string; status: string;
      project?: { id: string } | null }[]; // prettier-ignore
    const dev = instances.find(
      (i) => i.project?.id === "acme-retail" && i.stage !== "production" && i.status === "online",
    );
    expect(dev).toBeTruthy();
    const link = await call("POST", `/instances/${dev!.name}/connect`, { default: true });
    expect(link.status).toBe(201);
    expect((link.body.data as { login: string }).login).toBe("admin");
    await call("PUT", "/projects/acme-retail/open-odoo", { default_user: "nobody" });
    const refused = await call("POST", `/instances/${dev!.name}/connect`, { default: true });
    expect(refused.status).toBe(409);
    expect(refused.body.code).toBe("default_user_missing");
    expect(refused.body.login).toBe("nobody");
  });
});
