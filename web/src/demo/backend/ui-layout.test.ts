// The demo's interface layout (ui-layout.ts, as src/sudoo/web/v1/ui_layout.py): only those with ui.customise change
// it, each role reads its own rules, protected parts are left out, and an import is previewed first. Run with
// `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import { answer } from "./api";
import "./ui-layout";
import { resetLayout } from "./ui-layout";
import { seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  const json = (found.body ?? {}) as { data?: unknown; meta?: Record<string, unknown>; code?: string };
  return { status: found.status, data: json.data as Record<string, unknown>, meta: json.meta, code: json.code };
}

const set = (key: string, value: unknown) => {
  settings.find((s) => s.key === key)!.value = value as never;
};
const hide = (target: string, roles: unknown = "everyone") => ({ target, action: "hide", roles });

beforeAll(() => {
  session.signedIn = true;
});

describe("the interface layout in the demo", () => {
  beforeEach(() => {
    seedAll();
    resetLayout();
    session.role = "super_admin";
    set("ui_customisation", true);
    set("ui_customisation_roles", "super_admins");
    set("ui_customisation_import_confirm", false);
  });

  test("a super admin saves; protected parts are left out; each role reads its own rules", async () => {
    const saved = await call("PUT", "/ui-layout", {
      version: 0,
      rules: [hide("menu:/activity"), hide("menu:/products"), hide("menu:/help", ["viewer"])],
    });
    expect(saved.status).toBe(200);
    expect((saved.meta?.dropped as unknown[]).length).toBe(1);
    session.role = "admin";
    expect((await call("GET", "/ui-layout")).data.rules).toEqual([hide("menu:/products")]);
    session.role = "viewer";
    expect((await call("GET", "/ui-layout")).data.rules).toEqual([
      hide("menu:/products"),
      hide("menu:/help", ["viewer"]),
    ]);
  });

  test("an administrator may not, until the setting gives administrators the right", async () => {
    session.role = "admin";
    expect((await call("PUT", "/ui-layout", { version: 0, rules: [] })).status).toBe(403);
    set("ui_customisation_roles", "admins");
    expect((await call("PUT", "/ui-layout", { version: 0, rules: [] })).status).toBe(200);
  });

  test("a stale save is refused, and switched off no rule applies", async () => {
    await call("PUT", "/ui-layout", { version: 0, rules: [hide("menu:/products")] });
    expect((await call("PUT", "/ui-layout", { version: 0, rules: [] })).status).toBe(409);
    set("ui_customisation", false);
    expect((await call("GET", "/ui-layout")).data).toMatchObject({ rules: [], enabled: false });
  });

  test("an import is previewed first and refused when it is not a layout", async () => {
    const document = { kind: "sudoo-ui-layout", schema: 1, rules: [hide("menu:/products")] };
    const preview = await call("POST", "/ui-layout/import", { document, dry_run: true });
    expect(preview.data.rules).toEqual([hide("menu:/products")]);
    expect((await call("GET", "/ui-layout/document")).data.version).toBe(0);
    expect((await call("POST", "/ui-layout/import", { document: { kind: "x" } })).status).toBe(400);
    expect((await call("POST", "/ui-layout/import", { document })).status).toBe(200);
    expect((await call("GET", "/ui-layout/versions")).data).toMatchObject([{ change: "import" }]);
  });
});
