// @vitest-environment jsdom
// A run that covers several pushes in a branch's history (BuildHistory.tsx): "3 pushes in one run", its commits to
// unfold, and no second card for a commit the run already lists.

import { fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { Build, CommitEntry, HistoryEntry } from "@/api/types";
import words from "@/i18n/builds";
import checks from "@/i18n/checks";

vi.mock("@/i18n", async (original) => ({
  ...(await original<object>()),
  useT: (found: { en: unknown }) => found.en,
  useLocale: () => "en",
}));
vi.mock("./CommitHash", () => ({ CommitHash: ({ sha }: { sha: string }) => <code>{sha.slice(0, 7)}</code> }));

import { CodeChecksBadge } from "./CodeChecks";
import { MergedPushes, withoutMerged } from "./BuildHistory";

const commit = (n: number) => ({
  sha: `abc000${n}`,
  full_sha: `abc000${n}`.padEnd(40, "0"),
  subject: `Change ${n}`,
  author: "Ines",
  when: "2026-12-22T10:00:00Z",
});
const merged = { pushes: 3, commits: [commit(1), commit(2), commit(3)], total: 3 };
const draw = (value: Build["merged"]) =>
  renderToStaticMarkup(<MergedPushes merged={value} repository="https://github.com/acme/shop" />);

describe("a run of several pushes", () => {
  it("says how many pushes it covers and offers their commits", () => {
    expect(draw(merged)).toContain("3 pushes in one run");
    expect(draw(merged)).toContain("Show the 3 commits");
  });

  it("unfolds the commits, newest first, and says how many more there are", () => {
    render(<MergedPushes merged={{ ...merged, total: 5 }} repository="https://github.com/acme/shop" />);
    const button = screen.getByRole("button", { name: "Show the 5 commits" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(button);
    const lines = screen.getAllByRole("listitem").map((li) => li.textContent);
    expect(lines).toEqual(["Change 3abc0003", "Change 2abc0002", "Change 1abc0001", "and 2 earlier commits"]);
    fireEvent.click(screen.getByRole("button", { name: "Hide the commits" }));
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  });

  it("offers no commits while the run has not ended", () => {
    const out = draw({ pushes: 3, commits: [], total: 0 });
    expect(out).toContain("3 pushes in one run");
    expect(out).not.toContain("<button");
  });

  it("is silent for a build of one push", () => {
    expect(draw(null)).toBe("");
    expect(draw({ pushes: 1, commits: [commit(1)], total: 1 })).toBe("");
  });

  it("keeps a card only for the included commits no shown run lists", () => {
    const included = (n: number, status: CommitEntry["status"] = "included") =>
      ({ id: `c${n}`, type: "commit", status, commit: commit(n) }) as CommitEntry;
    const build = { id: "b1", type: "build", merged } as Build;
    const entries: HistoryEntry[] = [build, included(1), included(9), included(2, "skipped")];
    expect(withoutMerged(entries).map((e) => e.id)).toEqual(["b1", "c9", "c2"]);
  });

  it("has Arabic plurals", () => {
    expect(words.ar.history.merged(2)).toBe("دفعتان في تشغيل واحد");
    expect(words.ar.history.merged(3)).toContain("دفعات");
    expect(words.ar.history.merged(12)).toContain("دفعة");
  });
});

describe("checks a newer push replaced", () => {
  it("say so, without the colour of a warning or a failure", () => {
    const summary = { status: "replaced", total: 0, passed: 0, warnings: 0, not_run: 0, unavailable: 0 } as const;
    const out = renderToStaticMarkup(<CodeChecksBadge summary={summary} />);
    expect(out).toContain("Checks replaced by a newer push");
    expect(out).not.toMatch(/caution|negative/);
    expect(checks.en.status.replaced).toBe("Replaced by a newer push");
    expect(checks.ar.status.replaced).toBeTruthy();
  });
});
