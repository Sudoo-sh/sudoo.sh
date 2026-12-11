import { describe, expect, it } from "vitest";
import { linksThatFit } from "./overflow-links";

describe("project tab overflow", () => {
  it("shows every link when they fit without needing a menu", () => {
    expect(linksThatFit(212, 6, [100, 106], 65)).toBe(2);
  });
  it("reserves the menu width and gaps only when there is overflow", () => {
    expect(linksThatFit(211, 6, [100, 106], 65)).toBe(1);
    expect(linksThatFit(170, 6, [100, 106], 65)).toBe(0);
  });
  it("preserves the order and offers More even if no individual link fits", () => {
    expect(linksThatFit(130, 6, [100, 40, 40], 65)).toBe(0);
  });
});
