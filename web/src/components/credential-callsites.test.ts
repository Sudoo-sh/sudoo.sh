import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

/** Static call-site checks (the pages are not rendered here): every request that carries `confirm_password` is built
 * after the identity dialog answered, and the dialog is the only place a password is asked for. */
describe("call sites of the identity check", () => {
  const sites: [string, string, number][] = [
    ["Accounts", "../pages/Accounts.tsx", 5],
    ["Settings", "../pages/Settings.tsx", 2],
    ["Account", "../pages/Account.tsx", 3],
    ["RecoveryCodes", "./RecoveryCodes.tsx", 1],
  ];

  for (const [name, path, calls] of sites) {
    it(`${name} asks the dialog ${calls} time(s) and uses its answer only after it`, () => {
      const source = read(path);
      expect(source.split("await check()").length - 1).toBe(calls);
      expect(source).toContain("useCheck");
      expect(source).toMatch(/checkDialog/);
      const sent = /confirm_password: /g;
      let found: RegExpExecArray | null;
      let used = 0;
      while ((found = sent.exec(source))) {
        used += 1;
        const before = source.slice(Math.max(0, found.index - 900), found.index);
        expect(before, `${name}: a request at ${found.index} follows no check()`).toMatch(/await check\(\)/);
      }
      if (name !== "RecoveryCodes" && name !== "Account") expect(used).toBeGreaterThan(0);
    });
  }

  it("no page sends a password in an address or keeps the answer", () => {
    for (const [, path] of sites) {
      const source = read(path);
      expect(source).not.toMatch(/[?&]confirm_password=/);
      expect(source).not.toMatch(/localStorage\.setItem\([^)]*(password|code)/i);
    }
  });
});
