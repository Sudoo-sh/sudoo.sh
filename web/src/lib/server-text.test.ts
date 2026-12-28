// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { serverText } from "@/i18n/server-text";

const page = (lang: string) => (document.documentElement.lang = lang);
afterEach(() => page("en"));

describe("sentences the server writes", () => {
  it("are shown in Arabic on an Arabic page", () => {
    page("ar");
    expect(serverText("Only super admins open shells in production instances.")).toContain("المسؤولون الأعلون");
    expect(serverText("2 done, 1 skipped.")).toBe("اكتمل: 2، تُخطّي: 1.");
    expect(serverText("The panel runs version 3.21.0.")).toMatch(/3\.21\.0/);
    expect(serverText("The panel runs version 3.21.0 already.")).toContain("من قبل");
    const late =
      "The panel was not updated to 3.21.0 in time. Run sudoo-install update --version 3.21.0 on the server.";
    expect(serverText(late)).toContain("sudoo-install update --version 3.21.0");
    expect(serverText(late)).toMatch(/^لم تُحدَّث/);
  });
  it("name the person and the place in a refusal", () => {
    page("ar");
    const contact = "Please contact the administrator, Dana (+970 59, dana@example.com).";
    const refused = [
      `Your role does not open psql in production instances. ${contact}`,
      "Your role does not open the database in production instances. Please contact the administrator.",
      "Your access to Acme does not include this (view).",
      "The branch main is locked: support access does not open locked branches.",
      "The project Acme is locked by its client: only the client may do this, or unlock it.",
      "The branch main is closed by its client: only the client and the people it lets in may do this. Ask the client for access (Request access).",
      "The branch main is locked by dana: only the people and teams the lock allows may do this.",
    ].map(serverText);
    for (const text of refused) expect(text).not.toMatch(/only|role|contact|client/);
    expect(refused[0]).toContain("dana@example.com");
    expect(refused[6]).toMatch(/main.*dana/);
  });
  it("stay as they are in English, and when the panel does not know them", () => {
    expect(serverText("The panel restarted.")).toBe("The panel restarted.");
    page("ar");
    expect(serverText("acme-main")).toBe("acme-main");
  });
});
