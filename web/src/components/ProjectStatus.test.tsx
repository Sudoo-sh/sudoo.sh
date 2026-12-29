import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import type { ProjectDetail } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", () => {
  const pick = (all: Record<"en" | "ar", unknown>) => all[lang.current];
  return {
    useT: pick,
    words: pick,
    getLocale: () => lang.current,
    intlTag: (l: string) => (l === "ar" ? "ar-u-nu-latn" : "en"),
  };
});
vi.mock("@tanstack/react-query", () => ({ useQueryClient: () => ({}) }));
vi.mock("@/api/queries", () => ({ useCall: () => ({ mutate: () => {}, isPending: false }) }));
vi.mock("@/api/client", () => ({ api: {}, errorText: String }));
vi.mock("./ProjectHealth", () => ({ ProjectHealth: () => null }));
vi.mock("./app/overlay", () => ({ useToast: () => () => {} }));
vi.mock("@/api/status", () => ({
  statusKeys: { status: (id: string) => ["status", id] },
  useProjectStatus: () => ({
    isPending: false,
    data: {
      state: "degraded",
      interval_seconds: 60,
      checks: true,
      production: true,
      public: null,
      targets: [
        {
          id: "instance:shop",
          kind: "instance",
          name: "shop",
          state: "degraded",
          detail: "HTTP 503 while modules are installed (3 of 12)",
          since: null,
          uptime: {},
          days: [],
        },
      ],
      incidents: [
        {
          id: "1",
          kind: "instance",
          name: "shop",
          start: 1,
          end: 2,
          duration: 1,
          severity: "down",
          what: "No answer within 10 seconds",
        },
      ],
    },
  }),
}));

import { ProjectStatus } from "./ProjectStatus";

const page = (shown: "en" | "ar") => {
  lang.current = shown;
  vi.stubGlobal("document", { documentElement: { lang: shown } });
  return renderToStaticMarkup(<ProjectStatus project={{ id: "shop", repository: null } as unknown as ProjectDetail} />);
};
afterEach(() => vi.unstubAllGlobals());

it("says what the checks found in the reader's language, now and in the incidents", () => {
  const arabic = page("ar");
  expect(arabic).toContain("رمز الإجابة 503 أثناء تثبيت الوحدات (3 من 12)");
  expect(arabic).toContain("لا إجابة خلال 10 ثوانٍ");
  expect(arabic).not.toContain("HTTP 503");
  const english = page("en");
  expect(english).toContain("HTTP 503 while modules are installed (3 of 12)");
  expect(english).toContain("No answer within 10 seconds");
});
