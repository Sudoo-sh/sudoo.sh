// The notices (toasts) on a phone (components/app/phone-notices.ts): one shown in full, the others counted behind it,
// each removed by a swipe or its close button. Run with `npm test`.

// @vitest-environment jsdom
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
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

let root: Root;
let host: HTMLElement;
function draw(count: number, phone = true) {
  window.matchMedia = ((query: string) => ({
    matches: phone && query === PHONE,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
  act(() =>
    root.render(
      <ToastProvider>
        <Push count={count} />
      </ToastProvider>,
    ),
  );
}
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
function swipe(node: HTMLElement, way: number, ms = 400) {
  const send = (type: string, x: number, at: number) => {
    const event = new MouseEvent(type, { bubbles: true, clientX: x, button: 0 });
    Object.defineProperties(event, {
      pointerId: { value: 1 },
      isPrimary: { value: true },
      timeStamp: { value: at },
    });
    act(() => void node.dispatchEvent(event));
  };
  send("pointerdown", 200, 0);
  send("pointermove", 200 + way / 2, ms / 2);
  send("pointermove", 200 + way, ms);
  send("pointerup", 200 + way, ms);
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

it("leaves room on the page only while a notice is there", () => {
  draw(1);
  const { style } = document.documentElement;
  expect(style.getPropertyValue("--notice-room")).not.toBe("");
  swipe(shown()[0]!, 120);
  settle();
  expect(style.getPropertyValue("--notice-room")).toBe("");
  expect(style.getPropertyValue("--notice-end")).toBe("");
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
