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

const render = () =>
  renderToStaticMarkup(
    <MemoryRouter initialEntries={["/login"]}>
      <LoginPage />
    </MemoryRouter>,
  );

describe("the sign-in page", () => {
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

  it("draws the moving background as decoration only, behind a main landmark", () => {
    const html = render();
    expect(html).toMatch(/<div class="auth-mesh" aria-hidden="true">/);
    expect(html).toContain('<main class="auth-panel">');
  });
});
