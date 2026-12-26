import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", async () => {
  const auth = (await import("@/i18n/auth")).default;
  const clients = (await import("@/i18n/clients")).default;
  const common = (await import("@/i18n/common")).default;
  const pick = (d: unknown) => (d === clients ? clients.en : d === common ? common.en : auth.en);
  return { useT: pick, words: pick, useLocale: () => "en", getLocale: () => "en", setLocale: () => {} };
});
vi.mock("@tanstack/react-query", () => ({
  useQuery: () => ({ data: { github: true, email_code: true } }),
  useQueryClient: () => ({ setQueryData: () => {} }),
}));
vi.mock("@/api/queries", () => ({
  keys: { session: ["session"] },
  useSession: () => ({ data: null }),
  useSetup: () => ({ data: {} }),
}));
const portal = {
  data: {
    portal: false,
    company: { name: "Plum Partners", logo_url: null } as { name: string | null; logo_url: string | null } | null,
  },
};
vi.mock("@/api/clients", () => ({ usePortal: () => portal }));
vi.mock("@/components/LanguageSwitch", () => ({ LanguageSwitch: () => <button>العربية</button> }));
vi.mock("@/components/ThemeButton", () => ({ ThemeButton: () => <button aria-label="Theme">theme</button> }));

import { LoginPage } from "./Login";

const render = (names?: string[]) =>
  renderToStaticMarkup(
    <MemoryRouter
      initialEntries={[
        {
          pathname: "/login",
          state: names && { challenge: { methods: names.map((name) => ({ name, label: name })), expires_in: 300 } },
        },
      ]}
    >
      <LoginPage />
    </MemoryRouter>,
  );

describe("the sign-in page", () => {
  it("shows only the server's offered primary factors, leaving recovery out of the primary choices", () => {
    const html = render(["totp", "email", "recovery"]);
    expect(html).toContain("Choose how to continue");
    expect(html.match(/class="confirm-card"/g)).toHaveLength(2);
    expect(html).toContain("Authenticator app");
    expect(html).toContain("E-mail code");
    expect(html).not.toContain("Passkey");
    expect(html).not.toContain('autoComplete="one-time-code"');
  });

  it('offers the recovery code only behind "Other ways to sign in", not among the main ways', () => {
    const html = render(["totp", "email", "recovery"]);
    expect(html).toContain("Other ways to sign in");
    expect(html).not.toContain("Recovery code");
    expect(render(["totp", "email"])).not.toContain("Other ways to sign in");
  });

  it("keeps the six-digit input and recovery link for a single authenticator option", () => {
    const html = render(["totp", "recovery"]);
    expect(html).not.toContain("Choose how to continue");
    expect(html.match(/data-slot="input-otp-slot"/g)).toHaveLength(6);
    expect(html).toContain("Lost your phone?");
  });

  it("keeps the form as it was: e-mail, password, GitHub, the code by e-mail", () => {
    const html = render();
    expect(html).toContain('id="username"');
    expect(html).toContain('autoComplete="current-password"');
    expect(html).toContain('type="password"');
    expect(html).toContain("Continue with GitHub");
    expect(html).toContain("Send me a code");
  });

  it("can show the password, with a labelled toggle", () => {
    const html = render();
    expect(html).toContain('aria-label="Show the password"');
    expect(html).toContain('aria-pressed="false"');
    expect(html).toContain('aria-controls="password"');
  });

  it("brings the title of every step in word by word, and reads it out whole", () => {
    for (const [methods, title] of [
      [undefined, "Sign in"],
      [["totp", "email"], "Choose how to continue"],
      [["totp"], "Enter your code"],
    ] as [string[] | undefined, string][]) {
      const heading = /<h1>(.*?)<\/h1>/.exec(render(methods))![1]!;
      expect(heading).toContain(`<span class="sr-only">${title}</span>`);
      expect(heading.match(/class="text-reveal-word"/g)).toHaveLength(title.split(" ").length);
    }
  });

  it("shows the company's own brand when the panel has one, else Sudoo.sh, with the language and theme in the corner", () => {
    expect(render()).toContain("Plum Partners");
    portal.data.company = null;
    try {
      expect(render()).toContain("Sudoo");
    } finally {
      portal.data.company = { name: "Plum Partners", logo_url: null };
    }
    expect(render()).toContain('aria-label="Theme"');
  });

  it("draws the background as decoration only, behind a main landmark", () => {
    const html = render();
    expect(html).toMatch(/<div class="auth-mesh" aria-hidden="true">/);
    expect(html).toContain('<main class="auth-panel">');
  });
});
