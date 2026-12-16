// @vitest-environment jsdom
// The Logs tab while Odoo is not running: no Live chip and no live controls, the notice stays put while the panel
// checks again, and the log follows again when the instance starts.
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const lang = { current: "en" as "en" | "ar" };

vi.mock("@/i18n", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/i18n")>();
  const pick = <T,>(d: { en: T; ar: T }) => d[lang.current];
  return { ...actual, useT: pick, words: pick };
});
vi.mock("@/api/client", () => ({
  api: {
    page: (path: string) =>
      Promise.resolve(
        path.includes("/logs/files")
          ? { data: [{ name: "odoo.log", started_at: null }], meta: { view_lines: 500, refresh_seconds: [5, 30, 60] } }
          : { data: [], meta: {} },
      ),
  },
  errorText: () => "error",
}));

import { LogsPanel } from "./LogsPanel";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

const LINE = "2026-12-05 10:16:48,588 7 INFO shop werkzeug: GET /web/health 200";

/** A stand-in for the browser's EventSource: the test plays the server. */
class FakeSource extends EventTarget {
  static opened: FakeSource[] = [];
  readyState = 0;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(readonly url: string) {
    super();
    FakeSource.opened.push(this);
  }
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  lines(lines: string[], id = "") {
    const ids = lines.map((_, i) => `2026-12-05T10:16:4${i}.000000000Z`);
    this.dispatchEvent(new MessageEvent("lines", { data: JSON.stringify({ lines, ids }), lastEventId: id }));
  }
  end(reason: string) {
    this.dispatchEvent(new MessageEvent("end", { data: JSON.stringify({ reason }) }));
  }
  close() {
    this.readyState = 2;
  }
}

let host: HTMLDivElement;
let root: Root;
let client: QueryClient;

function draw(asleep: boolean | undefined) {
  act(() => {
    root.render(
      <QueryClientProvider client={client}>
        <LogsPanel name="shop" asleep={asleep} />
      </QueryClientProvider>,
    );
  });
}

async function settle() {
  for (let i = 0; i < 5; i++)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
}

const latest = () => FakeSource.opened[FakeSource.opened.length - 1]!;
const chip = () => host.querySelector(".logs-status");
const notice = () =>
  [...host.querySelectorAll("[data-tone]")].find((n) => /Odoo is not running|أودو لا يعمل/.test(n.textContent ?? ""));

beforeEach(() => {
  vi.useFakeTimers();
  FakeSource.opened = [];
  (window as unknown as { EventSource: unknown }).EventSource = Object.assign(FakeSource, {
    CONNECTING: 0,
    OPEN: 1,
    CLOSED: 2,
  });
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  lang.current = "en";
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
});

/** A paused instance: the stream sends the last lines Odoo wrote, then ends with "stopped". */
async function pausedInstance(asleep: boolean) {
  draw(asleep);
  await settle();
  const source = latest();
  act(() => {
    source.open();
    source.lines([LINE, LINE], "2026-12-05T10:16:41.000000000Z");
    source.end("stopped");
  });
  return source;
}

describe("LogsPanel while Odoo is not running", () => {
  for (const [language, label, live] of [
    ["en", "Not running · last lines", "Live"],
    ["ar", "لا يعمل · آخر الأسطر", "مباشر"],
  ] as const) {
    it(`shows the last lines with a Not running chip and no live controls (${language})`, async () => {
      lang.current = language;
      await pausedInstance(true);
      expect(chip()?.getAttribute("data-status")).toBe("stopped");
      expect(chip()?.textContent).toBe(label);
      expect(host.textContent).not.toContain(live);
      expect(host.querySelector(".logs-follow")).toBeNull(); // no Pause / Resume
      expect(host.querySelector('[aria-label="Refresh every"], [aria-label="حدّث كل"]')).toBeNull();
      expect(notice()).toBeTruthy();
      // the lines stay readable, and searching and downloading still work
      expect(host.querySelector('input[type="search"]')).not.toBeNull();
      expect(host.querySelector('[data-level="info"] .count')?.textContent).toBe("2");
    });
  }

  it("shows the Not running state from the instance's status before the stream says so", async () => {
    draw(true);
    await settle();
    expect(chip()?.getAttribute("data-status")).toBe("stopped");
    expect(host.querySelector(".logs-follow")).toBeNull();
  });

  it("keeps the notice and the lines on screen while it checks again (no flashing)", async () => {
    await pausedInstance(false); // the page still says running: the stream alone says Odoo stopped
    const shown = notice();
    expect(shown).toBeTruthy();
    const opened = FakeSource.opened.length;
    for (let i = 0; i < 3; i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      expect(FakeSource.opened.length).toBe(opened + i + 1); // checked again
      const check = latest();
      expect(check.url).toContain("tail=0"); // only new lines, never the tail again
      act(() => check.open());
      expect(notice()).toBe(shown); // the same element: never unmounted
      expect(chip()?.getAttribute("data-status")).toBe("stopped");
      act(() => {
        check.lines([]);
        check.end("stopped");
      });
      expect(notice()).toBe(shown);
      expect(host.querySelector('[data-level="info"] .count')?.textContent).toBe("2"); // the lines kept
    }
  });

  it("follows live again when the instance starts", async () => {
    await pausedInstance(true);
    const opened = FakeSource.opened.length;
    draw(false); // the instance page: the instance started
    expect(FakeSource.opened.length).toBe(opened + 1);
    const again = latest();
    expect(again.url).toContain("after=");
    act(() => {
      again.open();
      again.lines(["2026-12-05 10:20:00,000 7 INFO shop odoo.service.server: HTTP service running"]);
    });
    expect(chip()?.getAttribute("data-status")).toBe("live");
    expect(notice()).toBeUndefined();
    expect(host.querySelector(".logs-follow")).not.toBeNull();
  });
});
