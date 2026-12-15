import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/masking")).default;
  return {
    useT: () => words[lang.current],
    words: () => words[lang.current],
    getLocale: () => lang.current,
    intlTag: () => "en",
  };
});
vi.mock("@/api/client", () => ({ api: {}, errorText: (e: unknown) => String(e) }));
vi.mock("@/components/app/overlay", () => ({ useToast: () => () => {} }));

import {
  cleanRules,
  MaskingReportView,
  maskOf,
  modeOf,
  ProjectMaskingView,
  type ProjectMaskingState,
} from "./ProjectMasking";

const state: ProjectMaskingState = {
  enabled: false,
  own: null,
  server: false,
  rules: [{ model: "x_club.member", field: "x_phone", kind: "phone" }],
  defaults: [{ model: "res.partner", field: "email", kind: "email" }],
  kinds: ["name", "email", "phone", "keep"],
  rules_max: 5,
};

const render = (found: ProjectMaskingState, editable = true) =>
  renderToStaticMarkup(<ProjectMaskingView state={found} editable={editable} onSave={() => {}} saving={false} />);

beforeEach(() => {
  lang.current = "en";
});

describe("ProjectMasking", () => {
  it("shows the choice, the standard rules and the project's own, editable for those who manage it", () => {
    const html = render(state);
    expect(html).toContain("Personal data in copies");
    expect(html).toContain("The server does not mask copies by default.");
    expect(html).toContain("1 standard rules");
    expect(html).toContain('value="x_club.member"');
    expect(html).toContain("Add a rule");
    expect(html).toContain("Save");
    const readOnly = render(state, false);
    expect(readOnly).not.toContain("Add a rule");
    expect(readOnly).not.toContain(">Save<");
    lang.current = "ar";
    expect(render(state)).toContain("البيانات الشخصية في النسخ");
  });

  it("turns the choice into what is sent, and drops unfinished rows", () => {
    expect(modeOf(null)).toBe("server");
    expect(modeOf(true)).toBe("on");
    expect(modeOf(false)).toBe("off");
    expect(maskOf("server")).toBeNull();
    expect(maskOf("on")).toBe(true);
    expect(maskOf("off")).toBe(false);
    expect(
      cleanRules([
        { model: " res.partner ", field: " ref ", kind: "name" },
        { model: "", field: "x", kind: "name" },
        { model: "a.b", field: "  ", kind: "name" },
      ]),
    ).toEqual([{ model: "res.partner", field: "ref", kind: "name" }]);
  });

  it("an instance's report says what was masked and that it is not anonymisation", () => {
    const html = renderToStaticMarkup(
      <MaskingReportView
        report={{
          at: "2026-12-01T10:00:00Z",
          rules: [{ model: "res.partner", field: "email", kind: "email", rows: 120 }],
          skipped: [{ model: "hr.employee", field: "ssnid", kind: "identifier", reason: "missing" }],
          masked_rows: 120,
          masked_columns: 1,
        }}
      />,
    );
    expect(html).toContain("120 values masked in 1 fields");
    expect(html).toContain("res.partner.email");
    expect(html).toContain("1 rules did not apply");
    expect(html).toContain("not anonymisation");
  });
});
