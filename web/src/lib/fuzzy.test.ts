import { describe, expect, it } from "vitest";
import { rank, score, scoreWord } from "./fuzzy";

describe("fuzzy matching", () => {
  it("finds letters in order, not necessarily together", () => {
    expect(scoreWord("acmprd", "acme-prod")).not.toBeNull();
    expect(scoreWord("dorp", "acme-prod")).toBeNull();
  });

  it("prefers the start of the text, then the start of a word, then anywhere", () => {
    const start = scoreWord("acme", "acme-prod")!;
    const word = scoreWord("prod", "acme-prod")!;
    const inside = scoreWord("rod", "acme-prod")!;
    expect(start).toBeGreaterThan(word);
    expect(word).toBeGreaterThan(inside);
  });

  it("needs every word typed, in any of the texts", () => {
    expect(score("logs acme", ["Logs of acme-prod", "instance"])).not.toBeNull();
    expect(score("logs zebra", ["Logs of acme-prod"])).toBeNull();
  });

  it("ranks the best match first and keeps the order of ties", () => {
    const items = ["Settings", "Acme ERP", "acme-staging", "Audit log"];
    expect(rank(items, "acme", (item) => [item])).toEqual(["Acme ERP", "acme-staging"]);
    expect(rank(items, "", (item) => [item], 2)).toEqual(["Settings", "Acme ERP"]);
    expect(rank(items, "st", (item) => [item])[0]).toBe("acme-staging");
  });

  it("is not fooled by case", () => {
    expect(scoreWord("erp", "Acme ERP")).not.toBeNull();
  });

  it("matches everything with an empty word", () => {
    expect(scoreWord("", "acme")).toBe(0);
  });

  it("scores a match as written by where it is and how long it is", () => {
    expect(scoreWord("acme", "acme-prod")).toBe(1540); // 1000, + 500 at the start, + 10 per letter
    expect(scoreWord("prod", "acme-prod")).toBe(1285); // 1000 - 5 (its place), + 250 at a word's start, + 40
    expect(scoreWord("rod", "acme-prod")).toBe(1024); // 1000 - 6, + 30
    expect(scoreWord("rod", "xrod")).toBeGreaterThan(scoreWord("rod", "xxrod")!); // earlier is better
    expect(scoreWord("acme", "acme")).toBeGreaterThan(scoreWord("acm", "acme")!); // more letters typed is better
  });

  it("puts a word's start far away above the inside of a word close by", () => {
    expect(scoreWord("prod", "xxxxxxxx prod")).toBeGreaterThan(scoreWord("prod", "xprod")!);
    expect(scoreWord("erp", "acme erp")).toBeGreaterThan(scoreWord("erp", "acmeerp")!);
  });

  it("puts a match as written above letters spread out", () => {
    expect(scoreWord("cm", "acme")).toBeGreaterThan(scoreWord("ae", "acme")!);
  });

  it("scores spread letters: next to each other, at word starts, and few skipped are better", () => {
    expect(scoreWord("abc", "abxc")).toBe(64); // a: 10 + 20 (start); b: 10 + 15 (next to a); c: 10 - 1 (skipped one)
    expect(scoreWord("abc", "abxc")).toBeGreaterThan(scoreWord("abc", "axbxc")!);
    expect(scoreWord("ab", "a-b")).toBeGreaterThan(scoreWord("ab", "axb")!);
    expect(scoreWord("ab", "axb")).toBeGreaterThan(scoreWord("ab", "axxxb")!);
    expect(scoreWord("ab", `a${"x".repeat(15)}b`)).toBe(scoreWord("ab", `a${"x".repeat(25)}b`)); // at most 10 off
    expect(scoreWord("bd", "xxxbxd")).toBe(16); // b: 10 - 3; d: 10 - 1 (the first letter is next to nothing)
  });

  it("takes the best of an item's texts, the label counting more than its keywords", () => {
    expect(score("acme", ["acme", "xxacme"])).toBe(scoreWord("acme", "acme"));
    expect(score("acme", ["xxacme", "acme"])).toBe(scoreWord("acme", "acme")! - 50);
  });

  it("keeps the order of equal matches", () => {
    expect(rank(["acme 1", "acme 2", "acme 3"], "acme", (item) => [item])).toEqual(["acme 1", "acme 2", "acme 3"]);
  });

  it("gives at most `limit` matches", () => {
    expect(rank(["acme 1", "acme 2", "acme 3"], "acme", (item) => [item], 2)).toEqual(["acme 1", "acme 2"]);
  });
});
