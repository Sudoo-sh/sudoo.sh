import { describe, expect, it } from "vitest";
import { nextRadio, rovingTabIndex } from "./radio-group";

describe("arrow keys move the choice inside a group of radio options", () => {
  it("steps forward and back, wrapping at the ends", () => {
    expect(nextRadio(0, [true, true, true], "ArrowDown", false)).toBe(1);
    expect(nextRadio(2, [true, true, true], "ArrowRight", false)).toBe(0);
    expect(nextRadio(0, [true, true, true], "ArrowUp", false)).toBe(2);
  });

  it("follows the reading direction for left and right", () => {
    expect(nextRadio(0, [true, true, true], "ArrowLeft", true)).toBe(1);
    expect(nextRadio(0, [true, true, true], "ArrowRight", true)).toBe(2);
  });

  it("jumps to the first and last options with Home and End", () => {
    expect(nextRadio(1, [true, true, true], "Home", false)).toBe(0);
    expect(nextRadio(0, [true, true, true], "End", false)).toBe(2);
  });

  it("skips options that cannot be chosen", () => {
    expect(nextRadio(0, [true, false, true], "ArrowDown", false)).toBe(2);
    expect(nextRadio(0, [true, true, false], "End", false)).toBe(1);
  });

  it("ignores other keys", () => {
    expect(nextRadio(0, [true, true], "Enter", false)).toBeNull();
  });
});

describe("only one option of a group is a Tab stop", () => {
  it("is the chosen option, or the first one while none is chosen", () => {
    expect(rovingTabIndex(true, 3, true)).toBe(0);
    expect(rovingTabIndex(false, 0, true)).toBe(-1);
    expect(rovingTabIndex(false, 0, false)).toBe(0);
    expect(rovingTabIndex(false, 1, false)).toBe(-1);
  });
});
