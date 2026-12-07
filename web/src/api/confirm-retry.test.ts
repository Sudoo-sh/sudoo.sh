import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, setConfirmHandler } from "./client";

vi.mock("@/i18n", async () => {
  const common = (await import("@/i18n/common")).default;
  return { words: () => common.en, useT: () => common.en };
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const refused = (methods = ["totp", "recovery"]) =>
  json({ status: 403, detail: "This needs a fresh check that it is you.", code: "confirm_required", methods }, 403);

afterEach(() => {
  vi.unstubAllGlobals();
  setConfirmHandler(null);
});

describe("a change refused for want of a confirmation", () => {
  it("opens the dialog with the methods of the answer, then sends the same request again once", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(refused(["passkey", "totp"]))
      .mockResolvedValueOnce(json({ data: { ok: 1 } }));
    vi.stubGlobal("fetch", fetchMock);
    const handler = vi.fn(async () => true);
    setConfirmHandler(handler);
    expect(await api.post("/account/recovery-codes", { a: 1 })).toEqual({ ok: 1 });
    expect(handler).toHaveBeenCalledWith(["passkey", "totp"]);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [first, second] = fetchMock.mock.calls as unknown as [[string, RequestInit], [string, RequestInit]];
    expect(second[0]).toBe(first[0]);
    expect(second[1].method).toBe("POST");
    expect(second[1].body).toBe(JSON.stringify({ a: 1 }));
  });

  it("gives up after one retry: a second refusal reaches the caller", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(refused()).mockResolvedValueOnce(refused()));
    const handler = vi.fn(async () => true);
    setConfirmHandler(handler);
    const error = await api.del("/tokens/t1").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("confirm_required");
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("does not send again when the person closes the dialog", async () => {
    const fetchMock = vi.fn().mockResolvedValue(refused());
    vi.stubGlobal("fetch", fetchMock);
    setConfirmHandler(async () => false);
    const error = await api.del("/account/passkeys/p1").catch((e: unknown) => e);
    expect((error as ApiError).status).toBe(403);
    expect((error as ApiError).code).toBe("confirm_cancelled");
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("shares one dialog between calls refused at the same time", async () => {
    let calls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) => (calls++ < 2 ? refused() : json({ data: path }))),
    );
    let release: (ok: boolean) => void = () => {};
    const handler = vi.fn(() => new Promise<boolean>((resolve) => (release = resolve)));
    setConfirmHandler(handler);
    const both = Promise.all([api.post("/a", {}), api.post("/b", {})]);
    await vi.waitFor(() => expect(handler).toHaveBeenCalled());
    release(true);
    await both;
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it("leaves other refusals alone, with their own code", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ status: 403, detail: "Set one up first.", code: "second_factor_required" }, 403)),
    );
    const handler = vi.fn(async () => true);
    setConfirmHandler(handler);
    const error = (await api.patch("/settings", { passkeys: true }).catch((e: unknown) => e)) as ApiError;
    expect(error.code).toBe("second_factor_required");
    expect(handler).not.toHaveBeenCalled();
  });
});
