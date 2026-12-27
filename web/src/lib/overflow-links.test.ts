import { describe, expect, it } from "vitest";
import { hiddenLinks } from "./overflow-links";

describe("which tabs do not fit into the row", () => {
  it("is none when all of them fit, the space between them counted", () => {
    expect(hiddenLinks([100, 100, 100], 10, 320, 0)).toEqual([]);
    expect(hiddenLinks([100, 100, 100], 10, 310, 0)).toEqual([2]);
  });

  it("is the last ones when the open tab is among the first", () => {
    expect(hiddenLinks([100, 100, 100, 100], 0, 250, 1)).toEqual([2, 3]);
  });

  it("is never the open tab: it takes the place of the last ones that fitted", () => {
    expect(hiddenLinks([100, 100, 100, 100], 0, 250, 3)).toEqual([1, 2]);
    expect(hiddenLinks([100, 100, 100, 180], 0, 250, 3)).toEqual([0, 1, 2]);
  });

  it("leaves the open tab in a row that is too narrow for it", () => {
    expect(hiddenLinks([100, 100, 100], 0, 60, 1)).toEqual([0, 2]);
  });

  it("is the last ones when no tab is open", () => {
    expect(hiddenLinks([100, 100, 100], 0, 200, -1)).toEqual([2]);
  });

  it("forgives a pixel of rounding", () => {
    expect(hiddenLinks([100.3, 100.3], 0, 200, 0)).toEqual([]);
  });
});
