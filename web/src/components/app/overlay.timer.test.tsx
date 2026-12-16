// How long toasts stay (components/app/overlay.tsx): today's times by default, the person's choice otherwise; their
// time stops while the pointer is over them or the keyboard focus is in them; a toast with a button stays until it is
// closed. Run with `npm test`.

// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ToastTime } from "@/lib/notify";
import { ToastProvider, useSetToastTime, useToast, type ToastOptions } from "./overlay";

// the words read the chosen language from the page when they load: no page here
vi.mock("@/i18n", () => ({ useT: () => ({ common: { close: "Close" } }) }));

function Push({ tone = "info", options, time }: { tone?: "info" | "error"; options?: ToastOptions; time?: ToastTime }) {
  const toast = useToast();
  const setTime = useSetToastTime();
  useEffect(() => {
    if (time) setTime(time);
    toast(tone, "Saved", undefined, options);
  }, [toast, setTime, tone, options, time]);
  return null;
}

const WITH_BUTTON: ToastOptions = { action: { label: "Open the log", run: () => {} } };
const shown = () => screen.queryByText("Saved");
const gone = () => !shown() || shown()!.closest(".toast")?.hasAttribute("data-closing");
const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms));
const stack = () => document.querySelector<HTMLElement>(".toasts")!;

beforeEach(() => {
  vi.useFakeTimers();
  window.matchMedia = (() => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("toasts that close by themselves", () => {
  it("stay 4 seconds by default, as before", () => {
    render(
      <ToastProvider>
        <Push />
      </ToastProvider>,
    );
    wait(3900);
    expect(gone()).toBe(false);
    wait(200);
    expect(gone()).toBe(true);
  });

  it("stay 7 seconds for an error by default", () => {
    render(
      <ToastProvider>
        <Push tone="error" />
      </ToastProvider>,
    );
    wait(6900);
    expect(gone()).toBe(false);
    wait(200);
    expect(gone()).toBe(true);
  });

  it("wait while the pointer is over them and go on from where they stopped", () => {
    render(
      <ToastProvider>
        <Push />
      </ToastProvider>,
    );
    wait(3000);
    fireEvent.pointerEnter(stack());
    wait(10_000);
    expect(gone()).toBe(false);
    fireEvent.pointerLeave(stack());
    wait(900);
    expect(gone()).toBe(false);
    wait(200);
    expect(gone()).toBe(true);
  });

  it("wait while the keyboard focus is in them", () => {
    render(
      <ToastProvider>
        <Push options={WITH_BUTTON} />
        <Push />
        <button type="button">Elsewhere</button>
      </ToastProvider>,
    );
    const action = screen.getByRole("button", { name: "Open the log" });
    act(() => action.focus());
    wait(10_000);
    expect(screen.getAllByText("Saved").every((t) => !t.closest(".toast")?.hasAttribute("data-closing"))).toBe(true);
    act(() => screen.getByRole("button", { name: "Elsewhere" }).focus());
    wait(4100);
    // the plain one closed, the one with a button is still there
    const left = screen.getAllByText("Saved").filter((t) => !t.closest(".toast")?.hasAttribute("data-closing"));
    expect(left).toHaveLength(1);
    expect(left[0]!.closest(".toast")?.textContent).toContain("Open the log");
  });

  it("stay as long as the person chose", () => {
    render(
      <ToastProvider>
        <Push time="longer" />
      </ToastProvider>,
    );
    wait(7900);
    expect(gone()).toBe(false);
    wait(200);
    expect(gone()).toBe(true);
  });

  it("stay until closed when the person chose so, with a close button", () => {
    render(
      <ToastProvider>
        <Push time="until_closed" />
      </ToastProvider>,
    );
    wait(60_000);
    expect(gone()).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(gone()).toBe(true);
  });
});

describe("a toast with a button", () => {
  it("stays until it is closed", () => {
    render(
      <ToastProvider>
        <Push options={WITH_BUTTON} />
      </ToastProvider>,
    );
    wait(60_000);
    expect(gone()).toBe(false);
    expect(screen.getByRole("button", { name: "Close" })).toBeTruthy();
  });
});
