// @vitest-environment jsdom
// A row of tabs with More after it (OverflowLinks). The row does not scroll: the tabs that do not fit are in More,
// which takes room from the row when it appears, so what fits is decided with that room already taken, before the row
// is first drawn. The open tab is always in the row.
//
// jsdom lays nothing out, so a small fake layout stands in: tabs of fixed widths, in a row as wide as the whole control
// less More's room once More is there.

import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OverflowLinks, type OverflowLink } from "./OverflowLinks";

const fake = { control: 600, more: 80, tab: 100, count: 8 };

const isRow = (el: Element) => el.classList.contains("overflow-links-row");
const isControl = (el: Element) => el.classList.contains("overflow-links");
const moreShown = (el: Element) => !!el.closest(".overflow-links")?.querySelector(".overflow-links-more");
const rowWidth = (row: Element) => fake.control - (moreShown(row) ? fake.more : 0);
const rect = (left: number, right: number) =>
  ({ left, right, top: 0, bottom: 40, width: right - left, height: 40, x: left, y: 0, toJSON: () => ({}) }) as DOMRect;

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return rect(0, this.hasAttribute("data-tab-link") ? fake.tab : 0);
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
    if (isRow(this)) return rowWidth(this);
    return isControl(this) ? fake.control : 0;
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  Object.assign(fake, { control: 600, more: 80, tab: 100, count: 8 });
});

const links = (current = 0): OverflowLink[] =>
  Array.from({ length: fake.count }, (_, index) => ({
    to: `/t/${index}`,
    label: `Tab ${index}`,
    icon: null,
    current: index === current,
  }));

const draw = (current = 0) =>
  render(
    <MemoryRouter>
      <OverflowLinks label="Tabs" more="More" links={links(current)} />
    </MemoryRouter>,
  );

const inSight = () =>
  [...document.querySelectorAll(".overflow-links-row [data-tab-link]:not([data-out])")].map((tab) =>
    tab.textContent!.trim(),
  );

const trigger = () => document.querySelector<HTMLButtonElement>("[data-overflow-trigger]");

/** the labels More lists, read from its open menu */
function listed(): string[] {
  const anchor = trigger()!.closest(".menu-anchor")!;
  act(() => {
    fireEvent.keyDown(anchor, { key: "Enter" });
  });
  return [...document.querySelectorAll("[data-overflow-link]")].map((link) => link.textContent!.trim());
}

describe("More after a row of tabs", () => {
  it("is not there when every tab fits", () => {
    fake.control = 800;
    draw();
    expect(trigger()).toBeNull();
  });

  it("lists the tabs its own room cuts or hides, from the first render", () => {
    // 600 wide: without More tabs 0-5 fit; More's 80 leaves 520, so tab 5 would be cut and is listed too
    draw();
    expect(listed()).toEqual(["Tab 5", "Tab 6", "Tab 7"]);
  });

  it("leaves in the row, in sight, only the tabs that fit", () => {
    draw();
    expect(inSight()).toEqual(["Tab 0", "Tab 1", "Tab 2", "Tab 3", "Tab 4"]);
  });

  it("keeps the open tab in the row, in its last place, and lists the tab it took the place of", () => {
    draw(7);
    expect(inSight()).toEqual(["Tab 0", "Tab 1", "Tab 2", "Tab 3", "Tab 7"]);
    expect(listed()).toEqual(["Tab 4", "Tab 5", "Tab 6"]);
  });

  it("does not move by a wheel, a swipe or a scroll: the same tabs stay in the row", () => {
    draw();
    const row = document.querySelector(".overflow-links-row")!;
    const before = inSight();
    act(() => {
      row.scrollLeft = 300;
      fireEvent.scroll(row);
      fireEvent.wheel(row, { deltaY: 300 });
    });
    expect(inSight()).toEqual(before);
  });

  it("is marked measured once its room is decided; before that the row is kept out of sight, not drawn cut", () => {
    // the server's markup, before any layout: the control says it is not measured yet (the stylesheet keeps the
    // row's room but draws none of it), and no More is decided yet
    const before = renderToStaticMarkup(
      <MemoryRouter>
        <OverflowLinks label="Tabs" more="More" links={links()} />
      </MemoryRouter>,
    );
    expect(before).toMatch(/class="overflow-links"(?![^>]*data-measured)/);
    expect(before).not.toContain("data-overflow-trigger");
    draw();
    expect(document.querySelector(".overflow-links")!.hasAttribute("data-measured")).toBe(true);
  });
});
