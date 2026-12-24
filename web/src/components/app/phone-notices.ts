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
      setRoom(0, 0);
      return;
    }
    const write = () => {
      const height = column.offsetHeight + GAP;
      setRoom(column.offsetTop + height, stays ? height : 0);
    };
    write();
    if (typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(write); // the phone is turned, or the text wraps differently
    watch.observe(column);
    return () => watch.disconnect();
  }, [stack, id, stays, more]);
  useLayoutEffect(() => () => setRoom(0, 0), []);
}

let room = 0;
function setRoom(end: number, next: number) {
  const { style } = document.documentElement;
  document.documentElement.toggleAttribute("data-notice-room", next > 0);
  if (end) style.setProperty("--notice-end", `${end}px`);
  if (next) style.setProperty("--notice-room", `${next}px`);
  if (!end) style.removeProperty(VARS[0]);
  if (!next) style.removeProperty(VARS[1]);
  const moved = next - room;
  room = next;
  // what is being read stays where it is: the browser sees to it (scroll anchoring), except where it cannot
  if (moved && window.scrollY > 0 && !globalThis.CSS?.supports?.("overflow-anchor", "auto")) window.scrollBy(0, moved);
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
