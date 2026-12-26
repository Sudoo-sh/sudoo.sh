// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { safeNext, webAddress } from "./safe-path";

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

describe("the address of a page the server names", () => {
  it.each(["https://github.com/apps/x", "http://10.0.0.5:8069/odoo", "/i/shop"])("keeps %s", (url) =>
    expect(webAddress(url)).toBe(url),
  );
  it.each([
    "javascript:alert(1)",
    " JavaScript:alert(1)",
    "data:text/html,x",
    "file:///etc/hosts",
    "http://[",
    "blob:x",
  ])("does not go to %s", (url) => expect(webAddress(url)).toBe("about:blank"));
});
