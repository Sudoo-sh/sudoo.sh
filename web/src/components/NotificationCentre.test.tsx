import { renderToStaticMarkup } from "react-dom/server";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError, errorText } from "@/api/client";
import { NotificationCentre } from "./NotificationCentre";
import { PanelProblems } from "./Problems";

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
const item = { seen: false, count: 1, last_at: "2026-12-01T10:00:00Z", severity: "problem", link: null };
const items = [
  {
    ...item,
    id: "a",
    source: "alert",
    kind: "alert",
    type: "instance_down",
    title: "acme-main is down",
    text: "Instance acme-main is stopped, for 5 minutes now. Open it to see its log, or restart it.",
  },
  {
    ...item,
    id: "b",
    source: "activity",
    kind: "deploy_failed",
    branch: "main",
    text: "The scheduled update of acme-main failed (the instance was put back).",
  },
];
vi.mock("@/api/notifications", () => ({
  NOTIFICATIONS_KEY: ["notifications"],
  useNotifications: () => ({ data: { items, total: 2, unseen: 2 }, isPending: false }),
  useCentreActions: () => ({}),
}));
vi.mock("@/api/queries", async (original) => ({
  ...(await original<object>()),
  useProjects: () => ({ data: [] }),
  usePanelHealth: () => ({
    data: {
      status: "degraded",
      plugins: [],
      problems: [
        {
          kind: "plugin",
          key: "s3",
          level: "warning",
          title: "The built-in storage plugin cannot be loaded",
          detail: "",
        },
      ],
    },
  }),
}));
vi.mock("@/lib/preferences", async (original) => ({
  ...(await original<object>()),
  usePreferences: () => ({ data: {} }),
  useSavePreferences: () => () => undefined,
}));
vi.mock("@tanstack/react-query", async (original) => ({
  ...(await original<object>()),
  useQueryClient: () => ({}),
}));
vi.mock("./Session", () => ({ useCan: () => () => true, useMe: () => ({ data: {} }) }));
vi.mock("./app/overlay", () => ({
  Drawer: ({ children }: { children: ReactNode }) => children,
  useToast: () => () => undefined,
}));
vi.mock("./app/select", () => ({ SelectBox: () => null }));
vi.mock("@/components/app/effects", async (original) => ({
  ...(await original<object>()),
  useClearDissolve: () => undefined,
}));

const inLanguage = (language: "en" | "ar") => {
  lang.current = language;
  vi.stubGlobal("document", { documentElement: { lang: language } });
};
beforeEach(() => inLanguage("ar"));
afterEach(() => vi.unstubAllGlobals());

const bell = () =>
  renderToStaticMarkup(
    <MemoryRouter>
      <NotificationCentre onClose={() => undefined} />
    </MemoryRouter>,
  );
const refusal = new ApiError(409, "No deploy window opens within a year.");

it("says alerts and results in Arabic to who uses the panel in Arabic", () => {
  const html = bell();
  expect(html).toContain("توقفت");
  expect(html).toContain("5 دقائق");
  expect(html).toContain("فشل التحديث المجدول");
  expect(html).not.toMatch(/is down|Open it to see|scheduled update/);
});

it("says the panel's own problems and the server's refusals in Arabic", () => {
  expect(renderToStaticMarkup(<PanelProblems />)).toContain("تعذّر تحميل الإضافة المدمجة");
  expect(errorText(refusal)).toBe("لا تُفتح أي نافذة نشر خلال سنة.");
});

it("leaves the English as the server wrote it", () => {
  inLanguage("en");
  expect(bell()).toContain("acme-main is down");
  expect(renderToStaticMarkup(<PanelProblems />)).toContain("The built-in storage plugin cannot be loaded");
  expect(errorText(refusal)).toBe("No deploy window opens within a year.");
});
