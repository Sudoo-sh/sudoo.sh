// The preview of the demo's E-mail templates page is drawn like the panel's own e-mails.
import { beforeAll, describe, expect, it } from "vitest";
import { all, find, preview, ready } from "./mail";

const PLUM = "#714B67";
const shown = (key: string, accent = PLUM, body?: string) => {
  const message = find(key)!;
  return preview(message, { ...message.default, body: body ?? message.default.body }, accent);
};

describe("the demo's e-mail preview", () => {
  beforeAll(ready);

  it("draws every e-mail without a mark or a placeholder left over", () => {
    for (const { key } of all()) {
      const { html, text, problems } = shown(key);
      expect(problems, key).toEqual([]);
      expect(html, key).not.toMatch(/@@|\{\{/);
      expect(text, key).not.toMatch(/@@|\{\{/);
    }
  });

  it("shows the pictures of the mood, mirrored in Arabic", () => {
    expect(shown("alert").html).toContain("/mail/top-trouble.png");
    expect(shown("sign_in_code_ar").html).toContain("/mail/land-calm-rtl.png");
    expect(shown("sign_in_code_ar").html).toContain('<html lang="ar" dir="rtl">');
  });

  it("puts the facts above the button", () => {
    const { text } = shown("invitation");
    expect(text!.indexOf("Link works until")).toBeLessThan(text!.indexOf("Accept the invitation"));
  });

  it("uses the accent colour, and escapes what is typed", () => {
    const { html } = shown("test", "#2563EB", "<script>x</script> $& \n\n[Open]({{ panel_link }})");
    expect(html).toContain('bgcolor="#2563EB"');
    expect(html).not.toContain(".mail-button a");
    expect(html).toContain("&lt;script&gt;x&lt;/script&gt; $&amp;");
  });
});
