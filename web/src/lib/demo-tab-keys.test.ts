import { describe, expect, it } from "vitest";
import { demoTabForKey } from "./demo-tab-keys";

describe("Demos tabs", () => {
  it.each(["instances", "requests"] as const)("Home and End go to fixed endpoints from %s", (tab) => {
    expect(demoTabForKey(tab, "Home")).toBe("instances");
    expect(demoTabForKey(tab, "End")).toBe("requests");
  });
  it.each(["ArrowLeft", "ArrowRight"])("%s wraps in the two-tab row", (key) => {
    expect(demoTabForKey("instances", key)).toBe("requests");
    expect(demoTabForKey("requests", key)).toBe("instances");
  });
  it("leaves other keys alone", () => expect(demoTabForKey("instances", "Tab")).toBeUndefined());
});
