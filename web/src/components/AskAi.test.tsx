import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AskAiQuestion, AskAiState } from "@/api/types";

const state = { data: undefined as AskAiState | undefined, error: null as unknown };
vi.mock("@tanstack/react-query", () => ({ useQuery: () => ({ data: state.data, error: state.error }) }));
vi.mock("@/i18n", () => ({ useT: (dict: { en: unknown }) => dict.en, getLocale: () => "en" }));
vi.mock("@/lib/format", () => ({ ago: () => "a minute ago" }));
vi.mock("@/api/queries", () => ({ useCall: () => ({ mutate: () => {}, isPending: false, error: null }) }));

import words from "@/i18n/ask-ai";
import { AskAi } from "./AskAi";

const draw = () => renderToStaticMarkup(<AskAi project="p" kind="build" target="b1" />).replaceAll("&#x27;", "'");
const question = (more: Partial<AskAiQuestion>): AskAiQuestion => ({
  id: "q",
  project: "p",
  branch: "dev",
  kind: "build",
  target: "b1",
  user: "mona",
  question: "",
  language: "en",
  status: "done",
  reason: null,
  step: "reading",
  started_at: "2026-12-22T10:00:00Z",
  finished_at: null,
  ...more,
});
const here = (more: Partial<AskAiState>): AskAiState => ({
  available: true,
  reason: null,
  helper: "Helper",
  sent_to: ["api.example.com"],
  latest: null,
  ...more,
});

beforeEach(() => {
  state.data = undefined;
  state.error = null;
});

describe("Ask AI", () => {
  it("shows nothing to people who cannot ask, and where nothing answers", () => {
    expect(draw()).toBe("");
    for (const reason of ["role", "off", "no_plugin", "project_off", "not_ready", "not_failed"]) {
      state.data = here({ available: false, reason });
      expect(draw()).toBe("");
    }
    state.data = here({});
    state.error = new Error("404");
    expect(draw()).toBe("");
  });
  it("offers the button when it is available", () => {
    state.data = here({});
    expect(draw()).toContain(words.en.button);
  });
  it("says that the month's budget is used up, without a button to ask", () => {
    state.data = here({ available: false, reason: "budget" });
    expect(draw()).toContain(words.en.refused.budget);
    expect(draw()).not.toContain("<button");
  });
  it("shows progress and a way to stop while it runs", () => {
    state.data = here({ latest: question({ status: "running", step: "thinking" }) });
    expect(draw()).toContain(words.en.steps.thinking);
    expect(draw()).toContain(words.en.stop);
  });
  it("shows the answer as plain text", () => {
    const answer = {
      outcome: "found" as const,
      summary: "<img src=x onerror=alert(1)>",
      cause: "[a link](https://evil.example)",
      fix: "",
      patch: "",
      confidence: "high" as const,
      files: [{ path: "a/b.py", line: 3, note: "" }],
      lines: [],
    };
    state.data = here({ latest: question({ answer }) });
    const html = draw();
    expect(html).toContain("&lt;img");
    expect(html).not.toContain("<a ");
    expect(html).toContain("a/b.py:3");
    expect(html).toContain(words.en.generated);
  });
  it("has a sentence in both languages for every way it ends", () => {
    for (const reason of ["time", "tokens", "requests", "files", "budget", "off", "cancelled"]) {
      state.data = here({ latest: question({ status: "stopped", reason }) });
      expect(draw()).toContain(words.en.stopped[reason]);
      expect(words.ar.stopped[reason]).toBeTruthy();
    }
    for (const reason of Object.keys(words.en.failed)) expect(words.ar.failed[reason]).toBeTruthy();
    for (const reason of Object.keys(words.en.refused)) expect(words.ar.refused[reason]).toBeTruthy();
  });
});
