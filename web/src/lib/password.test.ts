import { describe, expect, it, vi } from "vitest";
import examples from "./password-rules.examples.json";
import { generatePassword, passwordAccepted, passwordProblems, strength, unmetLines, usernameFor } from "./password";

// The examples and the user names are checked against the server's code in tests/test_password_rules.py.
describe("the server's password rules", () => {
  it.each(examples.map((e) => [e.problem ?? "accepted", e.password, e] as const))("%s: %j", (_, password, example) => {
    expect(passwordProblems(password, example)[0] ?? null).toBe(example.problem);
    expect(unmetLines(password, example).length === 0).toBe(example.problem === null);
  });

  it.each([
    ["jane.doe@example.com", "jane.doe"],
    ["Jane+Shop@example.com", "janeshop"],
    ["9lives@example.com", "user-9lives"],
    ["_jo@example.com", "jox"],
    ["+@example.com", "user"],
    [`${"a".repeat(40)}@example.com`, "a".repeat(28)],
  ])("knows the user name %s will get", (email, username) => {
    expect(usernameFor(email)).toBe(username);
  });

  it("checks the user name of an account that does not exist yet", () => {
    expect(passwordProblems("green janeshop river", { email: "jane+shop@example.com" })).toEqual(["personal"]);
  });

  it("ignores spaces around a name, as the server does", () => {
    expect(passwordProblems("green noor river 7", { names: [" Noor "] })).toEqual(["personal"]);
  });

  it("does not suggest a password of letters only", () => {
    const draws = [
      Array.from({ length: 20 }, (_, i) => (i * 5) % 49),
      Array.from({ length: 20 }, (_, i) => (i * 7) % 61),
    ];
    const random = vi.spyOn(crypto, "getRandomValues").mockImplementation((array) => {
      (array as Uint8Array).set(draws.shift()!);
      return array;
    });
    const made = generatePassword();
    random.mockRestore();
    expect(draws).toEqual([]); // the first one was refused
    expect(strength(made)).toBe(4);
  });

  it("makes and grades passwords it accepts", () => {
    const made = generatePassword();
    expect(passwordAccepted(made)).toBe(true);
    expect(strength(made)).toBe(4);
    expect(strength("short")).toBe(0);
  });
});
