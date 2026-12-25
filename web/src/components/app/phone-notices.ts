// The notices (toasts) on a phone: at the top, below the header, one shown in full and the others counted behind it
// (styles/_components.scss, "notices on a phone"). At the bottom they covered the main button of a page or a dialog.
// Wider screens keep the column (or the pile) in the corner: nothing here runs there.

import { useLayoutEffect, useRef, type PointerEvent, type RefObject } from "react";

const GAP = 8;
/** How far a notice is moved before it is a swipe and not a tap, and before letting go removes it. */
const STARTS = 8;
const REMOVES = 72;
/** A quick flick removes it too (pixels per millisecond), over at least this way. */
const FLICK = { speed: 0.5, way: 24 };

const VARS = ["--notice-end", "--notice-room"] as const;

/** Tells the page where the notice ends, so that nothing people need is under it: a dialog is never taller than what
 *  is left (--notice-end), and a page or a side panel starts lower while a notice stays until it is closed
 *  (--notice-room; one that goes by itself does not move the page). `front`: the notice shown, by its id. */
export function useNoticeRoom(
  stack: RefObject<HTMLElement | null>,
  front: { id: number; stays: boolean; more: number } | null,
) {
  const id = front?.id;
  const stays = front?.stays;
  const more = front?.more;
  useLayoutEffect(() => {
    const column = stack.current;
    const node = column?.querySelector<HTMLElement>(`[data-id="${id}"]`);
    if (!column || !node) {
      column?.style.removeProperty("top");
      setRoom(0, 0);
      return;
    }
    const write = () => {
      // under the head of an open side panel: it has buttons, and can be taller than the top bar
      const head = document.querySelector(".drawer .drawer-head");
      if (head) column.style.top = `${head.getBoundingClientRect().bottom + GAP}px`;
      else column.style.removeProperty("top");
      const height = column.offsetHeight + GAP;
      setRoom(column.offsetTop + height, stays ? height : 0);
    };
    const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(write);
    const follow = () => {
      write();
      sizes?.disconnect();
      sizes?.observe(column); // the phone is turned, or the text wraps differently
      const head = document.querySelector(".drawer .drawer-head");
      if (head) sizes?.observe(head); // its second line arrives with its data
    };
    follow();
    const panels = new MutationObserver(follow); // a side panel opens or closes: it is drawn straight in <body>
    panels.observe(document.body, { childList: true });
    return () => {
      sizes?.disconnect();
      panels.disconnect();
    };
  }, [stack, id, stays, more]);
  useLayoutEffect(() => () => setRoom(0, 0), []);
}

/** What starts lower while a notice stays (its top padding grows), and what scrolls it. */
const MOVED = [
  { inside: ".page", scroller: () => document.scrollingElement },
  { inside: ".drawer .drawer-body", scroller: (body: Element) => body },
];
const padding = (box: Element) => parseFloat(getComputedStyle(box).paddingTop) || 0;

function setRoom(end: number, next: number) {
  const { style } = document.documentElement;
  // what is being read stays where it is. A browser does not see to this itself (a change of padding switches its
  // scroll anchoring off), so the scroll follows the padding
  const read = MOVED.flatMap(({ inside, scroller }) =>
    [...document.querySelectorAll(inside)].flatMap((box) => {
      const scrolls = scroller(box);
      return scrolls && scrolls.scrollTop > 0 ? [{ box, scrolls, was: padding(box) }] : [];
    }),
  );
  document.documentElement.toggleAttribute("data-notice-room", next > 0);
  if (end) style.setProperty("--notice-end", `${end}px`);
  if (next) style.setProperty("--notice-room", `${next}px`);
  if (!end) style.removeProperty(VARS[0]);
  if (!next) style.removeProperty(VARS[1]);
  for (const { box, scrolls, was } of read) {
    const moved = padding(box) - was;
    if (moved) scrolls.scrollTop += moved;
  }
}

/** Swiping a notice to either side removes it; a tap on it, and moving the page up and down over it, work as always. */
export function useSwipe(remove: (id: number) => void) {
  const swipe = useRef<{ pointer: number; x: number; at: number; moving: boolean } | null>(null);
  return (id: number) => ({
    onPointerDown(event: PointerEvent<HTMLElement>) {
      if (!event.isPrimary || event.button !== 0) return;
      swipe.current = { pointer: event.pointerId, x: event.clientX, at: event.timeStamp, moving: false };
    },
    onPointerMove(event: PointerEvent<HTMLElement>) {
      const now = swipe.current;
      if (!now || now.pointer !== event.pointerId) return;
      // a mouse (a narrow window) let go outside the notice before it was a swipe: moving back over it is none
      if (!now.moving && event.buttons === 0) {
        swipe.current = null;
        return;
      }
      const way = event.clientX - now.x;
      if (!now.moving) {
        if (Math.abs(way) < STARTS) return;
        now.moving = true;
        event.currentTarget.setPointerCapture?.(event.pointerId); // from here on it is no tap on a button in it
        event.currentTarget.dataset.swiping = "";
      }
      event.currentTarget.style.transform = `translateX(${way}px)`;
    },
    onPointerUp(event: PointerEvent<HTMLElement>) {
      const now = swipe.current;
      if (!now || now.pointer !== event.pointerId) return;
      const way = event.clientX - now.x;
      const far = Math.abs(way);
      const speed = far / Math.max(1, event.timeStamp - now.at);
      const goes = now.moving && (far >= REMOVES || (far >= FLICK.way && speed >= FLICK.speed));
      // it leaves on the side it was swiped to
      if (goes) event.currentTarget.style.setProperty("--toast-out", `translateX(${way < 0 ? "-" : ""}110%)`);
      rest(event.currentTarget);
      swipe.current = null;
      if (goes) remove(id);
    },
    onPointerCancel(event: PointerEvent<HTMLElement>) {
      rest(event.currentTarget);
      swipe.current = null;
    },
  });
}

function rest(node: HTMLElement) {
  delete node.dataset.swiping;
  node.style.removeProperty("transform");
}
