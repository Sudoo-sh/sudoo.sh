import { expect, it } from "vitest";
import { shellWord } from "./shell-word";

it("leaves plain names as they are", () => {
  for (const name of ["20.0", "feature/x", "origin/fix-12", "https://github.com/Acme/Shop.git", "git@host:a/b.git"])
    expect(shellWord(name)).toBe(name);
});

it("quotes any other, as one word", () => {
  expect(shellWord("a;b")).toBe("'a;b'");
  expect(shellWord("fix(#12) $(x) `y` & z")).toBe("'fix(#12) $(x) `y` & z'");
  expect(shellWord("it's")).toBe(`'it'\\''s'`);
  expect(shellWord("é")).toBe("'é'");
  expect(shellWord("")).toBe("''");
});
