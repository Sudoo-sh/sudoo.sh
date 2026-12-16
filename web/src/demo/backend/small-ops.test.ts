// The demo's backend for the small operations, through its own /api/v1 as the web app calls them: Restore to a new
// instance, the keep policy, typing the name before a deletion, and the live log view's settings. Run with `npm test`.

import { afterAll, beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Backup, Instance, RestoreTargets } from "@/api/types";
import { answer } from "./api";
import { suggestedName } from "./restore-to-new";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; detail?: string; meta?: Record<string, unknown> };

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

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

async function sourceWithBackup(): Promise<{ instance: Instance; backup: Backup }> {
  const list = (await call("GET", "/instances")).body.data as Instance[];
  const backups = (await call("GET", "/backups")).body.data as Backup[];
  for (const instance of list)
    if (instance.project && instance.stage === "development") {
      const backup = backups.find((b) => b.instance === instance.name);
      if (backup) return { instance, backup };
    }
  throw new Error("no development instance with a backup in the demo");
}

describe("restore to a new instance", () => {
  test("offers its own branch first and makes a new instance from the backup", async () => {
    const { instance, backup } = await sourceWithBackup();
    const targets = (await call("GET", `/instances/${instance.name}/restore-to-new`)).body.data as RestoreTargets;
    expect(targets.reason).toBeNull();
    expect(targets.available).toBe(true);
    expect(targets.branches[0]!.name).toBe(instance.git.branch);
    expect(targets.name).toMatch(/-restored-\d{6}$/);
    expect(targets.branches.every((b, i) => i === 0 || b.stage !== "production")).toBe(true);
    const created = await call("POST", `/instances/${instance.name}/restore-to-new`, { file: backup.file });
    expect(created.status).toBe(202);
    const job = created.body.data as { instance: string };
    expect(job.instance).toBe(targets.name);
    const made = (await call("GET", `/instances/${job.instance}`)).body.data as Instance;
    expect(made.from_backup?.file).toBe(backup.file);
    expect(made.from_backup?.instance).toBe(instance.name);
  });
  test("follows its settings: switched off, and the name pattern", async () => {
    const { instance } = await sourceWithBackup();
    await call("PATCH", "/settings", { restore_to_new_name: "copy-{instance}" });
    expect(suggestedName("shop")).toBe("copy-shop");
    await call("PATCH", "/settings", { restore_to_new_instance: false });
    const targets = (await call("GET", `/instances/${instance.name}/restore-to-new`)).body.data as RestoreTargets;
    expect(targets.available).toBe(false);
    expect((await call("GET", "/session")).body.data).toMatchObject({ restore_to_new_instance: false });
  });
});

describe("the other settings", () => {
  test("the keep policy, the typed confirmation and the live log view", async () => {
    const policy = (await call("GET", "/backups/keep-policy")).body.data as Record<string, unknown>;
    expect(policy).toMatchObject({ retention: true, other: { daily: 7, weekly: 4, monthly: 3 } });
    const me = (await call("GET", "/session")).body.data as Record<string, unknown>;
    expect(me.confirm_by_typing).toBe(true);
    expect(me.confirm_by_typing_actions).toContain("delete");
    const { instance } = await sourceWithBackup();
    const files = (await call("GET", `/instances/${instance.name}/logs/files`)).body.meta!;
    expect(files).toMatchObject({ view_lines: 500, refresh_seconds: [5, 30, 60] });
    expect((await call("DELETE", `/instances/${instance.name}`, { confirm: true })).status).toBe(400);
    await call("PATCH", "/settings", { confirm_by_typing: false });
    expect((await call("DELETE", `/instances/${instance.name}`, { confirm: true })).status).toBe(202);
  });

  test("restarting production asks for its confirmation until the setting is turned off", async () => {
    const list = (await call("GET", "/instances")).body.data as Instance[];
    const production = list.find((i) => i.stage === "production" && !i.current_job && i.status === "online")!;
    const other = list.find((i) => i.stage !== "production" && !i.current_job && i.status === "online")!;
    const restart = (name: string, body: object) => call("POST", `/instances/${name}/actions/restart`, body);
    expect(((await call("GET", "/session")).body.data as Record<string, unknown>).confirm_production_restart).toBe(
      true,
    );
    const refused = await restart(production.name, {});
    expect(refused.status).toBe(400);
    expect(refused.body.detail).toContain("confirm_production");
    expect((await restart(other.name, {})).status).toBe(202);
    await call("PATCH", "/settings", { confirm_production_restart: false });
    expect(((await call("GET", "/session")).body.data as Record<string, unknown>).confirm_production_restart).toBe(
      false,
    );
    expect((await restart(production.name, {})).status).toBe(202);
    await call("PATCH", "/settings", { confirm_production_restart: true });
  });
});
