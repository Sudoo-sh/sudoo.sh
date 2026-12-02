import { describe, expect, it } from "vitest";
import { PROVIDER_GROUPS, PROVIDERS, shownForProvider } from "./offsite-providers";

describe("off-site storage settings groups", () => {
  it("show only the chosen provider's group", () => {
    expect(shownForProvider("offsiteSftp", "sftp")).toBe(true);
    expect(shownForProvider("offsiteS3", "sftp")).toBe(false);
    expect(shownForProvider("offsiteWebdav", "gdrive")).toBe(false);
    expect(shownForProvider("offsiteGdrive", "gdrive")).toBe(true);
  });
  it("always show the groups that belong to no provider", () => {
    for (const provider of PROVIDERS) {
      expect(shownForProvider("offsiteStorage", provider)).toBe(true);
      expect(shownForProvider("offsiteRules", provider)).toBe(true);
      expect(shownForProvider("backups", provider)).toBe(true);
    }
  });
  it("give every provider exactly one group", () => {
    expect(Object.values(PROVIDER_GROUPS).sort()).toEqual([...PROVIDERS].sort());
  });
});
