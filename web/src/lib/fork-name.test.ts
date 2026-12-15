import { describe, expect, it } from "vitest";
import { forkName } from "./fork-name";

describe("forkName", () => {
  it("adds the suffix to the branch's name", () => {
    expect(forkName("main", ["main"], "-fork")).toBe("main-fork");
  });

  it("counts up while the name is taken", () => {
    expect(forkName("main", ["main", "main-fork"], "-fork")).toBe("main-fork-2");
    expect(forkName("main", ["main", "main-fork", "main-fork-2"], "-fork")).toBe("main-fork-3");
  });

  it("keeps slashes of the source and uses the setting's suffix", () => {
    expect(forkName("feature/invoices", [], "-copy")).toBe("feature/invoices-copy");
  });

  it("falls back to -fork without a suffix", () => {
    expect(forkName("dev", [], undefined)).toBe("dev-fork");
    expect(forkName("dev", [], "")).toBe("dev-fork");
  });

  it("stays within git's 200 characters", () => {
    const long = "a".repeat(199);
    const found = forkName(long, [], "-fork");
    expect(found.length).toBeLessThanOrEqual(200);
    expect(found.endsWith("-fork")).toBe(true);
  });
});
