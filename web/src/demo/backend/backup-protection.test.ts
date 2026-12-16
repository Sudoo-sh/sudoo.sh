// The demo keeps backups from deletion by hand as the panel does (backup-protection.ts, web/v1/backups.py): the newest
// backup of each instance, those younger than BACKUP_DELETE_PROTECT_HOURS, and production asks for its confirmation
// and "Confirm it's you". Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Backup } from "@/api/types";
import { answer } from "./api";
import { lockConfirmation } from "./confirm";
import { backups, instances, seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; code?: string; detail?: string; hours?: number; deletable_at?: string };

async function call(method: string, path: string, body?: unknown) {
  const [route, search] = path.split("?");
  const found = await answer(method, route!, new URLSearchParams(search ?? ""), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}

const HOUR = 3600;
const listed = async () => (await call("GET", "/backups")).body.data as Backup[];
const setHours = (value: number) => {
  settings.find((s) => s.key === "backup_delete_protect_hours")!.value = value;
};

/** Two more backups of `instance`: one three days old, and one taken an hour ago (its newest). */
function twoMore(instance: string): [Backup, Backup] {
  const newest = backups.find((b) => b.instance === instance)!;
  const now = Date.now() / 1000;
  const old = { ...newest, file: `${instance}__old.zip`, created: now - 72 * HOUR, kind: "manual" as const };
  const fresh = { ...newest, file: `${instance}__fresh.zip`, created: now - 2 * HOUR, kind: "manual" as const };
  const latest = { ...newest, file: `${instance}__latest.zip`, created: now - HOUR, kind: "manual" as const };
  backups.unshift(latest, fresh, old);
  return [old, fresh];
}

beforeAll(() => {
  session.signedIn = true;
});

describe("deleting backups in the demo", () => {
  beforeEach(() => {
    seedAll();
    setHours(24);
  });

  test("the newest backup and fresh ones are kept, with the reason", async () => {
    const development = [...instances.values()].find(
      (i) => i.stage !== "production" && backups.some((b) => b.instance === i.name),
    )!;
    const [old, fresh] = twoMore(development.name);
    const shown = await listed();
    const latest = shown.find((b) => b.file === `${development.name}__latest.zip`)!;
    expect(latest.delete_refusal?.code).toBe("backup_newest");
    expect(shown.find((b) => b.file === fresh.file)!.delete_refusal?.code).toBe("backup_too_new");
    expect(shown.find((b) => b.file === old.file)!.delete_refusal).toBeNull();

    const newest = await call("DELETE", `/backups/${latest.file}`);
    expect(newest.status).toBe(409);
    expect(newest.body.code).toBe("backup_newest");
    const tooNew = await call("DELETE", `/backups/${fresh.file}`);
    expect(tooNew).toMatchObject({ status: 409, body: { code: "backup_too_new", hours: 24 } });
    expect(tooNew.body.deletable_at).toMatch(/Z$/);
    expect((await call("DELETE", `/backups/${old.file}`)).status).toBe(204);
    setHours(0);
    expect((await call("DELETE", `/backups/${fresh.file}`)).status).toBe(204);
  });

  test("a production backup asks for its confirmation and Confirm it's you", async () => {
    const production = [...instances.values()].find(
      (i) => i.stage === "production" && backups.some((b) => b.instance === i.name),
    )!;
    const [old] = twoMore(production.name);
    expect((await listed()).find((b) => b.file === old.file)!.production).toBe(true);
    const unconfirmed = await call("DELETE", `/backups/${old.file}`);
    expect(unconfirmed.status).toBe(400);
    expect(unconfirmed.body.detail).toContain("confirm_production");
    lockConfirmation();
    const notYou = await call("DELETE", `/backups/${old.file}`, { confirm_production: true });
    expect(notYou).toMatchObject({ status: 403, body: { code: "confirm_required" } });
    expect(backups.some((b) => b.file === old.file)).toBe(true);
  });
});
