import { beforeEach, describe, expect, it, vi } from "vitest";

const calls: string[] = [];
vi.mock("@/api/client", () => {
  class ApiError extends Error {
    constructor(
      public status: number,
      public detail: string,
    ) {
      super(detail);
    }
  }
  return {
    ApiError,
    csrfHeaders: () => ({}),
    api: {
      get: async (path: string) => {
        calls.push(`GET ${path}`);
        return { id: "up1", file_name: "a.zip", format: "zip", size: 10, received: 4, complete: false, chunk_size: 3 };
      },
      post: async (path: string) => {
        calls.push(`POST ${path}`);
        return { id: "up1", file_name: "a.zip", format: "zip", size: 10, received: 0, complete: false, chunk_size: 3 };
      },
    },
  };
});

import { uploadDump } from "./uploadDump";

const hooks = () => ({
  signal: new AbortController().signal,
  onProgress: vi.fn(),
  onResume: vi.fn(),
  onRetry: vi.fn(),
});
const file = () => new File(["0123456789"], "a.zip", { lastModified: 5 });

describe("uploadDump", () => {
  beforeEach(() => {
    calls.length = 0;
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
      removeItem: (k: string) => void store.delete(k),
      clear: () => store.clear(),
    });
  });

  it("sends the file in pieces of the size the server gave, and forgets the upload when done", async () => {
    let received = 0;
    const offsets: number[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      const offset = Number(new URL(url, "http://x").searchParams.get("offset"));
      offsets.push(offset);
      received = Math.min(10, offset + 3);
      return new Response(
        JSON.stringify({ data: { id: "up1", size: 10, received, complete: received === 10, chunk_size: 3 } }),
        {
          status: 200,
        },
      );
    });
    const h = hooks();
    const upload = await uploadDump("acme-dev", file(), h);
    expect(offsets).toEqual([0, 3, 6, 9]);
    expect(upload.complete).toBe(true);
    expect(localStorage.getItem("sudoo.import.acme-dev")).toBeNull();
    expect(calls[0]).toBe("POST /instances/acme-dev/imports");
  });

  it("continues an earlier upload of the same file from where the server stopped", async () => {
    localStorage.setItem("sudoo.import.acme-dev", JSON.stringify({ id: "up1", name: "a.zip", size: 10, modified: 5 }));
    const offsets: number[] = [];
    vi.stubGlobal("fetch", async (url: string) => {
      const offset = Number(new URL(url, "http://x").searchParams.get("offset"));
      offsets.push(offset);
      return new Response(
        JSON.stringify({ data: { id: "up1", size: 10, received: 10, complete: true, chunk_size: 3 } }),
        { status: 200 },
      );
    });
    const h = hooks();
    await uploadDump("acme-dev", file(), h);
    expect(h.onResume).toHaveBeenCalledWith(4);
    expect(offsets[0]).toBe(4);
    expect(calls).toEqual(["GET /instances/acme-dev/imports/up1"]);
  });

  it("does not retry a refusal", async () => {
    vi.stubGlobal(
      "fetch",
      async () => new Response(JSON.stringify({ detail: "The archive has no dump.sql." }), { status: 400 }),
    );
    await expect(uploadDump("acme-dev", file(), hooks())).rejects.toMatchObject({ status: 400 });
  });
});
