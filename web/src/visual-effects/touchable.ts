// Where the snow may take hold of the pointer: only where nothing else wants it. Whatever a person can press, type
// in, drag or read under the snow keeps every press.

const USED =
  "a, area, button, input, select, textarea, label, summary, option, img, video, audio, iframe, object, embed, pre, " +
  "code, kbd, canvas:not([data-effect-canvas]), [contenteditable], [draggable=true], [data-effect-quiet], .topbar, " +
  ".xterm, " +
  ["button", "link", "checkbox", "switch", "radio", "tab", "option", "menu", "menuitem", "slider", "scrollbar"]
    .concat(["spinbutton", "textbox", "combobox", "listbox", "tree", "grid", "log", "dialog", "alertdialog"])
    .map((role) => `[role=${role}]`)
    .join(", ") +
  ", [tabindex]:not([tabindex='-1'])";
/** A cursor the page did not choose, or the play's own; any other says the place is for something. */
const PLAIN = new Set(["", "auto", "default", "grab", "grabbing"]);
const TEXT_ROOM = 2;

/** Whether a press at (x, y) of the window, on `target`, may be the snow's. */
export function touchable(target: EventTarget | null, root: Element, x: number, y: number): boolean {
  if (!(target instanceof Element) || !root.contains(target)) return false; // a menu, a dialog, the sidebar
  const used = target.closest(USED);
  if (used && root.contains(used)) return false;
  if (!PLAIN.has(getComputedStyle(target).cursor)) return false;
  return !textAt(target, x, y);
}

function textAt(el: Element, x: number, y: number): boolean {
  const range = document.createRange();
  for (const node of el.childNodes) {
    if (node.nodeType !== Node.TEXT_NODE || !node.nodeValue?.trim()) continue;
    range.selectNodeContents(node);
    for (const { left, top, width, height } of range.getClientRects())
      if (x > left - TEXT_ROOM && x < left + width + TEXT_ROOM && y > top - TEXT_ROOM && y < top + height + TEXT_ROOM)
        return true;
  }
  return false;
}
