// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { approveHost, HELPER, saveSettings, settingsPage } from "@/demo/backend/ask-ai";
import { numberOf } from "./PluginSettings";

describe("a plugin's settings", () => {
  it("sends numbers as numbers, and what is no number as it was typed", () => {
    expect(numberOf("12")).toBe(12);
    expect(numberOf(" 1.5 ")).toBe(1.5);
    expect(numberOf("")).toBeNull();
    expect(numberOf("many")).toBe("many");
  });
  it("never show a secret, and are not ready without it or without the address", () => {
    expect(settingsPage(HELPER, "").ready).toBe(true);
    saveSettings(HELPER, { api_key: null });
    expect(settingsPage(HELPER, "").missing).toEqual(["api_key"]);
    saveSettings(HELPER, { api_key: "typed-secret" });
    expect(JSON.stringify(settingsPage(HELPER, ""))).not.toContain("typed-secret");
    approveHost(HELPER, "provider", false);
    expect(settingsPage(HELPER, "").ready).toBe(false);
    approveHost(HELPER, "provider", true);
  });
  it("refuse a value outside the limits", () => {
    expect(() => saveSettings(HELPER, { max_output_tokens: 1 })).toThrow();
    expect(() => saveSettings(HELPER, { nothing: 1 })).toThrow();
  });
});
