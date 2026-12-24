// Snowballs, and the snowman two of them make. A ball is rolled out of the snow on a card, grows while it is rolled,
// and when it is let go it flies, lands, rolls and rests, or bursts when it lands hard. A ball set down on another
// stays there. Lengths are pixels of the window. A ball at rest never stands before words or controls: `free` tells
// where there is room, and a ball without room rolls on to the nearest, or bursts.

import { drop, STEP, type Ledge } from "./ledge";
import { heap, isDeep, placeAt, stir, surfaceAt, type DeepLedge } from "./deep";
import type { Grains } from "./grains";
import { between, type Random } from "./random";

const FALL = 1500; // pixels a second, each second
export const LARGEST = 30;
const SMALLEST = 4;
/** It bursts when it lands faster than this, and breaks a snowman above HARD_THROW. */
const HARD_LANDING = 760;
const HARD_THROW = 900;
const TALLEST = 3; // balls on each other
/** How close balls on each other are, as a share of their radii. */
const SINKS = 0.86;
/** Room kept above a head: the snow below it still moves a little. */
const SPARE = 3;
/** A smaller ball on top is no head. */
const SMALLEST_HEAD = 6;
const REST_SECONDS = 4 * 3600;
/** Balls that stand in each other move apart this fast, in pixels a second. */
const PUSHED = 240;
/** A ball at rest looks around for words that appeared this often. */
const LOOK_SECONDS = 0.25;
/** So long it may roll on to find room. */
const ROLL_ON_SECONDS = 2;
/** Let go or landing slower than this to the side, it was put down and stays. */
const PUT_DOWN = 40;

export interface Ball {
  x: number;
  y: number;
  vx: number;
  vy: number;
  r: number;
  turn: number;
  /** soft marks: angle, distance and size, in radii */
  marks: readonly (readonly [number, number, number])[];
  seed: number;
  age: number;
  /** the card it lies on */
  on: DeepLedge | null;
  under: Ball | null;
  above: Ball | null;
  looked: number;
  /** seconds spent looking for room */
  homeless: number;
  /** room for a snowman's arms: left and right */
  arms: [boolean, boolean];
}

export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface World {
  ledges(): readonly Ledge[];
  /** Whether nothing to read or use is in `box`; what is inside `on` itself does not count. */
  free(box: Box, on: Ledge | null): boolean;
  area(): Box;
  grains: Grains;
  /** the most balls at once */
  most: number;
  /** whether a ball may stand on another */
  stack: boolean;
  random?: Random;
}

export interface Balls {
  readonly all: Ball[];
  readonly held: Ball | null;
  at(x: number, y: number): Ball | null;
  /** Takes the ball at (x, y), or makes one of the snow there; false when there is neither. */
  take(x: number, y: number): boolean;
  /** Lets the held ball go with the speed of the hand. */
  letGo(vx: number, vy: number): void;
  step(seconds: number, hand: { x: number; y: number }): void;
  /** The card moved. */
  moved(ledge: Ledge, dx: number, dy: number): void;
  /** The card is another one now (it changed its size), or gone (null). */
  replaced(ledge: Ledge, by: DeepLedge | null): void;
  /** Nothing moves from now on: what flies is gone, what has no room any more too. */
  settle(): void;
  clear(): void;
}

/** The snow at (x, y), a little generous. */
export function snowAt(ledges: readonly Ledge[], x: number, y: number): DeepLedge | null {
  for (const ledge of ledges) {
    const at = x - ledge.x;
    if (!isDeep(ledge) || at <= 0 || at >= ledge.w || ledge.heights[placeAt(ledge, at)]! <= 1.6) continue;
    if (y < ledge.y + drop(ledge, at) + 6 && y > surfaceAt(ledge, at) - 7) return ledge;
  }
  return null;
}

/** The lowest ball a ball stands on. */
export function footOf(ball: Ball): Ball {
  let foot = ball;
  while (foot.under) foot = foot.under;
  return foot;
}

function height(ball: Ball): number {
  let count = 1;
  for (let one = ball; one.under; one = one.under) count++;
  return count;
}

export const isHead = (ball: Ball) => ball.under !== null && ball.above === null && ball.r >= SMALLEST_HEAD;

