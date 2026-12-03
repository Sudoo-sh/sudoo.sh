import { describe, expect, it, vi } from "vitest";
import { watchRestoredPages } from "./restored-page";

function target() {
  let listener: (event: { persisted?: boolean }) => void = () => {};
  return {
    addEventListener: (_type: "pageshow", fn: typeof listener) => {
      listener = fn;
    },
    fire: (persisted: boolean) => listener({ persisted }),
  };
}

describe("a page restored from the back/forward cache", () => {
  it("drops everything it holds and asks again", () => {
    const client = { resetQueries: vi.fn() };
    const page = target();
    watchRestoredPages(client, page);
    page.fire(true);
    expect(client.resetQueries).toHaveBeenCalledTimes(1);
  });
  it("leaves an ordinary page load alone", () => {
    const client = { resetQueries: vi.fn() };
    const page = target();
    watchRestoredPages(client, page);
    page.fire(false);
    expect(client.resetQueries).not.toHaveBeenCalled();
  });
});
