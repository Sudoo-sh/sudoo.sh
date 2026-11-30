import { describe, expect, it } from "vitest";
import { PICTURE_LIMIT, pictureProblem } from "@/lib/project-art";

describe("choosing a picture for a project", () => {
  it("refuses a file that is not a picture, before anything is sent", () => {
    expect(pictureProblem("icon", { size: 1000, type: "text/html" })).toBe("wrongType");
    expect(pictureProblem("icon", { size: 1000, type: "" })).toBe("wrongType");
    expect(pictureProblem("banner", { size: 1000, type: "application/pdf" })).toBe("wrongType");
  });
  it("refuses a picture over the size limit: 256 KB for an icon, 1 MB for a banner", () => {
    expect(PICTURE_LIMIT).toEqual({ icon: 262144, banner: 1048576 });
    expect(pictureProblem("icon", { size: 262144, type: "image/png" })).toBeNull();
    expect(pictureProblem("icon", { size: 262145, type: "image/png" })).toBe("tooBig");
    expect(pictureProblem("banner", { size: 1048577, type: "image/webp" })).toBe("tooBig");
  });
});
