import { renderToStaticMarkup } from "react-dom/server";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";

const lang = { current: "ar" as "en" | "ar" };
vi.mock("@/i18n", () => {
  const pick = (all: Record<"en" | "ar", unknown>) => all[lang.current];
  return {
    useT: pick,
    words: pick,
    getLocale: () => lang.current,
    useLocale: () => lang.current,
    intlTag: (l: string) => (l === "ar" ? "ar-u-nu-latn" : "en"),
  };
});
const entry = { ts: "2026-12-01T10:00:00Z", user: "sara", ip: null, event: "API token created", ok: true };
vi.mock("@/api/queries", async (original) => ({
  ...(await original<object>()),
  useAudit: () => ({ data: { total: 1, entries: [entry] }, isPending: false, isFetching: false, isError: false }),
  useAuditFacets: () => ({ data: { users: [], projects: [], events: ["API token created"], export_max_rows: 10 } }),
}));
vi.mock("@/components/Shell", () => ({
  Page: ({ children }: { children: ReactNode }) => children,
  PageHead: () => null,
}));
// the list's own options, as the component is given them
vi.mock("@/components/app/select", () => ({
  SelectBox: ({ children, value }: { children: ReactNode; value: string }) => (
    <select defaultValue={value}>{children}</select>
  ),
}));

const page = async () => {
  vi.stubGlobal("document", { documentElement: { lang: lang.current } });
  const { AuditPage } = await import("./Audit");
  return renderToStaticMarkup(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AuditPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
};
afterEach(() => vi.unstubAllGlobals());

it("shows the actions in Arabic and filters by the text the server keeps", async () => {
  lang.current = "ar";
  expect(await page()).toContain('<option value="API token created">أُنشئ رمز API</option>');
  expect(await page()).toContain("<bdi>أُنشئ رمز API</bdi>");
});
it("shows them as they are in the English panel", async () => {
  lang.current = "en";
  expect(await page()).toContain('<option value="API token created">API token created</option>');
  expect(await page()).toContain("<bdi>API token created</bdi>");
});
