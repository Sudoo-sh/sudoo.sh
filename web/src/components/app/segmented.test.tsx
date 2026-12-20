// The segmented control's thumb (components/app/basics.tsx) follows the chosen option. Run with `npm test`.
// @vitest-environment jsdom
import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Segmented } from "@/components/app/basics";

// The thumb behind the chosen option follows that option's size and place, also when they change after the first
// paint (the web font arriving after a reload without the cache, a count filled in later): it was measured once.
let width = 40;
let left = 0;
let resized: (() => void) | null = null;

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockImplementation(() => width);
  vi.spyOn(HTMLElement.prototype, "offsetLeft", "get").mockImplementation(() => left);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: () => void) {
        resized = callback;
      }
      observe() {}
      disconnect() {}
    },
  );
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  resized = null;
  width = 40;
  left = 0;
});

const thumb = (container: HTMLElement) => container.querySelector<HTMLElement>(".thumb");

describe("Segmented", () => {
  it("moves the thumb when the options change size after the first paint", () => {
    const options = [
      { value: "all", label: "All (10)" },
      { value: "active", label: "Active (4)" },
    ];
    const { container } = render(<Segmented value="active" options={options} onChange={() => {}} />);
    expect(thumb(container)?.style.width).toBe("40px");

    width = 72;
    left = 64;
    act(() => resized?.());

    expect(thumb(container)?.style.width).toBe("72px");
    expect(thumb(container)?.style.transform).toBe("translateX(64px)");
  });

  it("measures again when a label changes", () => {
    const first = [
      { value: "all", label: "All (0)" },
      { value: "active", label: "Active (0)" },
    ];
    const { container, rerender } = render(<Segmented value="active" options={first} onChange={() => {}} />);

    width = 90;
    const later = [
      { value: "all", label: "All (10)" },
      { value: "active", label: "Active (4)" },
    ];
    rerender(<Segmented value="active" options={later} onChange={() => {}} />);

    expect(thumb(container)?.style.width).toBe("90px");
  });
});
