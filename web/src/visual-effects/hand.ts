// The pointer that plays with the snow. It follows the page's pointer without being in its way:
//
// - The mouse is only listened to (passive); a press is the snow's when there is snow or a ball under it and nothing
//   else wants it (touchable.ts). The page still sees that press, so a menu that is open closes; only selecting text,
//   dragging and the click at the end are held back while a ball is in the hand.
// - A finger scrolls the page as always. It takes a ball it is put on, or rolls one when it goes sideways through the
//   snow. Holding back the scroll needs one listener that is not passive ("touchmove"): browsers decide when the
//   finger comes down whether they must ask the page, so it cannot be added later. It is there only on touch devices,
//   on the page's own part, and only while snow or a ball shows (`watch`); it decides on the finger's first move and
//   then lets go, so the rest of a scroll does not wait for it.

import type { Point } from "./brush";
import { touchable } from "./touchable";

const FAR = -1e5;
/** Standing still this long before letting go: it is put down, not thrown. */
const STILL_MS = 90;

export interface HandOptions {
  root: HTMLElement;
  /** What is at this place of the window for a hand to take, if anything. */
  offers(x: number, y: number): "ball" | "snow" | null;
  take(x: number, y: number): boolean;
  letGo(vx: number, vy: number): void;
}

export interface Hand extends Point {
  /** pixels a second */
  vx: number;
  vy: number;
  readonly holds: boolean;
  /** Where a brushing pointer was at the last call and is now; null when it did not move, or is no brush. */
  stroke(): { from: Point; to: Point } | null;
  /** The hand's own speed fades; shows what can be taken by the pointer's shape. */
  step(seconds: number): void;
  /** Whether a finger could take something now: anything is in the window. */
  watch(on: boolean): void;
  /** Lets go of everything, and forgets where the pointer was. */
  rest(): void;
  destroy(): void;
}

