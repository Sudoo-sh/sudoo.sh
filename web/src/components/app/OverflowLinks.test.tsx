// @vitest-environment jsdom
// A row of tabs with More after it (OverflowLinks): More takes room from the row when it appears, so which tabs it
// lists, and where the open tab sits, are decided with that room already taken, before the row is first drawn. More
// is drawn as the selected tab only while the open tab is one of the tabs it lists.
//
// jsdom lays nothing out, so a small fake layout stands in: tabs of fixed widths side by side, in a row as wide as the
// whole control less More's room once More is there, scrolled by the row's scrollLeft.

import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OverflowLinks, type OverflowLink } from "./OverflowLinks";

const fake = { control: 600, more: 80, tab: 100, count: 8 };
const scrolled = new WeakMap<Element, number>();

const isRow = (el: Element) => el.classList.contains("overflow-links-row");
const isControl = (el: Element) => el.classList.contains("overflow-links");
const rowOf = (el: Element) => el.closest(".overflow-links-row");
const moreShown = (el: Element) => !!el.closest(".overflow-links")?.querySelector(".overflow-links-more");
const rowWidth = (row: Element) => fake.control - (moreShown(row) ? fake.more : 0);
const content = () => fake.tab * fake.count;
const tabIndex = (el: Element) => [...(rowOf(el)?.querySelectorAll("[data-tab-link]") ?? [])].indexOf(el);
const rect = (left: number, right: number) =>
  ({ left, right, top: 0, bottom: 40, width: right - left, height: 40, x: left, y: 0, toJSON: () => ({}) }) as DOMRect;

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    if (isRow(this)) return rect(0, rowWidth(this));
    if (this.hasAttribute("data-tab-link")) {
      const left = tabIndex(this) * fake.tab - (scrolled.get(rowOf(this)!) ?? 0);
      return rect(left, left + fake.tab);
    }
    return rect(0, 0);
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
    if (isRow(this)) return rowWidth(this);
    if (isControl(this)) return fake.control;
    return 0;
  });
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(function (this: HTMLElement) {
    return isRow(this) ? Math.max(content(), rowWidth(this)) : 0;
  });
  vi.spyOn(HTMLElement.prototype, "scrollLeft", "get").mockImplementation(function (this: HTMLElement) {
    return scrolled.get(this) ?? 0;
  });
  vi.spyOn(HTMLElement.prototype, "scrollLeft", "set").mockImplementation(function (this: HTMLElement, value) {
    scrolled.set(this, value);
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

const rowTab = (label: string) =>
  [...document.querySelectorAll<HTMLElement>(".overflow-links-row [data-tab-link]")].find(
    (link) => link.textContent!.trim() === label,
  )!;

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

  it("draws no tab cut at the row's edge: the tabs More lists are left out of sight in the row", () => {
    draw();
    expect(rowTab("Tab 5").hasAttribute("data-out")).toBe(true);
    expect(rowTab("Tab 7").hasAttribute("data-out")).toBe(true);
    expect(rowTab("Tab 4").hasAttribute("data-out")).toBe(false);
  });

  it("keeps the open tab in sight beside More, so More is not drawn as the selected tab", () => {
    // tab 5 is open: in sight in the whole width, it would end up behind More's room
    draw(5);
    expect(trigger()!.classList.contains("active")).toBe(false);
    expect(listed()).not.toContain("Tab 5");
    const tab = rowTab("Tab 5").getBoundingClientRect();
    expect(tab.right).toBeLessThanOrEqual(fake.control - fake.more);
  });

  it("is drawn as the selected tab while the open tab is scrolled out of sight", () => {
    draw(0);
    expect(trigger()!.classList.contains("active")).toBe(false);
    const row = document.querySelector(".overflow-links-row")!;
    act(() => {
      row.scrollLeft = 300;
      fireEvent.scroll(row);
    });
    expect(trigger()!.classList.contains("active")).toBe(true);
    expect(listed()).toContain("Tab 0");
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
