// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { api } from "./client";

afterEach(() => vi.unstubAllGlobals());

it("sends a call to the path it is written for, or not at all", async () => {
  const fetch = vi.fn(async (_url: string) => Response.json({ data: 1 }));
  vi.stubGlobal("fetch", fetch);
  await api.get("/backups?file=../x");
  expect(fetch).toHaveBeenCalledTimes(1);
  await expect(api.put("/projects/a/../b")).rejects.toThrow();
  await expect(api.del("/projects/a/%2E%2e/b")).rejects.toThrow();
  expect(fetch).toHaveBeenCalledTimes(1);
});
