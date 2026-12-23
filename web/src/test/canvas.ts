// A stand-in for the 2D canvas jsdom does not have: it takes every call and counts them, so a test can tell whether
// something was drawn and when drawing stopped.

import { vi } from "vitest";

export interface Drawn {
  calls: Record<string, number>;
}

export function stubCanvas(): Drawn {
  const drawn: Drawn = { calls: {} };
  const context = new Proxy({} as Record<string, unknown>, {
    get(target, name: string) {
      if (name in target) return target[name];
      return (...args: unknown[]) => {
        drawn.calls[name] = (drawn.calls[name] ?? 0) + 1;
        if (name.startsWith("create")) return { addColorStop: () => {} };
        void args;
        return undefined;
      };
    },
    set(target, name: string, value) {
      target[name] = value;
      return true;
    },
  });
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation((() => context) as never);
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  vi.stubGlobal(
    "ImageData",
    class {
      data: Uint8ClampedArray;
      constructor(
        public width: number,
        public height: number,
      ) {
        this.data = new Uint8ClampedArray(width * height * 4);
      }
    },
  );
  return drawn;
}

/** Gives an element a place in the window. */
export function placed<T extends Element>(el: T, x: number, y: number, w: number, h: number): T {
  el.getBoundingClientRect = () =>
    ({ x, y, left: x, top: y, width: w, height: h, right: x + w, bottom: y + h, toJSON: () => ({}) }) as DOMRect;
  return el;
}
