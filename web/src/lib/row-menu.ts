// When a right click on a row opens the panel's own menu (components/app/row-menu.tsx), and when the browser's own
// menu stays. PANEL_CONTEXT_MENU switches the panel's menu off for everyone.

let on = true;
/** PANEL_CONTEXT_MENU: false leaves every right click to the browser. Signed out, or not told, it is on. */
export function applyContextMenu(allowed: boolean | undefined) {
  on = allowed !== false;
}
export const contextMenuOn = () => on;

/** What people copy, type in or read closely: the browser's own menu has the commands for it. */
const TEXT = [
  "input",
  "textarea",
  "select",
  "[contenteditable]:not([contenteditable='false'])",
  "code",
  "pre",
  "kbd",
  "samp",
  "[data-selectable]",
  ".xterm",
].join(",");
/** Pictures with a meaning of their own; a decorative one (empty alt, aria-hidden) belongs to the row. */
const PICTURE = "img:not([alt='']), video, canvas";

/** Whether the menu key or Shift+F10 asked for the menu, not the pointer (a Mac's Ctrl+click is the pointer). */
export const fromKeyboard = (event: MouseEvent) => event.button !== 2 && !event.ctrlKey;

/** Whether this contextmenu event on `row` is left to the browser. The link that opens the row itself is
 *  marked data-row-link: the row's menu has "Open in new tab" and "Copy link" for it. */
export function leaveToBrowser(event: MouseEvent, row: Element): boolean {
  if (!on || event.defaultPrevented) return true;
  // Shift with the right button always brings the browser's menu (Shift+F10 is a key, not that)
  if (event.shiftKey && !fromKeyboard(event)) return true;
  // a long press: the browser's own, so that scrolling and moving a branch by a long press stay as they are
  if ((event as PointerEvent).pointerType === "touch") return true;
  const target = event.target;
  // something drawn elsewhere on the page (a dialog or a menu this row opened) passes its events here too
  if (!(target instanceof Element) || !row.contains(target)) return true;
  const inside = (selector: string) => {
    const found = target.closest(selector);
    return !!found && row.contains(found);
  };
  if (inside(TEXT)) return true;
  if (inside(PICTURE) && !inside("[aria-hidden='true']")) return true;
  const link = target.closest("a[href]");
  if (link && row.contains(link) && link !== row && !link.hasAttribute("data-row-link")) return true;
  const selection = window.getSelection();
  return !!selection?.rangeCount && !!selection.toString() && selection.getRangeAt(0).intersectsNode(target);
}
