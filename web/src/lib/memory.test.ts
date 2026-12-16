import { describe, expect, it } from "vitest";
import { memoryBytes, memoryText } from "./memory";

const GIB = 1024 ** 3;

describe("a quantity of memory as typed", () => {
  it.each([
    ["2g", "2g"],
    ["2G", "2g"],
    ["2GB", "2g"],
    ["2gb", "2g"],
    ["2 GB", "2g"],
    ["2GiB", "2g"],
    ["1.5Gb", "1.5g"],
    ["512m", "512m"],
    ["512MB", "512m"],
    ["512 mib", "512m"],
    ["1048576KB", "1048576k"],
    ["0", "0"],
  ])("reads %s as %s", (typed, kept) => {
    expect(memoryText(typed)).toBe(kept);
    expect(memoryBytes(typed)).toBe(memoryBytes(kept));
  });

  it("counts 1 GB as 1024 MB, as Docker does", () => {
    expect(memoryBytes("2GB")).toBe(2 * GIB);
    expect(memoryBytes("512MiB")).toBe(GIB / 2);
  });

  it.each(["2", "2 TB", "lots", "", "-1g", "2gbx"])("does not read %j", (typed) => {
    expect(memoryText(typed)).toBeNull();
    expect(memoryBytes(typed)).toBe(0);
  });
});
