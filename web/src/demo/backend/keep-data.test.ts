// Keeping the data of a deleted instance's backup as it is, in the demo (web/v1/instances.py _keep_data_refusal).

import { afterAll, beforeAll, beforeEach, expect, test, vi } from "vitest";
import type { Backup, KeepDataOffer } from "@/api/types";
import { answer } from "./api";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

const NAME = "acme-retail-black-friday";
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

const call = async (method: string, path: string, query: Record<string, string> = {}, body?: unknown) => {
  const found = await answer(method, path, new URLSearchParams(query), body);
  return { status: found.status, data: (found.body as { data?: unknown }).data };
};

test("it is offered under the deleted instance's name only, and the creation then neutralises nothing", async () => {
  const file = ((await call("GET", "/backups")).data as Backup[]).find((b) => b.instance === NAME)!.file;
  const project = { repo: "https://github.com/acme-group/acme-retail", branch: "main", version: "18.0" };
  const offer = async (name: string, stage = "staging") =>
    (await call("GET", "/instance-plan/keep-data", { file, name, stage, ...project })).data as KeepDataOffer;
  expect(await offer("something-else")).toMatchObject({ offered: false, code: "name", instance: NAME });
  expect(await offer(NAME)).toMatchObject({ offered: true, code: null });
  await call("PATCH", "/settings", {}, { recreate_keep_data: false });
  expect((await offer(NAME)).code).toBe("off");
  await call("PATCH", "/settings", {}, { recreate_keep_data: true });

  const wanted = { ...project, edition: "enterprise", stage: "staging", from_backup: file };
  expect((await call("POST", "/instances", {}, { ...wanted, name: "other", keep_data: true })).status).toBe(409);
  const kept = await call("POST", "/instances", {}, { ...wanted, name: NAME, keep_data: true });
  expect(kept.status).toBe(202);
  expect(JSON.stringify(kept.data)).not.toContain("Neutralising");
});
