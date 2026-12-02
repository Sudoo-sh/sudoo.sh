import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", () => ({
  useT: (d: { en: unknown }) => d.en,
  words: (d: { en: unknown }) => d.en,
  intlTag: () => "en",
  getLocale: () => "en",
}));

import { Progress } from "@/components/app/basics";
import { ended, opensDrawer, QUIET_ACTIONS } from "@/lib/quiet-actions";

const state = (html: string) => /data-state="([^"]+)"/.exec(html)?.[1];

describe("Progress", () => {
  it("stops sweeping once the job has ended", () => {
    const done = renderToStaticMarkup(<Progress value={100} status="success" />);
    expect(state(done)).toBe("complete");
    expect(done).toContain('data-tone="success"');
    // a finished job without a percentage (an older panel) still shows a full, still bar
    expect(state(renderToStaticMarkup(<Progress value={null} status="success" />))).toBe("complete");
    expect(state(renderToStaticMarkup(<Progress value={40} status="failed" />))).toBe("loading");
  });

  it("shows a known share as a still bar, and sweeps only while the share is unknown", () => {
    expect(state(renderToStaticMarkup(<Progress value={40} status="running" />))).toBe("loading");
    expect(state(renderToStaticMarkup(<Progress value={null} status="running" />))).toBe("indeterminate");
  });
});

describe("quiet actions", () => {
  it("open the job drawer only when the job failed", () => {
    expect([...QUIET_ACTIONS]).toEqual(["pause", "switch-off"]);
    expect(opensDrawer("pause")).toBe(false);
    expect(opensDrawer("pause", "success")).toBe(false);
    expect(opensDrawer("pause", "failed")).toBe(true);
    expect(opensDrawer("restart")).toBe(true);
    expect(opensDrawer("update")).toBe(true);
  });

  it("tell a job that has ended", () => {
    expect(ended("success")).toBe(true);
    expect(ended("failed")).toBe(true);
    expect(ended("running")).toBe(false);
    expect(ended("queued")).toBe(false);
    expect(ended(undefined)).toBe(false);
  });
});
