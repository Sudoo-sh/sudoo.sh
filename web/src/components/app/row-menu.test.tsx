// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { createPortal } from "react-dom";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyContextMenu } from "@/lib/row-menu";
import { DirectionProvider } from "@/components/ui/direction";
import { Menu, MenuItem, ToastProvider } from "./overlay";
import { RowMenu } from "./row-menu";

const writeText = vi.fn(async (_: string) => {});
const restore = vi.fn();
const remove = vi.fn();

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  Element.prototype.scrollIntoView = () => {};
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
});
afterEach(() => {
  cleanup();
  applyContextMenu(undefined);
  window.getSelection()?.removeAllRanges();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

const items = () => (
  <>
    <MenuItem disabled onSelect={restore}>
      Restore
    </MenuItem>
    <MenuItem danger onSelect={remove}>
      Delete
    </MenuItem>
  </>
);

/** A row as the pages draw them: a link that opens it, its "..." menu, and things the browser keeps its menu for. */
function Row({ bare = false, dir = "ltr" }: { bare?: boolean; dir?: "ltr" | "rtl" }) {
  const [dialog, setDialog] = useState(false);
  return (
    <DirectionProvider dir={dir}>
      <MemoryRouter>
        <ToastProvider>
          <p>Outside</p>
          <RowMenu
            label="Actions for shop"
            items={bare ? undefined : items}
            to={bare ? undefined : "/i/shop"}
            address={bare ? undefined : "https://shop.example.com"}
          >
            <div data-testid="row">
              <a href="/i/shop" data-row-link>
                shop
              </a>
              <span>Running</span>
              <a href="https://github.com/acme/shop">repository</a>
              <code>abc1234</code>
              <input aria-label="note" />
              <img src="data:," alt="Diagram" />
              <img src="data:," alt="" data-testid="decoration" />
              <button type="button" onClick={() => setDialog(true)}>
                Rename
              </button>
              {!bare && <Menu trigger={() => <button type="button">More</button>}>{items}</Menu>}
              {dialog && createPortal(<div role="dialog">A dialog of the row</div>, document.body)}
            </div>
          </RowMenu>
        </ToastProvider>
      </MemoryRouter>
    </DirectionProvider>
  );
}

/** Right-clicks `on`; true when the browser's own menu is kept. */
const rightClick = (on: Element, init: MouseEventInit = {}) =>
  fireEvent.contextMenu(on, { button: 2, clientX: 40, clientY: 60, ...init });
const menuItems = () => screen.queryAllByRole("menuitem").map((item) => item.textContent?.trim());

describe("a right click on a row", () => {
  it("opens the actions of its ... menu, after the ones for its link and address", () => {
    render(<Row />);
    fireEvent.pointerDown(screen.getByText("More"), { button: 0, ctrlKey: false });
    const own = menuItems();
    expect(own).toEqual(["Restore", "Delete"]);
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });

    expect(rightClick(screen.getByText("Running"))).toBe(false);
    expect(menuItems()).toEqual(["Open in new tab", "Copy link", "Copy address", ...own]);
    expect(screen.getByRole("menu", { name: "Actions for shop" })).toBeTruthy();
  });

  it("runs the same action, and keeps a disabled one disabled", () => {
    render(<Row />);
    rightClick(screen.getByText("Running"));
    const off = screen.getByRole("menuitem", { name: "Restore" });
    expect(off.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(off);
    expect(restore).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));
    expect(remove).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("opens on the row's own link too, and offers it in a new tab", () => {
    render(<Row />);
    expect(rightClick(screen.getByText("shop"))).toBe(false);
    const open = screen.getByRole("menuitem", { name: "Open in new tab" });
    expect(open.getAttribute("href")).toBe("/i/shop");
    expect(open.getAttribute("target")).toBe("_blank");
  });

  it("copies the whole link, and the address", async () => {
    render(<Row />);
    rightClick(screen.getByText("Running"));
    await act(async () => void fireEvent.click(screen.getByRole("menuitem", { name: "Copy link" })));
    expect(writeText).toHaveBeenLastCalledWith(`${window.location.origin}/i/shop`);
    expect(screen.getByText("Copied")).toBeTruthy();
    rightClick(screen.getByText("Running"));
    await act(async () => void fireEvent.click(screen.getByRole("menuitem", { name: "Copy address" })));
    expect(writeText).toHaveBeenLastCalledWith("https://shop.example.com");
  });

  it("shows the link to copy by hand when the browser refuses", async () => {
    writeText.mockRejectedValueOnce(new Error("no"));
    render(<Row />);
    rightClick(screen.getByText("Running"));
    await act(async () => void fireEvent.click(screen.getByRole("menuitem", { name: "Copy address" })));
    expect(screen.getByText("https://shop.example.com")).toBeTruthy();
  });

  it("does not choose the item under the pointer when the right button is let go", () => {
    render(<Row />);
    rightClick(screen.getByText("Running"));
    fireEvent.pointerUp(screen.getByRole("menuitem", { name: "Delete" }), { button: 2 });
    expect(remove).not.toHaveBeenCalled();
  });

  it("opens in Arabic pages as well", () => {
    render(<Row dir="rtl" />);
    rightClick(screen.getByText("Running"));
    expect(screen.getByRole("menu").getAttribute("dir")).toBe("rtl");
  });
});

describe("the browser's own menu stays", () => {
  const kept: [string, () => Element][] = [
    ["a form field", () => screen.getByLabelText("note")],
    ["code", () => screen.getByText("abc1234")],
    ["another link", () => screen.getByText("repository")],
    ["a picture", () => screen.getByAltText("Diagram")],
    ["the page around the rows", () => screen.getByText("Outside")],
  ];
  it.each(kept)("on %s", (_, element) => {
    render(<Row />);
    expect(rightClick(element())).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("with Shift held", () => {
    render(<Row />);
    expect(rightClick(screen.getByText("Running"), { shiftKey: true })).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("on selected text", () => {
    render(<Row />);
    window.getSelection()!.selectAllChildren(screen.getByText("Running"));
    expect(rightClick(screen.getByText("Running"))).toBe(true);
  });

  it("after a long press with a finger", () => {
    render(<Row />);
    const event = new MouseEvent("contextmenu", { bubbles: true, cancelable: true, button: 0 });
    Object.defineProperty(event, "pointerType", { value: "touch" });
    expect(fireEvent(screen.getByText("Running"), event)).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("in a dialog the row opened", () => {
    render(<Row />);
    fireEvent.click(screen.getByText("Rename"));
    expect(rightClick(screen.getByText("A dialog of the row"))).toBe(true);
  });

  it("when the row has nothing to offer", () => {
    render(<Row bare />);
    expect(rightClick(screen.getByText("Running"))).toBe(true);
  });

  it("everywhere while the setting is off", () => {
    applyContextMenu(false);
    render(<Row />);
    expect(rightClick(screen.getByText("Running"))).toBe(true);
    applyContextMenu(true);
    expect(rightClick(screen.getByText("Running"))).toBe(false);
  });

  it("not on a decorative picture, which is part of the row", () => {
    render(<Row />);
    expect(rightClick(screen.getByTestId("decoration"))).toBe(false);
  });
});

describe("with the keyboard", () => {
  it("the menu key and Shift+F10 open it from what has the focus, and the focus comes back", async () => {
    render(<Row />);
    const link = screen.getByText("shop");
    link.focus();
    // both keys reach the page as a contextmenu event without the right button
    expect(rightClick(link, { button: 0, shiftKey: true })).toBe(false);
    expect(screen.getByRole("menu").contains(document.activeElement)).toBe(true);
    await act(async () => {
      fireEvent.keyDown(document.activeElement!, { key: "Escape" });
      await new Promise((done) => setTimeout(done, 20));
    });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(link);
  });
});
