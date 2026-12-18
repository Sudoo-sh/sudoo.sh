import { describe, expect, it } from "vitest";
import { hiddenLinks, moreIsSelected } from "./overflow-links";

// the row is the scrolling area (its left and right edges on screen); each link is where it is drawn now
const row = { left: 100, right: 400 };
const at = (left: number, right: number) => ({ left, right });

describe("which tabs are out of sight", () => {
  it("is none when every tab is inside the row", () => {
    expect(hiddenLinks(row, [at(100, 180), at(186, 300), at(306, 400)])).toEqual([]);
  });

  it("is every tab past the end, cut or entirely", () => {
    expect(hiddenLinks(row, [at(100, 180), at(186, 300), at(306, 420), at(426, 500)])).toEqual([2, 3]);
  });

  it("is the tabs scrolled off the start too, once the row is scrolled", () => {
    // scrolled: the first tab is gone past the start, the second is cut, the rest are in sight
    expect(hiddenLinks(row, [at(-20, 60), at(66, 180), at(186, 300), at(306, 400)])).toEqual([0, 1]);
  });

  it("forgives a pixel of rounding at either edge", () => {
    expect(hiddenLinks(row, [at(99.5, 180), at(306, 400.6)])).toEqual([]);
  });
});

describe("whether More is drawn as the selected tab", () => {
  const tabs = [{ current: false }, { current: true }, { current: false }];

  it("is when the open tab is one of the tabs More lists", () => {
    expect(moreIsSelected(tabs, [1, 2])).toBe(true);
  });

  it("is not when the open tab is in sight in the row", () => {
    expect(moreIsSelected(tabs, [2])).toBe(false);
    expect(moreIsSelected(tabs, [])).toBe(false);
  });

  it("is not for an index past the tabs (a tab just removed)", () => {
    expect(moreIsSelected(tabs, [7])).toBe(false);
  });
});
