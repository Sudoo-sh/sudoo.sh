// What the web app marks on the page for PANEL_TEXT_SELECTION (lib/theme.ts). Run with `npm test`.

import { beforeEach, describe, expect, test, vi } from "vitest";
import { applyTextSelection } from "./theme";

const root = vi.hoisted(() => {
  const dataset: Record<string, string | undefined> = {};
  (globalThis as Record<string, unknown>).document = { documentElement: { dataset, style: {} } };
  return { dataset };
});

describe("applyTextSelection", () => {
  beforeEach(() => {
    delete root.dataset.textSelect;
  });

  test("marks the page when the panel does not allow selecting text", () => {
    applyTextSelection(false);
    expect(root.dataset.textSelect).toBe("off");
  });

  test("marks nothing when it allows it, or when nobody is signed in", () => {
    applyTextSelection(false);
    applyTextSelection(true);
    expect(root.dataset.textSelect).toBeUndefined();
    applyTextSelection(false);
    applyTextSelection(undefined);
    expect(root.dataset.textSelect).toBeUndefined();
  });
});
