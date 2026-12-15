// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { installTabsWheel } from "./tabs-wheel";

function row(scrollWidth: number, clientWidth: number, dir = "ltr") {
  const tabs = document.createElement("nav");
  tabs.className = "tabs";
  tabs.dir = dir;
  Object.defineProperty(tabs, "scrollWidth", { value: scrollWidth });
  Object.defineProperty(tabs, "clientWidth", { value: clientWidth });
  const tab = document.createElement("a");
  tabs.appendChild(tab);
  document.body.appendChild(tabs);
  return { tabs, tab };
}

const wheel = (target: Element, deltaY: number, deltaX = 0) => {
  const event = new WheelEvent("wheel", { deltaY, deltaX, bubbles: true, cancelable: true });
  target.dispatchEvent(event);
  return event;
};

describe("a row of tabs too long for its width", () => {
  let remove: () => void;
  beforeEach(() => (remove = installTabsWheel()));
  afterEach(() => {
    remove();
    document.body.innerHTML = "";
  });

  it("scrolls sideways with the mouse wheel, from any tab in it", () => {
    const { tabs, tab } = row(1200, 600);
    const event = wheel(tab, 100);
    expect(tabs.scrollLeft).toBe(100);
    expect(event.defaultPrevented).toBe(true); // the page does not scroll as well
    wheel(tab, -40);
    expect(tabs.scrollLeft).toBe(60);
  });

  it("scrolls towards the end of the row in Arabic too (right to left)", () => {
    const { tabs, tab } = row(1200, 600, "rtl");
    wheel(tab, 100);
    expect(tabs.scrollLeft).toBe(-100);
  });

  it("leaves a row that fits, a sideways gesture and the rest of the page alone", () => {
    const fits = row(500, 600);
    expect(wheel(fits.tab, 100).defaultPrevented).toBe(false);
    const long = row(1200, 600);
    expect(wheel(long.tab, 5, 80).defaultPrevented).toBe(false); // a trackpad already scrolls it sideways
    expect(long.tabs.scrollLeft).toBe(0);
    const other = document.createElement("div");
    document.body.appendChild(other);
    expect(wheel(other, 100).defaultPrevented).toBe(false);
  });
});
