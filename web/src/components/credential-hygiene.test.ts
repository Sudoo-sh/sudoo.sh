import { readdirSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const read = (path: string) => readFileSync(new URL(path, import.meta.url), "utf8");

describe("credential screens keep nothing and log nothing", () => {
  const stepUp = read("./ConfirmDialog.tsx");
  // the Instance page: the page itself and its tabs and dialogs (pages/instance/)
  const instance = [
    read("../pages/Instance.tsx"),
    ...readdirSync(new URL("../pages/instance/", import.meta.url))
      .filter((file) => file.endsWith(".tsx"))
      .map((file) => read(`../pages/instance/${file}`)),
  ].join("\n");
  const queries = read("../api/queries.ts");

  it("writes no console output and puts nothing in an address", () => {
    for (const source of [stepUp, instance]) {
      expect(source).not.toMatch(/console\.(log|info|debug|warn|error)/);
      expect(source).not.toMatch(/[?&](password|code|secret)=/);
    }
    expect(stepUp).not.toMatch(/localStorage|sessionStorage/);
    expect(instance).not.toMatch(/localStorage|sessionStorage/);
  });

  it("reads secrets by POST only, hides them by itself, and never caches the legacy answer's passwords", () => {
    expect(instance).toContain("/reveal");
    expect(instance).toContain("HIDE_AFTER_SECONDS");
    expect(instance).toContain("visibilitychange");
    const hook = queries.slice(queries.indexOf("export const useCredentials"));
    expect(hook.slice(0, 700)).toContain("gcTime: 0");
    expect(hook.slice(0, 700)).not.toContain("admin_password,");
    expect(hook.slice(0, 700)).not.toContain("master_password");
  });
});
