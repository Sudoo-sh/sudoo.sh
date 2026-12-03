import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, call } from "./client";

vi.mock("@/i18n", async () => {
  const common = (await import("@/i18n/common")).default;
  return { words: () => common.en, useT: () => common.en };
});

const answer = (data: unknown, status = 200) =>
  new Response(JSON.stringify({ data }), { status, headers: { "Content-Type": "application/json" } });

afterEach(() => vi.unstubAllGlobals());

describe("a change sent twice at once", () => {
  it("is sent once, and both callers get the answer", async () => {
    let release: (r: Response) => void = () => {};
    const fetchMock = vi.fn(() => new Promise<Response>((resolve) => (release = resolve)));
    vi.stubGlobal("fetch", fetchMock);
    const first = call("POST", "/projects", { name: "acme" });
    const second = call("POST", "/projects", { name: "acme" });
    release(answer({ id: "p1" }));
    expect(await first).toEqual({ data: { id: "p1" } });
    expect(await second).toEqual({ data: { id: "p1" } });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
  it("is sent again once the first answer is in, and when the body differs", async () => {
    const fetchMock = vi.fn(async () => answer({ ok: true }));
    vi.stubGlobal("fetch", fetchMock);
    await call("POST", "/projects", { name: "acme" });
    await call("POST", "/projects", { name: "acme" });
    await Promise.all([call("POST", "/projects", { name: "a" }), call("POST", "/projects", { name: "b" })]);
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });
  it("forgets a failed change, so the retry goes out", async () => {
    const fetchMock = vi.fn(async () => answer(null, 500));
    vi.stubGlobal("fetch", fetchMock);
    await expect(call("DELETE", "/x/1")).rejects.toBeInstanceOf(ApiError);
    await expect(call("DELETE", "/x/1")).rejects.toBeInstanceOf(ApiError);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
  it("shows a dropped connection in words, not as 'Failed to fetch'", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))),
    );
    await expect(call("GET", "/session")).rejects.toMatchObject({
      status: 0,
      detail: expect.stringContaining("cannot be reached"),
    });
  });
});
