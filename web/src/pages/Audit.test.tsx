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
const entry = {
  ts: "2026-12-01T10:00:00Z",
  user: "sara.nassar",
  ip: "203.0.113.9",
  event: "API token created",
  ok: true,
  instance: "acme-main",
  detail: "/api/v1/instances/acme-main",
};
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

it("stays a table for a screen reader when a phone draws it as cards, with every value once", async () => {
  lang.current = "en";
  const html = await page();
  for (const [role, times] of Object.entries({ table: 1, rowgroup: 2, row: 2, columnheader: 5, cell: 5 }))
    expect(html.split(`role="${role}"`).length - 1, role).toBe(times);
  expect(html.split("<bdi>acme-main</bdi>")).toHaveLength(2);
  expect(html).toContain("203.0.113.9");
});
it("lets a long path break after a slash, not inside a name", async () => {
  lang.current = "ar";
  expect(await page()).toContain("/<wbr/>api/<wbr/>v1/<wbr/>instances/<wbr/>acme-main");
  expect(await page()).toContain("<bdi>sara.<wbr/>nassar</bdi>");
});
