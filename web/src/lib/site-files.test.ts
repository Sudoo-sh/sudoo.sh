import { describe, expect, it } from "vitest";
import { addSiteFiles, sitePart } from "./site-files";

describe("the files of a site's backup", () => {
  it("are told by the names bench gives them, as the server does", () => {
    const stamp = "20261225_084114-old_example-";
    expect(sitePart(`${stamp}database.sql.gz`)).toBe("database.sql.gz");
    expect(sitePart(`${stamp}files.tar`)).toBe("files.tar");
    expect(sitePart(`${stamp}files.tgz`)).toBe("files.tar");
    expect(sitePart(`${stamp}private-files.tar`)).toBe("private-files.tar");
    expect(sitePart(`${stamp}private-files-enc.tgz`)).toBe("private-files.tar");
    expect(sitePart(`${stamp}site_config_backup.json`)).toBe("site_config.json");
    expect(["old.zip", "old.sql", "package.json"].map(sitePart)).toEqual([null, null, null]);
  });

  it("add up, the last one of a part counts, and others are named", () => {
    const file = (name: string) => new File(["x"], name);
    const first = addSiteFiles({}, [file("a-database.sql.gz"), file("notes.txt")]);
    expect(first.unknown).toEqual(["notes.txt"]);
    const second = addSiteFiles(first.files, [file("b-database.sql.gz"), file("b-files.tar")]);
    expect(Object.entries(second.files).map(([part, one]) => [part, one.name])).toEqual([
      ["database.sql.gz", "b-database.sql.gz"],
      ["files.tar", "b-files.tar"],
    ]);
  });
});
