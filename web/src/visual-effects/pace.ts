// Whether the browser keeps up: how many frames a second the page really gets while an effect moves, which is more than
// the time the effect itself takes to draw.
//
// Frames are counted over WINDOW_MS. Two slow counts one after the other, and the effect takes one step down. The next
// count says whether that helped. If not, the page is slow for another reason: the step is taken back, and nothing is
// tried for REST_MS. A count is thrown away when something else held the page up meanwhile (`disturb`).

const WINDOW_MS = 5000;
const SLOW_COUNTS = 2;
/** A step stays when there are at least this many times the frames after it. */
const HELPED = 1.15;
const REST_MS = 5 * 60_000;
/** A longer gap between two frames is no slow drawing: the computer slept, or the browser held the page. */
const GAP_MS = 1000;
/** A screen that shows exactly the fewest frames gives a hair less now and then. */
const HAIR = 0.5;

export interface Step {
  /** It helped: it stays. */
  keep(): void;
  /** It did not: as before. */
  undo(): void;
}

export interface Pace {
  /** A frame was drawn at `now`. */
  frame(now: number): void;
  /** Something else keeps the browser busy: the count begins again. */
  disturb(): void;
  /** The effect changed for another reason: a step being tried stays, and the counting begins again. */
  forget(): void;
}

/** @param fewest frames a second below which `step` is asked for one step down (null: there is none to compare). */
export function createPace(fewest: number, step: () => Step | null): Pace {
  let begun = 0;
  let last = 0;
  let count = -1; // no frame yet
  let slow: number[] = [];
  let tried: { before: number; step: Step } | null = null;
  let restsUntil = 0;

  function counted(rate: number, now: number) {
    if (tried) {
      const { before, step: one } = tried;
      tried = null;
      if (rate >= before * HELPED) one.keep();
      else {
        one.undo();
        restsUntil = now + REST_MS;
      }
      return;
    }
    if (now < restsUntil || rate >= fewest - HAIR) {
      slow = [];
      return;
    }
    slow.push(rate);
    if (slow.length < SLOW_COUNTS) return;
    slow = [];
    const one = step();
    if (one) tried = { before: rate, step: one };
  }

  return {
    frame(now) {
      if (count < 0 || now - last > GAP_MS) {
        begun = last = now;
        count = 0;
        return;
      }
      last = now;
      count++;
      if (now - begun < WINDOW_MS) return;
      const rate = (count * 1000) / (now - begun);
      begun = now;
      count = 0;
      counted(rate, now);
    },
    disturb() {
      count = -1;
    },
    forget() {
      count = -1;
      slow = [];
      tried?.step.keep();
      tried = null;
    },
  };
}
