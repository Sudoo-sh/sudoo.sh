import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const sent: { method: string; path: string; body?: unknown }[] = [];
let refuse = false;
vi.mock("@/api/client", () => ({
  api: {
    get: vi.fn(async () => ({})),
    put: vi.fn(async (path: string, body: Record<string, unknown>) => {
      sent.push({ method: "PUT", path, body });
      if (refuse) throw new Error("refused");
      return { "projects.view": "list", ...body };
    }),
    del: vi.fn(async (path: string) => {
      sent.push({ method: "DELETE", path });
    }),
  },
}));

import { applyChanges, oneOf, PREFERENCES_KEY, usePreference, type Preferences } from "./preferences";

/** Draw a component that reads one preference; returns what it read and its setter. */
function read<T>(client: QueryClient, key: string, start: T, valid?: (v: unknown) => v is T) {
  let found: readonly [T, (value: T) => void] | null = null;
  function Probe() {
    found = usePreference<T>(key, start, valid);
    return null;
  }
  renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <Probe />
    </QueryClientProvider>,
  );
  return found! as readonly [T, (value: T) => void];
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("usePreference", () => {
  let client: QueryClient;
  beforeEach(() => {
    sent.length = 0;
    refuse = false;
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  });

  it("reads a saved value, and the starting value until one is saved or when it is not valid", () => {
    expect(read(client, "projects.view", "grid")[0]).toBe("grid");
    client.setQueryData<Preferences>(PREFERENCES_KEY, { "projects.view": "list", "projects.sort": "colour" });
    expect(read(client, "projects.view", "grid")[0]).toBe("list");
    expect(read(client, "projects.sort", "recent", oneOf(["recent", "name"] as const))[0]).toBe("recent");
  });

  it("changes at once on the screen, then on the server", async () => {
    client.setQueryData<Preferences>(PREFERENCES_KEY, {});
    const [, set] = read(client, "projects.view", "grid");
    set("list");
    await tick();
    expect(client.getQueryData(PREFERENCES_KEY)).toEqual({ "projects.view": "list" });
    expect(sent).toEqual([{ method: "PUT", path: "/account/preferences", body: { "projects.view": "list" } }]);
  });

  it("choosing the starting value removes the saved one (null)", async () => {
    client.setQueryData<Preferences>(PREFERENCES_KEY, { "projects.view": "list" });
    const [, set] = read(client, "projects.view", "grid");
    set("grid");
    await tick();
    expect(sent[0]?.body).toEqual({ "projects.view": null });
    expect(client.getQueryData<Preferences>(PREFERENCES_KEY)?.["projects.view"]).not.toBe("grid");
  });

  it("puts the old value back when the server refuses", async () => {
    refuse = true;
    client.setQueryData<Preferences>(PREFERENCES_KEY, { "audit.size": 50 });
    const [, set] = read(client, "audit.size", 50);
    set(100);
    await tick();
    await tick();
    expect(client.getQueryData(PREFERENCES_KEY)).toEqual({ "audit.size": 50 });
  });
});

describe("applyChanges", () => {
  it("sets values and removes those set to null", () => {
    expect(applyChanges({ a: 1, b: 2 }, { a: null, c: 3 })).toEqual({ b: 2, c: 3 });
  });
});
