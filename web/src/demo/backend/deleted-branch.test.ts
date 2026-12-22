// The demo shows a branch deleted from the repository: one instance still running on it (Back up and download,
// Switch off, Delete instance) and one the project backed up and switched off. Run with `npm test`.

import { beforeAll, beforeEach, expect, test, vi } from "vitest";
import type { Instance, ProjectDetail } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { backups, seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

const get = async <T>(path: string) =>
  ((await answer("GET", path, new URLSearchParams(""), undefined)).body as { data: T }).data;

beforeAll(() => {
  session.signedIn = true;
});
beforeEach(() => {
  seedAll();
  seedTeams();
  seedProjects();
});

test("a deleted branch shows in the project's branch list and on its instance", async () => {
  const project = await get<ProjectDetail>("/projects/acme-retail");
  const gone = project.branches_list.find((b) => b.name === "gift-cards");
  expect(gone?.on_github).toBe(false);
  expect(gone?.instances).toEqual(["acme-retail-gift-cards"]);
  const instance = await get<Instance>("/instances/acme-retail-gift-cards");
  expect(instance.git.branch_deleted_on_github).toBe(true);
  expect(instance.git.branch_archived).toBeNull();
});

test("an archived one links the backup the project made", async () => {
  const instance = await get<Instance>("/instances/nile-logistics-night-routes");
  expect(instance.status).toBe("switched_off");
  const file = instance.git.branch_archived?.backup;
  expect(file).toBeTruthy();
  expect(backups.some((b) => b.file === file && b.instance === "nile-logistics-night-routes")).toBe(true);
});
