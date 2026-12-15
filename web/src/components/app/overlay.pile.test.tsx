// Toasts piling up behind the newest one while the extra effects are on (components/app/overlay.tsx, PANEL_EFFECTS),
// and standing in a plain column while they are off. Run with `npm test`.

// @vitest-environment jsdom
import { act, useEffect } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { applyEffects } from "@/lib/effects";
import { ToastProvider, useToast } from "./overlay";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

function Push({ count }: { count: number }) {
  const toast = useToast();
  useEffect(() => {
    for (let i = 1; i <= count; i++) toast("info", `Toast ${i}`, undefined, { sticky: true });
  }, [count, toast]);
  return null;
}

let root: Root;
let host: HTMLElement;
beforeEach(() => {
  window.matchMedia = (() => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  applyEffects(undefined);
});

const stack = () => document.querySelector<HTMLElement>(".toasts")!;
const toasts = () => [...stack().querySelectorAll<HTMLElement>(".toast")];

describe("the toasts' pile", () => {
  it("puts the newest in front and the older ones behind it, the fourth and older hidden", () => {
    act(() =>
      root.render(
        <ToastProvider>
          <Push count={4} />
        </ToastProvider>,
      ),
    );
    expect(stack().dataset.pile).toBe("");
    expect(toasts().map((t) => [t.textContent?.slice(0, 7), t.dataset.depth, t.dataset.depthHidden])).toEqual([
      ["Toast 1", "3", ""],
      ["Toast 2", "2", undefined],
      ["Toast 3", "1", undefined],
      ["Toast 4", "0", undefined],
    ]);
  });

  it("is a plain column when the panel's effects are off", () => {
    applyEffects({ on: false, confetti: false });
    act(() =>
      root.render(
        <ToastProvider>
          <Push count={2} />
        </ToastProvider>,
      ),
    );
    expect(stack().dataset.pile).toBeUndefined();
    expect(toasts().every((t) => t.dataset.depth === undefined)).toBe(true);
  });
});
