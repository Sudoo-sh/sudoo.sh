import { describe, expect, it } from "vitest";
import { pathPart, pathParts, resolvesElsewhere } from "./path-part";

/** What a browser asks the server for. */
const sent = (path: string) => new URL(path, "https://panel.test").pathname;

describe("pathPart", () => {
  it.each(["main", "fix#12", "50%", "a?b", "%2e%2e", "feature/x", "é", "a b", "..", ".", "a&b", "x\\y"])(
    "keeps %j one part of the address",
    (name) => {
      const address = sent(`/projects/p/branches/${pathPart(name)}/stage`);
      expect(address.split("/")).toHaveLength(6);
      expect(address).toMatch(/^\/projects\/p\/branches\/[^/]+\/stage$/);
    },
  );
  it("gives the server the name back", () => {
    for (const name of ["main", "fix#12", "50%", "a?b", "%2e%2e", "feature/x", "é"])
      expect(decodeURIComponent(pathPart(name))).toBe(name);
  });
  it("takes numbers", () => expect(pathPart(7)).toBe("7"));
});

describe("pathParts", () => {
  it("keeps the slashes of a branch", () => expect(pathParts("feature/x")).toBe("feature/x"));
  it.each(["feature/fix#1", "a/%2e%2e/%2e%2e/b", "a/../../b", "x/./y"])("keeps %j below its project", (name) => {
    const address = sent(`/projects/p/branches/${pathParts(name)}/stage`);
    expect(address.startsWith("/projects/p/branches/")).toBe(true);
    expect(address.split("/")).toHaveLength(5 + name.split("/").length);
  });
});

describe("resolvesElsewhere", () => {
  it.each(["/a/../b", "/a/%2e%2E/b", "/a/.", "/a/..?q=1", "/a/.%2e/b"])("is true for %j", (path) =>
    expect(resolvesElsewhere(path)).toBe(true),
  );
  it.each(["/a/b", "/a/v1..v2", "/a/.hidden", "/a?file=../b", "/a/%252e%252e/b", "/backups/x.tar.gz"])(
    "is false for %j",
    (path) => expect(resolvesElsewhere(path)).toBe(false),
  );
});
