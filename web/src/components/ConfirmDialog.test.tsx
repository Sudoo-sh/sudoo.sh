import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", () => ({
  useT: (d: { en: unknown }) => d.en,
  words: (d: { en: unknown }) => d.en,
}));
vi.mock("@/lib/webauthn", () => ({
  passkeysSupported: () => true,
  getPasskey: vi.fn(),
  PasskeyPromptError: class extends Error {},
}));
vi.mock("./app/overlay", () => ({
  Modal: ({ title, description, children }: { title: ReactNode; description: ReactNode; children: ReactNode }) => (
    <div role="dialog">
      <h2>{title}</h2>
      <p>{description}</p>
      {children}
    </div>
  ),
  useToast: () => () => {},
}));

import { ConfirmDialog, offered } from "./ConfirmDialog";
import { OtpInput, pasteDigits } from "./app/OtpInput";

const draw = (node: ReactNode, dir: "ltr" | "rtl" = "ltr") =>
  renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <div dir={dir}>{node}</div>
    </QueryClientProvider>,
  );
const dialog = (methods: string[], dir: "ltr" | "rtl" = "ltr") =>
  draw(<ConfirmDialog methods={methods} onClose={() => {}} onDone={() => {}} />, dir);

describe("the methods offered", () => {
  it("are only the account's own, passkey first, recovery codes under Other ways", () => {
    expect(offered(["recovery", "email", "totp", "passkey"], true)).toEqual({
      first: ["passkey", "totp", "email"],
      other: ["recovery"],
    });
  });
  it("leave the passkey out where this browser cannot use one, and drop names they do not know", () => {
    expect(offered(["passkey", "totp", "sms"], false)).toEqual({ first: ["totp"], other: [] });
  });
});

describe("ConfirmDialog", () => {
  it("shows one card per method of the account, and no password field when the account has a second factor", () => {
    const html = dialog(["passkey", "totp", "email", "recovery"]);
    expect(html.match(/class="confirm-card"/g)).toHaveLength(4);
    expect(html).toContain("Passkey");
    expect(html).toContain("Authenticator app");
    expect(html).toContain("Code by e-mail");
    expect(html).toContain("Other ways");
    expect(html).toContain("This change is sensitive.");
    expect(html).not.toMatch(/minute|\d+ ?min/i);
    expect(html).not.toContain('type="password"');
  });

  it("opens straight on the only method: six boxes for the app, no cards", () => {
    const html = dialog(["totp"]);
    expect(html).not.toContain("confirm-card");
    expect(html).toContain('autoComplete="one-time-code"');
    expect(html).toContain('inputMode="numeric"');
    expect(html).toContain('maxLength="6"');
  });

  it("asks for the password only for an account that has nothing else", () => {
    const html = dialog(["password"]);
    expect(html).toContain('type="password"');
    expect(html).toContain('autoComplete="current-password"');
  });

  it("says so when the account has no way to confirm", () => {
    expect(dialog([])).toContain("no way to confirm");
  });
});

describe("the 6-box code input", () => {
  it("draws six boxes in one field a code suggestion or a paste can fill", () => {
    const html = draw(<OtpInput value="" onChange={() => {}} label="Code" />);
    expect(html.match(/data-slot="input-otp-slot"/g)).toHaveLength(6);
    expect(html).toContain('autoComplete="one-time-code"');
    expect(html).toContain('inputMode="numeric"');
    expect(html).toContain('aria-label="Code"');
  });

  it("keeps the digits left to right on an Arabic page", () => {
    const html = draw(<OtpInput value="12" onChange={() => {}} />, "rtl");
    expect(html).toMatch(/<div dir="rtl"><div class="otp" dir="ltr"/);
    const first = html.indexOf(">1<");
    expect(first).toBeGreaterThan(0);
    expect(html.indexOf(">2<")).toBeGreaterThan(first);
  });

  it("marks the code that was just checked, without changing the field", () => {
    const success = draw(<OtpInput value="123456" onChange={() => {}} state="success" />);
    const failure = draw(<OtpInput value="" onChange={() => {}} state="error" shake />);
    expect(success).toContain('data-state="success"');
    expect(failure).toContain('data-state="error"');
    expect(failure).toContain('data-shake="true"');
    expect(success.match(/data-slot="input-otp-slot"/g)).toHaveLength(6);
  });

  it("takes a pasted code whole: digits only, at most six, Arabic-Indic digits as the same digits", () => {
    expect(pasteDigits("123 456")).toBe("123456");
    expect(pasteDigits("Your code is 123-456.")).toBe("123456");
    expect(pasteDigits("١٢٣٤٥٦")).toBe("123456");
    expect(pasteDigits("۱۲۳۴۵۶7")).toBe("123456");
    expect(pasteDigits("12345678")).toBe("123456");
  });
});
