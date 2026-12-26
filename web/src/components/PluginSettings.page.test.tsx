// A plugin's settings page as an administrator reads it before approving an address, and the choice of the MCP plugin on
// the Settings page.

// @vitest-environment jsdom
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import type { InstalledPlugin, PluginSettingsPage } from "@/api/types";
import { HELPER, settingsPage } from "@/demo/backend/ask-ai";
import { acceptLicence, LICENCE } from "@/demo/backend/licence";
import { session } from "@/demo/backend/state";
import { setLocale } from "@/i18n";
import { SettingsPage } from "@/pages/Settings";
import { renderPage, startDemo } from "@/test/demo-page";
import { PluginSettings } from "./PluginSettings";

beforeAll(() => {
  startDemo();
  session.role = "super_admin";
  acceptLicence(
    { accepted: true, version: LICENCE.version, sha256: LICENCE.sha256, use: "personal" },
    { user: "sara", display_name: "Sara Nassar", email: "sara@example.com" },
    "panel",
  );
});

afterEach(() => {
  setLocale("en", false);
  vi.restoreAllMocks();
});

type Host = PluginSettingsPage["hosts"][number];

/** The page's text while the panel answers `path` with `answer`. */
async function shown(path: string, answer: unknown, address: string, page: React.ReactNode) {
  vi.restoreAllMocks(); // an earlier answer of the same test
  const get = api.get.bind(api);
  vi.spyOn(api, "get").mockImplementation(((asked: string, ...rest: []) =>
    asked === path ? Promise.resolve(answer) : get(asked, ...rest)) as typeof api.get);
  const host = document.createElement("div");
  host.innerHTML = await renderPage(address, page);
  return host;
}

const plugin = (change: Partial<Host>, more: Partial<PluginSettingsPage> = {}) => {
  const page = settingsPage(HELPER, "");
  const answer = { ...page, hosts: [{ ...page.hosts[0]!, ...change }], ...more };
  return shown(`/plugins/${HELPER}/settings`, answer, "/", <PluginSettings id={HELPER} />);
};

const was = {
  host: "api.ai-provider.example",
  port: 443,
  paths: ["/v1/messages"],
  secret: "api_key",
  header: "authorization",
  prefix: "Bearer ",
};

describe("an address that waits for approval", () => {
  it("shows its paths, and which value it sends in which header", async () => {
    const page = await plugin({
      approved: false,
      paths: ["/v1/messages", "/v1/files"],
      header: "x-api-key",
      prefix: "",
    });
    const text = page.querySelector("[data-testid=plugin-host]")!.textContent;
    for (const part of ["/v1/messages", "/v1/files", "Provider key", "x-api-key"]) expect(text).toContain(part);
    expect(page.querySelector("[data-testid=plugin-host-changes]")).toBeNull();
  });

  it("shows what changed since it was approved, and only that", async () => {
    const changed = {
      approved: false,
      changed: true,
      paths: ["/v1/messages", "/v1/files"],
      header: "x-api-key",
      prefix: "",
      was,
    };
    const page = await plugin(changed);
    const text = page.querySelector("[data-testid=plugin-host-changes]")!.textContent;
    for (const part of ["Paths", "/v1/files", "Header", "authorization: Bearer", "x-api-key"])
      expect(text).toContain(part);
    expect(text).not.toContain("api.ai-provider.example");
    setLocale("ar", false);
    const arabic = await plugin(changed);
    expect(arabic.querySelector("[data-testid=plugin-host-changes]")!.textContent).toContain("المسارات");
  });

  it("says that it changed when what was approved is not known", async () => {
    const page = await plugin({ approved: false, changed: true, was: null });
    expect(page.querySelector("[data-testid=plugin-host-changes]")!.textContent).toContain("changed");
  });
});

it("asks again for a secret the plugin now wants itself", async () => {
  const settings = settingsPage(HELPER, "").settings.map((s) => (s.key === "api_key" ? { ...s, ask_again: true } : s));
  const page = await plugin({}, { settings, missing: ["api_key"], ready: false });
  expect(page.textContent).toContain("Enter it again");
});

describe("the plugin that answers MCP", () => {
  const mcp = (id: string, name: string) => ({ id, name, type: "mcp" }) as InstalledPlugin;

  it("is chosen from the installed ones, the first by name unless one is chosen", async () => {
    const page = await shown(
      "/plugins",
      [
        mcp("com.example.two", "Two"),
        mcp("com.example.one", "One"),
        { ...mcp("com.example.mail", "Mail"), type: "mailer" },
      ],
      "/settings?tab=marketplace",
      <SettingsPage />,
    );
    const field = page.querySelector("#setting-mcp_plugin")!;
    expect(field.querySelector("[role=combobox]")).not.toBeNull();
    expect(field.textContent).toContain("First by name");
    expect(field.textContent).toContain("One");
    expect(field.textContent).toContain("Two");
    expect(field.textContent).not.toContain("Mail");
  });
});
