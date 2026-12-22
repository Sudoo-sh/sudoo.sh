import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import words from "@/i18n/projects";

vi.mock("@/i18n", () => ({ useT: (w: { en: unknown }) => w.en }));

import { DeletedMark, deletedLast } from "./DeletedBranch";

describe("a branch deleted from the repository in the branch list", () => {
  it("says Deleted with an icon, and Deleted from the repository to screen readers and on hover", () => {
    const html = renderToStaticMarkup(<DeletedMark />);
    expect(html).toContain(">Deleted<");
    expect(html).toContain('aria-label="Deleted from the repository"');
    expect(html).toContain('title="Deleted from the repository"');
    expect(html).toContain('role="note"');
    expect(html).toContain("<svg");
    expect(html).not.toContain("GitHub");
  });

  it("comes last in its stage, the others keeping their order", () => {
    const list = [
      { name: "a", on_github: true },
      { name: "gone", on_github: false },
      { name: "b", on_github: null },
      { name: "c", on_github: true },
    ];
    expect(deletedLast(list).map((b) => b.name)).toEqual(["a", "b", "c", "gone"]);
  });

  it("has its words in Arabic", () => {
    expect(words.ar.workspace.deleted).toBe("محذوف");
    expect(words.ar.workspace.deletedHint).toBe("حُذف من المستودع");
  });
});
