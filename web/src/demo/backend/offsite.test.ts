// The demo's off-site copies (offsite.ts) through the demo's own /api/v1, as the off-site package's web part calls
// it: the storage each copy is in, switching the storage in Settings, "Copy now", testing the storage, and a download
// that the demo refuses (nothing in it is real). Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { Backup, OffsiteCopy, OffsiteState } from "@/api/types";
import { answer } from "./api";
import { setFilesForTests, setPlan } from "./premium";
import { backups, instances, seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

type Body = { data?: unknown; detail?: string };

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  return { status: found.status, body: (found.body ?? {}) as Body };
}
const data = async <T>(path: string) => (await call("GET", path)).body.data as T;
const setTo = (key: string, value: string | boolean) => {
  const found = settings.find((s) => s.key === key)!;
  found.value = value;
};

beforeAll(() => {
  session.signedIn = true;
});

describe("off-site storage providers in the demo", () => {
  beforeEach(() => {
    session.role = "super_admin";
    setFilesForTests({
      offsite: {
        version: "1.0.0",
        routes: [],
        sections: [],
        styles: [],
        strings: "ui/strings.json",
        files: { "ui/offsite.js": "a".repeat(64), "ui/strings.json": "b".repeat(64) },
      },
    });
    seedAll();
    setPlan("business");
    setTo("offsite_provider", "s3");
  });

  test("copies are labelled with their storage, the older ones still in the earlier one", async () => {
    const copies = await data<OffsiteCopy[]>("/offsite/copies");
    const providers = new Set(copies.map((c) => c.provider));
    expect(providers).toEqual(new Set(["s3", "sftp"]));
    const sftp = copies.find((c) => c.provider === "sftp")!;
    expect(sftp.location).toBe("sudoo@backup.example.com:sudoo-backups");
  });

  test("switching the storage changes where new copies go and what is tested", async () => {
    expect((await data<OffsiteState>("/offsite")).provider).toBe("s3");
    setTo("offsite_provider", "webdav");
    let state = await data<OffsiteState>("/offsite");
    expect(state).toMatchObject({ provider: "webdav", configured: false, active: false });
    expect((await call("POST", "/offsite/test")).status).toBe(409);
    setTo("offsite_webdav_url", "https://cloud.example.com/remote.php/dav/files/backup/sudoo");
    state = await data<OffsiteState>("/offsite");
    expect(state).toMatchObject({ provider: "webdav", configured: true, active: true });
    const tested = await call("POST", "/offsite/test");
    expect(tested.status).toBe(200);
    expect(tested.body.data).toMatchObject({ provider: "webdav" });
  });

  test("Copy now copies a chosen backup to the current storage, once", async () => {
    setTo("offsite_provider", "sftp");
    // a backup of a staging instance: the rules do not copy it, so it has no copy yet
    const backup: Backup = backups.find((b) => instances.get(b.instance)?.stage === "staging")!;
    const id = `${backup.instance}__${backup.stamp}__${backup.kind}`;
    expect((await data<OffsiteCopy[]>("/offsite/copies")).some((c) => c.id === id)).toBe(false);
    expect((await call("POST", "/offsite/copies", { backup: backup.file })).status).toBe(202);
    const copy = (await data<OffsiteCopy[]>("/offsite/copies")).find((c) => c.id === id)!;
    expect(copy).toMatchObject({ provider: "sftp", status: "uploading" });
    expect((await call("POST", "/offsite/copies", { backup: backup.file })).status).toBe(409);
    expect((await call("POST", "/offsite/copies", { backup: "nothing.zip" })).status).toBe(404);
  });

  test("Copy now needs backups.manage", async () => {
    session.role = "viewer";
    expect((await call("POST", "/offsite/copies", { backup: backups[0]!.file })).status).toBe(403);
  });

  test("a download is refused in the demo, with a plain reason", async () => {
    const [copy] = await data<OffsiteCopy[]>("/offsite/copies");
    const found = await call("GET", `/offsite/copies/${copy!.id}/files/${copy!.files[0]!.name}`);
    expect(found.status).toBe(409);
    expect(found.body.detail).toContain("not available in the demo");
  });
});
