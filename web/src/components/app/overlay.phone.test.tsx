// The notices (toasts) on a phone (components/app/phone-notices.ts): one shown in full, the others counted behind it,
// each removed by a swipe or its close button. Run with `npm test`.

// @vitest-environment jsdom
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import common from "@/i18n/common";
import { PHONE } from "@/lib/media";
import { ToastProvider, useToast } from "./overlay";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

function Push({ count }: { count: number }) {
  const toast = useToast();
  useEffect(() => {
    for (let i = 1; i <= count; i++) toast("info", `Notice ${i}`, undefined, { sticky: true });
  }, [count, toast]);
  return null;
}

/** A notice that goes by itself, then one that stays in front of it. */
let push: ReturnType<typeof useToast>;
function Timed() {
  const toast = useToast();
  push = toast;
  useEffect(() => {
    toast("success", "Saved");
    toast("error", "Failed", undefined, { sticky: true });
  }, [toast]);
  return null;
}

let root: Root;
let host: HTMLElement;
function draw(count: number, phone = true, child = <Push count={count} />) {
  window.matchMedia = ((query: string) => ({
    matches: phone && query === PHONE,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
  act(() => root.render(<ToastProvider>{child}</ToastProvider>));
}
const drawTimed = () => draw(0, true, <Timed />);
beforeEach(() => {
  vi.useFakeTimers();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
});

const notices = () => [...document.querySelectorAll<HTMLElement>(".toasts > .toast")];
const shown = () => notices().filter((one) => !one.inert && !one.hasAttribute("inert"));
const settle = () => act(() => vi.advanceTimersByTime(1000));
function swipe(node: HTMLElement, way: number, ms = 400, buttons = 1) {
  const send = (type: string, x: number, at: number) => {
    const event = new MouseEvent(type, { bubbles: true, clientX: x, button: 0, buttons });
    Object.defineProperties(event, {
      pointerId: { value: 1 },
      isPrimary: { value: true },
      timeStamp: { value: at },
    });
    act(() => void node.dispatchEvent(event));
  };
  // from 1000: React reads a time of 0 as no time and puts the clock's there
  send("pointerdown", 200, 1000);
  send("pointermove", 200 + way / 2, 1000 + ms / 2);
  send("pointermove", 200 + way, 1000 + ms);
  send("pointerup", 200 + way, 1000 + ms);
}

it("shows the newest and counts the others behind it", () => {
  draw(3);
  expect(shown().map((one) => one.textContent)).toEqual(["Notice 3"]);
  expect(shown()[0]!.dataset.more).toBe("2 more notices");
  expect(document.querySelector(".toasts")!.getAttribute("aria-live")).toBe("polite");
});

it("shows the next one when the close button removes the first", () => {
  draw(2);
  act(() => shown()[0]!.querySelector<HTMLElement>(".toast-close")!.click());
  settle();
  expect(notices().map((one) => one.textContent)).toEqual(["Notice 1"]);
  expect(shown()).toHaveLength(1);
  expect(shown()[0]!.dataset.more).toBeUndefined();
});

it.each([
  ["to the right", 120],
  ["to the left", -120],
])("is removed by a swipe %s", (_, way) => {
  draw(1);
  swipe(shown()[0]!, way);
  settle();
  expect(notices()).toHaveLength(0);
});

it("goes back to its place after a short, slow move", () => {
  draw(1);
  swipe(shown()[0]!, 30);
  settle();
  expect(notices()).toHaveLength(1);
  expect(notices()[0]!.style.transform).toBe("");
});

it("does not follow a mouse that moves over it with no button held", () => {
  draw(1);
  swipe(shown()[0]!, 120, 400, 0);
  settle();
  expect(notices()).toHaveLength(1);
  expect(notices()[0]!.style.transform).toBe("");
});

it("starts the time of a waiting notice only when it is shown", () => {
  drawTimed();
  const texts = () => notices().map((one) => one.textContent);
  act(() => vi.advanceTimersByTime(60_000)); // the sticky one is in front: the one behind it waits
  expect(texts()).toEqual(["Saved", "Failed"]);
  act(() => shown()[0]!.querySelector<HTMLElement>(".toast-close")!.click());
  settle();
  expect(shown().map((one) => one.textContent)).toEqual(["Saved"]);
  act(() => vi.advanceTimersByTime(60_000));
  settle();
  expect(notices()).toHaveLength(0);
});

it("does not stay held when the notice with the focus goes behind a new one", () => {
  drawTimed();
  act(() => shown()[0]!.querySelector<HTMLElement>(".toast-close")!.click());
  settle();
  act(() => shown()[0]!.querySelector<HTMLElement>(".toast-close")!.focus());
  act(() => push("success", "Copied"));
  act(() => vi.advanceTimersByTime(60_000));
  settle();
  act(() => vi.advanceTimersByTime(60_000));
  settle();
  expect(notices()).toHaveLength(0);
});

it("says how many wait, in Arabic too", () => {
  const { moreNotices } = common.ar.common;
  expect([1, 2, 3].map(moreNotices)).toEqual(["إشعار آخر", "إشعاران آخران", "3 إشعارات أخرى"]);
});

it("is removed by a short, quick flick", () => {
  draw(1);
  swipe(shown()[0]!, 30, 40);
  settle();
  expect(notices()).toHaveLength(0);
});

it("leaves room on the page only while a notice is there", () => {
  draw(1);
  const { style } = document.documentElement;
  expect(style.getPropertyValue("--notice-room")).not.toBe("");
  swipe(shown()[0]!, 120);
  settle();
  expect(style.getPropertyValue("--notice-room")).toBe("");
  expect(style.getPropertyValue("--notice-end")).toBe("");
});

it("keeps what is read in place when a scrolled page starts lower, and back", () => {
  const sheet = document.head.appendChild(document.createElement("style"));
  sheet.textContent = ".page { padding-top: 24px } [data-notice-room] .page { padding-top: 104px }";
  const page = document.body.appendChild(document.createElement("main"));
  page.className = "page";
  const scrolls = document.documentElement;
  Object.defineProperty(document, "scrollingElement", { configurable: true, value: scrolls });
  scrolls.scrollTop = 500;
  draw(1);
  expect(scrolls.scrollTop).toBe(580);
  swipe(shown()[0]!, 120);
  settle();
  expect(scrolls.scrollTop).toBe(500);
  scrolls.scrollTop = 0;
  page.remove();
  sheet.remove();
});

it("shows below the head of a side panel, also one that opens later", async () => {
  draw(1);
  const column = document.querySelector<HTMLElement>(".toasts")!;
  const panel = document.createElement("div");
  panel.className = "drawer";
  const head = panel.appendChild(document.createElement("div"));
  head.className = "drawer-head";
  head.getBoundingClientRect = () => ({ bottom: 104 }) as DOMRect;
  await act(async () => void document.body.append(panel));
  expect(column.style.top).toBe("112px");
  await act(async () => panel.remove());
  expect(column.style.top).toBe("");
});

it("changes nothing on a wider screen", () => {
  draw(3, false);
  expect(shown()).toHaveLength(3);
  expect(notices().every((one) => one.dataset.more === undefined)).toBe(true);
  swipe(notices()[0]!, 200);
  settle();
  expect(notices()).toHaveLength(3);
  expect(document.documentElement.style.getPropertyValue("--notice-room")).toBe("");
});
