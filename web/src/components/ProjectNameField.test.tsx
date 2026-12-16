import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

// the words read the chosen language from the page when they load: no page here
vi.mock("@/i18n", async () => {
  const projects = (await import("@/i18n/projects")).default;
  const lang = { now: "en" as "en" | "ar" };
  return { useT: () => projects[lang.now], words: () => projects[lang.now], lang };
});
const listed = [
  { id: "daet-kall", name: "Daet Kall" },
  { id: "acme", name: "Acme ERP" },
];
vi.mock("@/api/queries", () => ({ useProjects: () => ({ data: { projects: listed, standalone: [] } }) }));
const asked: string[] = [];
vi.mock("@/api/client", () => ({ api: { get: (path: string) => (asked.push(path), new Promise(() => {})) } }));

import * as i18n from "@/i18n";
import { ProjectNameField, useProjectNameCheck, type NameState } from "./ProjectNameField";

const stateOf = (name: string, projectId?: string, current?: string) => {
  let found: NameState | null = null;
  function Probe() {
    found = useProjectNameCheck(name, projectId, current);
    return null;
  }
  renderToStaticMarkup(<Probe />);
  return found;
};

const field = (state: NameState, value = "Daet Kall") =>
  renderToStaticMarkup(<ProjectNameField label="Name" value={value} state={state} onChange={() => {}} />);

describe("useProjectNameCheck", () => {
  beforeEach(() => {
    asked.length = 0;
  });

  it("knows at once a name a listed project has, in any case, spacing or width", () => {
    for (const name of ["Daet Kall", "  daet   KALL ", "Ｄａｅｔ Ｋａｌｌ"]) expect(stateOf(name)).toBe("taken");
  });

  it("keeps a project's own name free for it, and an empty name is empty", () => {
    expect(stateOf("DAET kall", "daet-kall", "Daet Kall")).toBe("unchanged");
    expect(stateOf("Acme ERP", "daet-kall", "Daet Kall")).toBe("taken");
    expect(stateOf("   ")).toBe("empty");
  });

  it("refuses invisible and right-to-left control characters at once, never asking the server", () => {
    for (const name of ["Inv\u202eoice", "Daet\u200bKall", "Acme\u200f ERP", "\u2066Shop", "Bell\u0007"])
      expect(stateOf(name)).toBe("hidden");
    expect(stateOf("مشروع المبيعات")).toBe("checking"); // Arabic letters are fine
    expect(asked).toEqual([]);
  });

  it("asks the server about any other name (projects the person cannot see count too)", () => {
    expect(stateOf("Brand New")).toBe("checking");
  });
});

describe("ProjectNameField", () => {
  it("says a taken name is taken, in the person's language", () => {
    expect(field("taken")).toContain("Another project is already called “Daet Kall”. Choose another name.");
    expect(field("taken")).toContain('aria-invalid="true"');
    (i18n as unknown as { lang: { now: string } }).lang.now = "ar";
    try {
      expect(field("taken")).toContain("يوجد مشروع آخر باسم «Daet Kall». اختر اسمًا آخر.");
    } finally {
      (i18n as unknown as { lang: { now: string } }).lang.now = "en";
    }
  });

  it("says why a name with hidden characters is refused, in the person's language", () => {
    expect(field("hidden", "Inv\u202eoice")).toContain("invisible or right-to-left control characters");
    expect(field("hidden", "Inv\u202eoice")).toContain('aria-invalid="true"');
    (i18n as unknown as { lang: { now: string } }).lang.now = "ar";
    try {
      expect(field("hidden", "Inv\u202eoice")).toContain("محارف غير مرئية");
    } finally {
      (i18n as unknown as { lang: { now: string } }).lang.now = "en";
    }
  });

  it("says while it checks, when the name is free, and asks for a name when it is empty", () => {
    expect(field("checking")).toContain("Checking the name");
    expect(field("free")).toContain("This name is free.");
    expect(field("empty", "")).toContain("Give the project a name.");
    expect(field("unchanged")).toContain("The name people read everywhere");
  });
});