export function createBalls(world: World): Balls {
  const { grains, random = Math.random } = world;
  const all: Ball[] = [];
  let held: Ball | null = null;
  const deepOnes = () => world.ledges().filter(isDeep);

  function lift(ball: Ball) {
    if (ball.under) ball.under.above = null;
    ball.under = null;
    ball.on = null;
  }

  function remove(ball: Ball) {
    lift(ball);
    if (ball.above) ball.above.under = null; // it falls
    ball.above = null;
    const at = all.indexOf(ball);
    if (at >= 0) all.splice(at, 1);
    if (held === ball) held = null;
  }

  function burst(ball: Ball, on: DeepLedge | null) {
    grains.puff(ball.x, ball.y, ball.r, ball.vx);
    // the snow of one that stood on another is thrown wide, it does not lift the one below
    if (on && !ball.under) {
      heap(on, ball.x - on.x, ball.r * ball.r * 1.7, Math.ceil(ball.r / STEP) + 3);
      stir(on);
    }
    remove(ball);
  }

  /** The ball takes up `share` of the snow it touches. */
  function gather(ball: Ball, share: number) {
    for (const ledge of deepOnes()) {
      const at = ball.x - ledge.x;
      if (at < -ball.r || at > ledge.w + ball.r) continue;
      const top = surfaceAt(ledge, Math.max(0, Math.min(ledge.w, at)));
      if (ball.y + ball.r < top - 2 || ball.y - ball.r > ledge.y + 12) continue;
      const wide = Math.ceil(ball.r / STEP) + 2;
      const middle = placeAt(ledge, at);
      for (let k = -wide; k <= wide; k++) {
        const i = middle + k;
        if (i < 0 || i >= ledge.heights.length || ball.r >= LARGEST) continue;
        const taken = ledge.heights[i]! * share * (1 - Math.abs(k) / (wide + 1));
        ledge.heights[i] = ledge.heights[i]! - taken;
        // rolled snow is firmer than fallen snow; a small ball grows quickly, to be worth holding
        const area = (taken * STEP * 0.62 * (ball.r < 9 ? 3 : 1)) / Math.PI;
        ball.r = Math.min(LARGEST, Math.sqrt(ball.r * ball.r + area));
      }
      stir(ledge);
    }
  }

  const boxOf = (ball: Ball, x: number, on: Ledge): Box => {
    const top = ball.y - ball.r;
    return { x: x - ball.r, y: top, w: ball.r * 2, h: Math.max(1, Math.min(ball.y + ball.r, on.y) - top) };
  };

  /** The nearest place to `ball` on its card where it has room, or null. */
  function roomNear(ball: Ball, on: DeepLedge): number | null {
    for (let away = 6; away <= 240; away += 6)
      for (const x of [ball.x + away, ball.x - away])
        if (x > on.x + 4 && x < on.x + on.w - 4 && world.free(boxOf(ball, x, on), on)) return x;
    return null;
  }

  /** What lies there stays clear of words, also of those that came later. False when the ball is gone. */
  function look(ball: Ball, seconds: number): boolean {
    ball.looked -= seconds;
    if (ball.looked > 0) return true;
    ball.looked = LOOK_SECONDS;
    const on = footOf(ball).on;
    if (!on) return true;
    if (world.free(boxOf(ball, ball.x, on), on)) {
      ball.homeless = 0;
      if (isHead(ball)) lookForArms(ball, on);
      return true;
    }
    // a head with a little less room than before is pressed smaller
    const pressed = ball.under ? fitsOn(ball, ball.under, on) : 0;
    if (pressed) {
      ball.r = pressed;
      return true;
    }
    ball.homeless += LOOK_SECONDS;
    const to = ball.under || ball.above || ball.homeless > ROLL_ON_SECONDS ? null : roomNear(ball, on);
    if (to === null) {
      burst(ball, on);
      return false;
    }
    ball.vx = Math.sign(to - ball.x) * Math.min(160, 60 + Math.abs(to - ball.x) * 2.4);
    return true;
  }

  function lookForArms(head: Ball, on: Ledge) {
    const { x, y, r } = head.under!;
    const box = (left: number): Box => ({ x: left, y: y - r * 1.2, w: r * 1.2, h: r * 1.2 });
    head.arms = [world.free(box(x - r * 2.05), on), world.free(box(x + r * 0.85), on)];
  }

  function follow(ball: Ball, seconds: number, hand: { x: number; y: number }) {
    const { x, y } = ball;
    const near = Math.min(1, seconds * 22);
    ball.x += (hand.x - x) * near;
    ball.y += (hand.y - y) * near;
    ball.turn += (ball.x - x) / ball.r;
    const way = Math.hypot(ball.x - x, ball.y - y);
    if (way > 0.3) gather(ball, Math.min(0.8, 0.12 + way * 0.05));
  }

  /** Balls on one card do not stand in each other: a rolling one pushes the other on, a snowman stays. */
  function keepApart(ball: Ball, on: DeepLedge, seconds: number) {
    for (const other of all) {
      if (other === ball || other.on !== on || (ball.above && !other.above)) continue;
      const way = Math.sign(ball.x - other.x) || (all.indexOf(ball) < all.indexOf(other) ? -1 : 1);
      // so far apart are the middles of two balls that touch on a level ground
      const within = 2 * Math.sqrt(ball.r * other.r) - Math.abs(ball.x - other.x);
      if (within <= 0) continue;
      ball.x += way * Math.min(within, PUSHED * seconds);
      const speed = (ball.vx - other.vx) * -way;
      if (speed <= 0) continue;
      const weight = ball.r ** 2 / (ball.r ** 2 + other.r ** 2);
      const passed = other.above ? 0 : speed * weight;
      other.vx -= way * passed;
      ball.vx = other.above ? way * speed * 0.2 : ball.vx + way * speed * (1 - weight);
    }
  }

  function lie(ball: Ball, on: DeepLedge, seconds: number) {
    const at = ball.x - on.x;
    ball.vx *= 1 - Math.min(1, seconds * (ball.homeless ? 0.4 : 2.2));
    const slope = on.heights[placeAt(on, at - 8)]! - on.heights[placeAt(on, at + 8)]!;
    // snow sticks: what lies still stays there, what rolls goes down the slope
    if (ball.vx) ball.vx += slope * 22 * seconds;
    if (Math.abs(ball.vx) < 5) ball.vx = 0;
    ball.x += ball.vx * seconds;
    ball.turn += (ball.vx * seconds) / ball.r;
    keepApart(ball, on, seconds);
    if (Math.abs(ball.vx) > 30) gather(ball, 0.05);
    const now = ball.x - on.x;
    if (now < 2 || now > on.w - 2) {
      ball.on = null; // over the end
      ball.vy = 20;
    } else ball.y = surfaceAt(on, now) - ball.r * 0.88;
    if (ball.age > REST_SECONDS) burst(ball, on);
  }

  /** The radius with which `ball` has room on top of `other`: its own, or pressed a little smaller; 0: none. */
  function fitsOn(ball: Ball, other: Ball, on: DeepLedge): number {
    for (const share of [1, 0.85, 0.72, 0.6, 0.5]) {
      const r = ball.r * share;
      const y = other.y - (other.r + r) * SINKS;
      if (
        r >= Math.min(ball.r, SMALLEST_HEAD) &&
        world.free({ x: other.x - r, y: y - r - SPARE, w: r * 2, h: r * 2 }, on)
      )
        return r;
    }
    return 0;
  }

  /** A flying ball meets another at rest. True when that ended its flight. */
  function meets(ball: Ball): boolean {
    for (const other of all) {
      if (other === ball || other === held || other.above || !(other.on || other.under)) continue;
      if (ball.y >= other.y || Math.hypot(other.x - ball.x, other.y - ball.y) >= (other.r + ball.r) * 0.92) continue;
      const on = footOf(other).on;
      if (Math.hypot(ball.vx, ball.vy) > HARD_THROW) {
        burst(ball, null);
        burst(other, on);
        return true;
      }
      const sits = Math.abs(other.x - ball.x) < other.r * 0.95 && ball.r < other.r * 1.25;
      const fits = world.stack && sits && on && height(other) < TALLEST ? fitsOn(ball, other, on) : 0;
      if (fits) {
        ball.r = fits;
        ball.under = other;
        other.above = ball;
        ball.vx = ball.vy = 0;
        ball.looked = 0;
        grains.puff(ball.x, ball.y + ball.r, 3);
        return true;
      }
      ball.vx += (ball.x - other.x || 1) * 7;
      ball.vy = -60;
      return false;
    }
    return false;
  }

  function fly(ball: Ball, seconds: number) {
    const area = world.area();
    const before = ball.y + ball.r;
    ball.vy += FALL * seconds;
    ball.vx *= 1 - 0.15 * seconds;
    ball.x += ball.vx * seconds;
    ball.y += ball.vy * seconds;
    ball.turn += ((ball.vx * seconds) / ball.r) * 0.6;
    const bottom = area.y + area.h;
    if (ball.y - ball.r > bottom || ball.x < area.x - 80 || ball.x > area.x + area.w + 80) {
      if (ball.y - ball.r > bottom) grains.puff(ball.x, bottom - 2, ball.r, ball.vx);
      remove(ball);
      return;
    }
    if (ball.vy <= 0 || meets(ball) || ball.vy <= 0) return;
    for (const ledge of deepOnes()) {
      const at = ball.x - ledge.x;
      if (at < 0 || at > ledge.w) continue;
      const top = surfaceAt(ledge, at);
      if (before > top + 8 + ball.vy * seconds || ball.y + ball.r < top) continue;
      if (Math.hypot(ball.vx * 0.55, ball.vy) > HARD_LANDING) burst(ball, ledge);
      else {
        ball.on = ledge;
        ball.y = top - ball.r * 0.88;
        if (ball.vy > 220) grains.puff(ball.x, top, 3 + ball.vy / 160, ball.vx);
        ball.vy = 0;
        ball.vx = Math.abs(ball.vx) < PUT_DOWN ? 0 : ball.vx * 0.8;
        ball.looked = ball.homeless = 0;
      }
      return;
    }
  }

  /** A ball let go while it touches the snow of a card lies there, also when the hand was a little too low. */
  function putDown(ball: Ball) {
    for (const ledge of deepOnes()) {
      const at = ball.x - ledge.x;
      if (at < 2 || at > ledge.w - 2 || ball.y > ledge.y + 6 || ball.y + ball.r < surfaceAt(ledge, at) - 1) continue;
      ball.on = ledge;
      ball.vy = 0;
      ball.vx = Math.abs(ball.vx) < PUT_DOWN ? 0 : ball.vx * 0.8;
      ball.looked = ball.homeless = 0;
      return;
    }
  }

  return {
    all,
    get held() {
      return held;
    },
    at(x, y) {
      for (let i = all.length; i--;) {
        const ball = all[i]!;
        if (!ball.above && Math.hypot(ball.x - x, ball.y - y) < ball.r + 7) return ball;
      }
      return null;
    },
    take(x, y) {
      let ball = this.at(x, y);
      if (ball) lift(ball);
      else {
        const ledge = world.most > 0 ? snowAt(world.ledges(), x, y) : null;
        if (!ledge) return false;
        // the oldest one makes room
        if (all.length >= world.most) burst(all[0]!, footOf(all[0]!).on);
        ball = {
          x,
          y: surfaceAt(ledge, x - ledge.x),
          vx: 0,
          vy: 0,
          r: SMALLEST,
          turn: 0,
          marks: Array.from(
            { length: 9 },
            () => [between(0, Math.PI * 2, random), Math.sqrt(random()) * 0.8, between(0.08, 0.2, random)] as const,
          ),
          seed: between(0, 9, random),
          age: 0,
          on: null,
          under: null,
          above: null,
          looked: 0,
          homeless: 0,
          arms: [true, true],
        };
        all.push(ball);
        gather(ball, 0.55);
      }
      ball.age = 0;
      held = ball;
      return true;
    },
    letGo(vx, vy) {
      if (!held) return;
      held.vx = Math.max(-1500, Math.min(1500, vx)) || 0;
      held.vy = Math.max(-1500, Math.min(1200, vy)) || 0;
      if (held.vy > -120) putDown(held);
      held = null;
    },
    step(seconds, hand) {
      for (const ball of [...all]) {
        if (!all.includes(ball)) continue; // burst by one before it
        ball.age += seconds;
        if (ball === held) follow(ball, seconds, hand);
        else if (ball.under) {
          const { under } = ball;
          ball.x += (under.x - ball.x) * Math.min(1, seconds * 10);
          ball.y = under.y - (under.r + ball.r) * SINKS;
          ball.turn *= 1 - Math.min(1, seconds * 6);
          look(ball, seconds);
        } else if (ball.on) {
          if (look(ball, seconds)) lie(ball, ball.on, seconds);
        } else fly(ball, seconds);
      }
    },
    moved(ledge, dx, dy) {
      for (const ball of all)
        if (ball !== held && footOf(ball).on === ledge) {
          ball.x += dx;
          ball.y += dy;
        }
    },
    replaced(ledge, by) {
      const theirs = all.filter((ball) => footOf(ball).on === ledge);
      for (const ball of theirs) {
        if (by) ball.x = by.x + ((ball.x - ledge.x) * by.w) / Math.max(1, ledge.w);
        ball.looked = 0;
      }
      if (by) {
        for (const ball of theirs) if (ball.on) ball.on = by;
      } else for (const ball of theirs) remove(ball);
    },
    settle() {
      held = null;
      for (const ball of [...all]) {
        const { on } = footOf(ball);
        if (!on || !world.free(boxOf(ball, ball.x, on), on)) remove(ball);
        else if (isHead(ball)) lookForArms(ball, on);
      }
    },
    clear() {
      held = null;
      all.length = 0;
    },
  };
}
