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
  it("stay as they are in English, and when the panel does not know them", () => {
    expect(serverText("The panel restarted.")).toBe("The panel restarted.");
    page("ar");
    expect(serverText("acme-main")).toBe("acme-main");
  });
});
