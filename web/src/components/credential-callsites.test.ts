import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

/** Static call-site checks (the pages are not rendered here): the sensitive forms ask for no password any more. The
 * server asks for "Confirm it's you" (403 confirm_required), the shared dialog opens from api/client.ts and the request
 * is sent again; no page builds its own check. */
describe("call sites of the confirmation", () => {
  const sites: [string, string][] = [
    ["Accounts", "../pages/Accounts.tsx"],
    ["Settings", "../pages/Settings.tsx"],
    ["Account", "../pages/Account.tsx"],
    ["Instance", "../pages/Instance.tsx"],
    // the Instance page's tabs and dialogs (pages/instance/)
    ...readdirSync(new URL("../pages/instance/", import.meta.url))
      .filter((file) => file.endsWith(".tsx"))
      .map((file): [string, string] => [`Instance: ${file}`, `../pages/instance/${file}`]),
    ["Tokens", "../pages/Tokens.tsx"],
    ["RecoveryCodes", "./RecoveryCodes.tsx"],
    ["Passkeys", "./Passkeys.tsx"],
  ];

  for (const [name, path] of sites) {
    it(`${name} sends no password of the person and draws no check of its own`, () => {
      const source = read(path);
      expect(source).not.toMatch(/confirm_password/);
      expect(source).not.toMatch(/password: typed/);
      expect(source).not.toMatch(/useCheck|StepUp/);
      expect(source).not.toMatch(/[?&](password|code)=/);
      expect(source).not.toMatch(/localStorage\.setItem\([^)]*(password|code)/i);
    });
  }

  it("the reveal of an instance password sends no password", () => {
    const source = read("../pages/instance/AccessTab.tsx");
    const read_ = source.slice(source.indexOf("const read = async"), source.indexOf("const hide = useCallback"));
    expect(read_).toContain("/reveal");
    expect(read_).not.toMatch(/password[,}]/);
  });

  it("the dialog is drawn once, next to the router", () => {
    expect(read("../main.tsx")).toContain("<ConfirmHost />");
    expect(read("./Shell.tsx")).not.toContain("ConfirmBadge");
  });
});
