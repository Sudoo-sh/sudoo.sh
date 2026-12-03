import { describe, expect, it } from "vitest";
import { safeNext } from "./safe-path";

describe("the page to return to after signing in", () => {
  it("keeps a path on this site, with its query and fragment", () => {
    expect(safeNext("/projects/acme?tab=branches#top")).toBe("/projects/acme?tab=branches#top");
    expect(safeNext("/")).toBe("/");
  });
  it.each([
    "//evil.example",
    "//evil.example/path",
    "/\\evil.example",
    "/\\/evil.example",
    "https://evil.example",
    "javascript:alert(1)",
    "evil.example",
    "/%0d%0a" + "\r\nX: y",
    "/\t/evil.example",
    "",
  ])("drops %j", (value) => {
    expect(safeNext(value)).toBe("/");
  });
  it("drops nothing when there is no value, and uses the fallback given", () => {
    expect(safeNext(null)).toBe("/");
    expect(safeNext(undefined, "/home")).toBe("/home");
  });
});
