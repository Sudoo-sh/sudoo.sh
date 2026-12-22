// The quiet places of the page: words, fields, buttons, pictures, charts, logs, terminals and status marks. Nothing
// is ever drawn over them, so an effect cannot make anything harder to read. They are kept as a coarse map of the
// window and some of the page above and below it; the map is made in small steps between frames, only after the page
// changed or was scrolled far.

import type { Box } from "./frost";

/** One cell of the map, in pixels. */
const CELL = 4;
/** Room kept around each word and control. */
const AROUND = 3;
/** Everything inside these is left alone as a whole. */
const WHOLE =
  "input, textarea, select, button, img, svg, canvas:not([data-effect-canvas]), video, iframe, pre, code, kbd, " +
  "[role=button], [role=switch], [role=progressbar], [role=status], [role=alert], [role=log], [contenteditable], " +
  ".terminal, .xterm, .status, .dot, [data-effect-quiet]";
const SKIP = new Set(["SCRIPT", "STYLE", "TEMPLATE", "OPTION"]);

export interface QuietMap {
  /** Whether a round thing at (x, y) of the window, of radius r, would touch something to read or use. Outside the
   *  known part of the page the answer is yes. */
  at(x: number, y: number, r: number): boolean;
  /** The quiet places inside an element, relative to its corner. */
  inside(el: Element): Box[];
  /** How far the page was scrolled when the map was made. */
  scrolled: number;
}

interface Place {
  el: Element;
  box: Box; // from the top of the page
}

/** Makes a map of `root` step by step: call `step` with the milliseconds it may take until it gives the map. */
export function mapQuietPlaces(root: Element, view: { x: number; y: number; w: number; h: number }) {
  const scrolled = window.scrollY;
  const above = view.h / 2;
  const cols = Math.ceil(view.w / CELL);
  const rows = Math.ceil((view.h + 2 * above) / CELL);
  const cells = new Uint8Array(cols * rows);
  const places: Place[] = [];
  const range = document.createRange();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, (node) => {
    if (node.nodeType === Node.TEXT_NODE)
      return node.nodeValue?.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
    const el = node as Element;
    if (SKIP.has(el.nodeName) || el.matches("[data-effect-canvas], .topbar")) return NodeFilter.FILTER_REJECT;
    return el.matches(WHOLE) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
  });
  const add = (el: Element, rect: DOMRect) => {
    if (rect.width < 1 || rect.height < 1) return;
    const pageY = rect.top + window.scrollY; // the page may be scrolled between two steps
    const x = rect.left - view.x;
    const y = pageY - scrolled - view.y;
    if (y + rect.height < -above || y > view.h + above || x + rect.width < 0 || x > view.w) return;
    places.push({ el, box: { x: rect.left, y: pageY, w: rect.width, h: rect.height } });
    const left = Math.max(0, Math.floor((x - AROUND) / CELL));
    const right = Math.min(cols, Math.ceil((x + rect.width + AROUND) / CELL));
    const top = Math.max(0, Math.floor((y + above - AROUND) / CELL));
    const bottom = Math.min(rows, Math.ceil((y + above + rect.height + AROUND) / CELL));
    for (let row = top; row < bottom; row++) cells.fill(1, row * cols + left, row * cols + right);
  };

  const cell = (x: number, y: number) => {
    const col = Math.floor((x - view.x) / CELL);
    const row = Math.floor((y - view.y + above + window.scrollY - scrolled) / CELL);
    if (col < 0 || col >= cols || row < 0 || row >= rows) return true;
    return cells[row * cols + col] === 1;
  };
  const map: QuietMap = {
    scrolled,
    at(x, y, r) {
      for (let dx = -r; ; dx = Math.min(r, dx + CELL)) {
        for (let dy = -r; ; dy = Math.min(r, dy + CELL)) {
          if (cell(x + dx, y + dy)) return true;
          if (dy >= r) break;
        }
        if (dx >= r) break;
      }
      return false;
    },
    inside(el) {
      const own = el.getBoundingClientRect();
      const now = window.scrollY;
      return places
        .filter((place) => el.contains(place.el))
        .map(({ box }) => ({ x: box.x - own.left, y: box.y - now - own.top, w: box.w, h: box.h }));
    },
  };

  let node: Node | null = walker.nextNode();
  return {
    step(milliseconds: number): QuietMap | null {
      const until = performance.now() + milliseconds;
      while (node) {
        if (node.nodeType === Node.TEXT_NODE) {
          const parent = node.parentElement;
          if (parent) {
            range.selectNodeContents(node);
            for (const rect of range.getClientRects()) add(parent, rect);
          }
        } else add(node as Element, (node as Element).getBoundingClientRect());
        node = walker.nextNode();
        if (performance.now() >= until) return node ? null : map;
      }
      return map;
    },
  };
}