export function createHand({ root, offers, take, letGo }: HandOptions): Hand {
  let holds: "mouse" | "finger" | null = null;
  let pointer = -1;
  let movedAt = 0;
  let brushing = false;
  let from: Point | null = null;
  let looked = true;
  let watching = false;
  let finger: { id: number; x: number; y: number; offer: "ball" | "snow" } | null = null;
  const touch = navigator.maxTouchPoints > 0;
  const cursor = root.style.cursor;

  const show = (shape: string) => {
    if (root.style.cursor !== (shape || cursor)) root.style.cursor = shape || cursor;
  };
  const stop = (event: Event) => {
    event.preventDefault();
    event.stopPropagation();
  };
  const prevent = (event: Event) => event.preventDefault();

  function goTo(x: number, y: number, at: number) {
    const seconds = Math.max(0.004, Math.min(0.08, (at - movedAt) / 1000));
    if (hand.x !== FAR) {
      hand.vx += ((x - hand.x) / seconds - hand.vx) * 0.5;
      hand.vy += ((y - hand.y) / seconds - hand.vy) * 0.5;
    }
    movedAt = at;
    hand.x = x;
    hand.y = y;
    looked = false;
  }

  function hold(by: "mouse" | "finger") {
    holds = by;
    hand.vx = hand.vy = 0;
    from = null;
    document.addEventListener("selectstart", prevent, true);
    document.addEventListener("dragstart", prevent, true);
    if (by === "mouse") show("grabbing");
  }

  function open(thrown: boolean) {
    finger = null;
    if (!holds) return;
    if (holds === "mouse") {
      // the click that ends it is no click on the page
      window.addEventListener("click", stop, { capture: true, once: true });
      window.setTimeout(() => window.removeEventListener("click", stop, { capture: true }), 0);
      if (root.hasPointerCapture?.(pointer)) root.releasePointerCapture(pointer);
    }
    holds = null;
    document.removeEventListener("selectstart", prevent, true);
    document.removeEventListener("dragstart", prevent, true);
    show("");
    const slow = !thrown || performance.now() - movedAt > STILL_MS;
    letGo(slow ? 0 : hand.vx, slow ? 0 : hand.vy);
  }

  // ---------------------------------------------------------------- the mouse

  const onDown = (event: PointerEvent) => {
    if (event.pointerType !== "mouse" || event.button !== 0 || holds) return;
    if (event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
    const { clientX: x, clientY: y } = event;
    if (!offers(x, y) || !touchable(event.target, root, x, y) || !take(x, y)) return;
    goTo(x, y, performance.now());
    hold("mouse");
    pointer = event.pointerId;
    try {
      root.setPointerCapture(pointer); // it is let go outside the window too
    } catch {
      /* the pointer is gone already */
    }
  };
  const onMove = (event: PointerEvent) => {
    if (event.pointerType !== "mouse") return;
    if (holds === "mouse" && !(event.buttons & 1)) open(false);
    from ??= hand.x === FAR ? null : { x: hand.x, y: hand.y };
    goTo(event.clientX, event.clientY, performance.now());
    brushing = !holds && event.buttons === 0; // while text is selected or something is dragged it is no brush
  };
  const onUp = (event: PointerEvent) => {
    if (holds === "mouse" && event.pointerId === pointer) open(event.type === "pointerup");
  };
  const onMenu = () => (holds === "mouse" ? open(false) : (finger = null));
  const onBlur = () => open(false);
  const onLeave = () => {
    if (holds) return;
    hand.x = hand.y = FAR;
    hand.vx = hand.vy = 0;
    from = null;
  };

  // ---------------------------------------------------------------- a finger

  const same = (touches: TouchList) => [...touches].find((one) => one.identifier === finger?.id);
  const onTouch = (event: TouchEvent) => {
    if (event.touches.length !== 1) return open(false);
    const { identifier: id, clientX: x, clientY: y } = event.touches[0]!;
    const offer = offers(x, y);
    // not the event's target: phones give a finger the nearest link, also when it is some pixels beside it. A tap
    // still goes to that link; only a finger that moves takes the snow
    finger = offer && touchable(document.elementFromPoint(x, y), root, x, y) ? { id, x, y, offer } : null;
  };
  const onTouchMove = (event: TouchEvent) => {
    const one = finger && same(event.touches);
    if (!finger || !one) return;
    if (!holds) {
      const across = Math.abs(one.clientX - finger.x);
      const along = Math.abs(one.clientY - finger.y);
      if (across + along < 1) return;
      const wants = finger.offer === "ball" || across > along * 1.2;
      if (!event.cancelable || !wants || !take(finger.x, finger.y)) return void (finger = null);
      hand.x = finger.x;
      hand.y = finger.y;
      hold("finger");
    }
    if (event.cancelable) event.preventDefault();
    goTo(one.clientX, one.clientY, performance.now());
  };
  const onTouchEnd = (event: TouchEvent) => {
    if (finger && same(event.changedTouches)) open(event.type === "touchend");
    if (!holds) onLeave();
  };

  const passive = { passive: true, capture: true };
  const blocking = { passive: false, capture: true };
  window.addEventListener("pointerdown", onDown, passive);
  window.addEventListener("pointermove", onMove, passive);
  window.addEventListener("pointerup", onUp, passive);
  window.addEventListener("pointercancel", onUp, passive);
  window.addEventListener("contextmenu", onMenu, passive);
  window.addEventListener("blur", onBlur);
  document.documentElement.addEventListener("pointerleave", onLeave);

  function watch(on: boolean) {
    if (!touch || on === watching || (!on && holds)) return;
    watching = on;
    const change = on ? "addEventListener" : "removeEventListener";
    root[change]("touchstart", onTouch as EventListener, passive);
    root[change]("touchmove", onTouchMove as EventListener, blocking);
    root[change]("touchend", onTouchEnd as EventListener, passive);
    root[change]("touchcancel", onTouchEnd as EventListener, passive);
  }

  const hand: Hand = {
    x: FAR,
    y: FAR,
    vx: 0,
    vy: 0,
    get holds() {
      return holds !== null;
    },
    stroke() {
      const start = from;
      from = null;
      return start && brushing ? { from: start, to: { x: hand.x, y: hand.y } } : null;
    },
    step(seconds) {
      if (!holds) {
        const less = 1 - Math.min(1, seconds * 7);
        hand.vx *= less;
        hand.vy *= less;
      }
      if (looked || holds) return;
      looked = true;
      const { x, y } = hand;
      const can = x !== FAR && offers(x, y) && touchable(document.elementFromPoint(x, y), root, x, y);
      show(can ? "grab" : "");
    },
    watch,
    rest() {
      open(false);
      onLeave();
      show("");
    },
    destroy() {
      hand.rest();
      holds = null;
      watch(false);
      window.removeEventListener("pointerdown", onDown, passive);
      window.removeEventListener("pointermove", onMove, passive);
      window.removeEventListener("pointerup", onUp, passive);
      window.removeEventListener("pointercancel", onUp, passive);
      window.removeEventListener("contextmenu", onMenu, passive);
      window.removeEventListener("blur", onBlur);
      document.documentElement.removeEventListener("pointerleave", onLeave);
    },
  };
  return hand;
}
