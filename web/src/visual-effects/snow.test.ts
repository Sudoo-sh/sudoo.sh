// @vitest-environment jsdom
// The physics of deep snow, brushing and snowballs, as functions of numbers: what lies there stays (or is accounted
// for), never where there is no room, never steeper than it stands, and never a number that is none.

import { describe, expect, it } from "vitest";
import { createBalls, isHead, snowAt, type Ball, type Balls, type Box, type World } from "./balls";
import { brush } from "./brush";
import {
  carry,
  deepen,
  depthAfter,
  gatherFalling,
  heap,
  lay,
  limitDeep,
  put,
  rise,
  slump,
  snowOn,
  STEEPEST,
  surfaceAt,
  type DeepLedge,
} from "./deep";
import { createGrains } from "./grains";
import { makeLedge, STEP } from "./ledge";
import { roomAbove } from "./quiet";
import { seeded } from "./random";

const HIGHEST = 34;
interface Card {
  w?: number;
  r?: number;
  y?: number;
  clear?: (x: number) => number;
  depth?: number;
}
function card({ w = 600, r = 12, y = 300, clear = () => 100, depth = 24 }: Card = {}): DeepLedge {
  const ledge = deepen(makeLedge(document.createElement("div"), 100, y, w, 120, r), 1.7);
  ledge.deep.clear = ledge.deep.clear.map((_, i) => clear(i * STEP));
  limitDeep(ledge, HIGHEST);
  rise(ledge, depth);
  lay(ledge, seeded(3));
  ledge.deep.known = true;
  return ledge;
}
const steepest = ({ heights }: DeepLedge) =>
  heights.reduce((most, height, i) => (i ? Math.max(most, Math.abs(height - heights[i - 1]!)) : 0), 0);
const allNumbers = (ledge: DeepLedge) =>
  [ledge.heights, ledge.room, ledge.deep.most].every((values) => values.every((v) => Number.isFinite(v) && v >= 0));
const withinRoom = (ledge: DeepLedge) => ledge.heights.every((height, i) => height <= ledge.deep.most[i]! + 1e-4);

describe("how deep it lies", () => {
  it("is thin at first, deep in the end, and no deeper after that", () => {
    expect(depthAfter(0, 5, 24, 25)).toBe(5);
    expect(depthAfter(12.5 * 60, 5, 24, 25)).toBeCloseTo(14.5);
    expect(depthAfter(25 * 60, 5, 24, 25)).toBe(24);
    expect(depthAfter(1e9, 5, 24, 25)).toBe(24);
  });

  it("follows the depth by itself, quickly enough for the shortest time a description may ask for", () => {
    const ledge = card({ depth: 5 });
    const before = snowOn(ledge);
    const pace = (35 / 60) * 1.3;
    for (let t = 0; t < 90; t += 0.2) {
      rise(ledge, depthAfter(t, 5, 34, 1));
      gatherFalling(ledge, 0.2, pace, seeded(Math.round(t * 5)));
    }
    expect(snowOn(ledge)).toBeGreaterThan(before * 4);
    expect(withinRoom(ledge)).toBe(true);
  });

  it("makes hills, and less towards the corners", () => {
    const { heights } = card();
    const middle = heights.slice(40, -40);
    expect(Math.max(...middle) - Math.min(...middle)).toBeGreaterThan(5);
    expect(heights[0]).toBeLessThan(1);
    expect(heights.at(-1)).toBeLessThan(1);
  });
});

describe("room above the edge", () => {
  const edge = { x: 100, y: 300, w: 600 };
  it("reaches up to words, controls and the card above, wherever they are over the edge", () => {
    const free = roomAbove(edge, [{ x: 220, y: 270, w: 60, h: 20 }], STEP, 201, 34);
    expect(free[50]).toBe(7); // 300 - 290, less the room kept around words
    expect(free[10]).toBe(34);
    expect(free[100]).toBe(34);
  });

  it("is not taken by what is beside, below or far above", () => {
    const others = [
      { x: 0, y: 270, w: 60, h: 20 },
      { x: 220, y: 305, w: 60, h: 20 },
      { x: 220, y: 100, w: 60, h: 20 },
    ];
    expect([...roomAbove(edge, others, STEP, 201, 34)].every((room) => room === 34)).toBe(true);
  });

  it("is never exceeded, whatever comes down, and slopes down beside a blocked place", () => {
    const ledge = card({ clear: (x) => (x > 200 && x < 300 ? 0 : x > 400 ? 9 : 100) });
    const random = seeded(8);
    for (let i = 0; i < 4000; i++) {
      heap(ledge, random() * ledge.w, 60, 1 + Math.floor(random() * 8));
      slump(ledge);
      if (i % 10 === 0) gatherFalling(ledge, 0.2, 0.1, random);
    }
    expect(withinRoom(ledge)).toBe(true);
    for (let x = 204; x < 300; x += STEP) expect(ledge.heights[x / STEP]).toBe(0);
    for (let x = 405; x < 600; x += STEP) expect(ledge.heights[x / STEP]).toBeLessThanOrEqual(9);
    expect(ledge.heights[Math.round(210 / STEP) - 6]).toBeLessThanOrEqual(STEEPEST * 7);
  });

  it("takes the snow away when words come to where it lies", () => {
    const ledge = card();
    ledge.deep.clear.fill(0, 60, 80);
    limitDeep(ledge, HIGHEST);
    expect(Math.max(...ledge.heights.slice(60, 80))).toBe(0);
    expect(ledge.heights[120]).toBeGreaterThan(5);
  });
});

describe("snow that slides", () => {
  it("comes to rest no steeper than it stands, and none is lost on the way", () => {
    const ledge = card({ depth: 0 });
    heap(ledge, 300, 900, 2);
    const before = snowOn(ledge);
    expect(before).toBeGreaterThan(300);
    expect(steepest(ledge)).toBeGreaterThan(STEEPEST * 2);
    for (let i = 0; i < 600; i++) slump(ledge);
    expect(steepest(ledge)).toBeLessThan(STEEPEST * 1.05);
    expect(snowOn(ledge)).toBeCloseTo(before, 0);
  });

  it("goes over the ends, and what went is told", () => {
    const ledge = card({ depth: 0 });
    heap(ledge, 6, 600, 3);
    const before = snowOn(ledge);
    let gone = 0;
    const sides = new Set<number>();
    for (let i = 0; i < 400; i++)
      slump(ledge, (side, much) => {
        sides.add(side);
        gone += much;
      });
    expect([...sides]).toEqual([-1]);
    expect(gone).toBeGreaterThan(20);
    expect(snowOn(ledge) + gone).toBeCloseTo(before, 0);
  });

  it("gives back what finds no room", () => {
    const ledge = card({ depth: 0, clear: () => 4 });
    expect(put(ledge, 100, 10)).toBeCloseTo(6);
    expect(put(ledge, -1, 10)).toBe(10);
    expect(heap(ledge, 500, 300, 2)).toBeCloseTo(300 - 5 * STEP * 4, 0);
  });
});

describe("a card without a size", () => {
  it.each([
    [0, 0],
    [0, 12],
    [1, 0],
    [2, 40],
    [7, 3],
  ])("of width %d and corners of %d never makes a number that is none", (w, r) => {
    const ledge = card({ w, r });
    const grains = createGrains(200, seeded(1));
    const balls = createBalls(world([ledge], { grains }));
    for (let i = 0; i < 60; i++) {
      heap(ledge, 0, 20, 3);
      slump(ledge);
      gatherFalling(ledge, 0.2, 0.1, seeded(i));
      brush([ledge], grains, { x: 80, y: 296 }, { x: 130, y: 298 }, 0.016, seeded(i));
      balls.take(100 + w / 2, 298);
      balls.letGo(20, 0);
      balls.step(0.016, { x: 100, y: 298 });
    }
    expect(allNumbers(ledge)).toBe(true);
    expect(balls.all.every((ball) => Number.isFinite(ball.x + ball.y + ball.r + ball.vx + ball.turn))).toBe(true);
  });

  it("carries its snow over when it gets a size, and back", () => {
    const wide = card({ w: 900 });
    const narrow = deepen(makeLedge(wide.el, 100, 300, 450, 120, 12), 9);
    carry(wide, narrow);
    expect(snowOn(narrow) / snowOn(wide)).toBeCloseTo(0.5, 1);
    const none = deepen(makeLedge(wide.el, 100, 300, 0, 0, 12), 9);
    carry(narrow, none);
    carry(none, wide);
    expect(allNumbers(wide)).toBe(true);
  });
});

describe("brushing", () => {
  const sweep = (ledge: DeepLedge, seconds: number, grains = createGrains(700, seeded(2))) => {
    for (let x = 200; x < 440; x += 24)
      brush([ledge], grains, { x, y: 296 }, { x: x + 24, y: 296 }, seconds, seeded(x));
    return grains;
  };

  it("clears the way and piles the snow up ahead of it", () => {
    const ledge = card();
    const before = Float32Array.from(ledge.heights);
    const grains = sweep(ledge, 0.03);
    const cleared = Math.round(200 / STEP);
    expect(ledge.heights[cleared]).toBeLessThan(before[cleared]! * 0.6);
    const ahead = ledge.heights.slice(115, 130).reduce((a, b) => a + b, 0);
    expect(ahead).toBeGreaterThan(before.slice(115, 130).reduce((a, b) => a + b, 0));
    expect(grains.all.length).toBeGreaterThan(5);
    expect(withinRoom(ledge)).toBe(true);
  });

  it("throws up only a part: most of the snow is still on the card", () => {
    const ledge = card();
    const before = snowOn(ledge);
    sweep(ledge, 0.03);
    expect(snowOn(ledge)).toBeLessThan(before);
    expect(snowOn(ledge)).toBeGreaterThan(before * 0.6);
  });

  it("does nothing above the snow, below the edge, without a way or without time", () => {
    const ledge = card();
    const before = snowOn(ledge);
    const grains = createGrains(700);
    brush([ledge], grains, { x: 200, y: 240 }, { x: 300, y: 240 }, 0.016);
    brush([ledge], grains, { x: 200, y: 330 }, { x: 300, y: 330 }, 0.016);
    brush([ledge], grains, { x: 200, y: 296 }, { x: 200, y: 296 }, 0.016);
    brush([ledge], grains, { x: 200, y: 296 }, { x: 300, y: 296 }, 0);
    expect(snowOn(ledge)).toBe(before);
    expect(grains.all).toHaveLength(0);
  });
});

describe("loose snow", () => {
  it("is never more than its limit, and is gone soon", () => {
    const grains = createGrains(50, seeded(4));
    for (let i = 0; i < 20; i++) grains.puff(300, 100, 20);
    expect(grains.all).toHaveLength(50);
    for (let i = 0; i < 300; i++) grains.step(0.016, [], 800);
    expect(grains.all).toHaveLength(0);
  });

  it("lies down on the card below", () => {
    const ledge = card({ depth: 5 });
    const before = snowOn(ledge);
    const grains = createGrains(700, seeded(4));
    grains.puff(400, 200, 12);
    for (let i = 0; i < 200; i++) grains.step(0.016, [ledge], 800);
    expect(snowOn(ledge)).toBeGreaterThan(before);
  });
});

// ---------------------------------------------------------------- snowballs

function world(ledges: DeepLedge[], over: Partial<World> = {}): World {
  return {
    ledges: () => ledges,
    free: () => true,
    area: () => ({ x: 0, y: 0, w: 1200, h: 800 }),
    grains: createGrains(700, seeded(5)),
    most: 14,
    stack: true,
    random: seeded(6),
    ...over,
  };
}
const overlaps = (a: Box, b: Box) => a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
function pass(balls: Balls, seconds: number, hand = { x: 0, y: 0 }) {
  for (let t = 0; t < seconds; t += 0.016) balls.step(0.016, hand);
}
/** Rolls a ball from `x0` to `x1` along the snow and lets it go at (x1, y). */
function roll(balls: Balls, ledge: DeepLedge, x0: number, x1: number, y = 288) {
  expect(balls.take(x0, surfaceAt(ledge, x0 - ledge.x))).toBe(true);
  for (let i = 0; i <= 40; i++) balls.step(0.016, { x: x0 + ((x1 - x0) * i) / 40, y: 292 });
  pass(balls, 0.5, { x: x1, y });
  const ball = balls.held!;
  balls.letGo(0, 0);
  return ball;
}

describe("a snowball", () => {
  it("is made only of snow, grows while it is rolled, and takes that snow from the card", () => {
    const ledge = card();
    const balls = createBalls(world([ledge]));
    expect(snowAt([ledge], 400, 200)).toBeNull();
    expect(balls.take(400, 200)).toBe(false);
    const before = snowOn(ledge);
    const ball = roll(balls, ledge, 250, 500);
    expect(ball.r).toBeGreaterThan(15);
    expect(ball.r).toBeLessThanOrEqual(30);
    expect(snowOn(ledge)).toBeLessThan(before);
    // not more snow than there was, within the little a small ball is helped with
    expect(Math.PI * ball.r ** 2).toBeLessThan((before - snowOn(ledge)) * 1.2);
  });

  it("comes to rest where it is put down, and follows its card", () => {
    const ledge = card();
    const balls = createBalls(world([ledge]));
    const ball = roll(balls, ledge, 250, 500);
    pass(balls, 2);
    expect(ball.on).toBe(ledge);
    const { x, y } = ball;
    ledge.x += 40;
    ledge.y -= 25;
    balls.moved(ledge, 40, -25);
    expect([ball.x - x, ball.y - y]).toEqual([40, -25]);
  });

  it("stays where it is put down also beside a heap, and rolls down a slope when it has a swing", () => {
    const rest = (vx: number, snow = 700) => {
      const ledge = card({ depth: 5 });
      heap(ledge, 200, snow, 14);
      const balls = createBalls(world([ledge]));
      balls.take(200, surfaceAt(ledge, 100));
      Object.assign(balls.held!, { x: 316, y: 272, r: 20 });
      const ball = balls.held!;
      balls.letGo(vx, 0);
      pass(balls, 3);
      return ball.x;
    };
    expect(rest(0)).toBeCloseTo(316);
    expect(rest(15)).toBeCloseTo(316);
    expect(rest(80)).toBeGreaterThan(rest(80, 0) + 3);
  });

  it("bursts when it lands hard, and its snow lies there", () => {
    const ledge = card({ depth: 5, y: 700 });
    const high = card({ y: 100 });
    const balls = createBalls(world([ledge, high]));
    roll(balls, high, 250, 500, 60);
    const ball = balls.all[0]!;
    balls.take(ball.x, ball.y);
    pass(balls, 0.3, { x: 400, y: 200 });
    const before = snowOn(ledge);
    balls.letGo(0, 1200);
    pass(balls, 1);
    expect(balls.all).toHaveLength(0);
    expect(snowOn(ledge)).toBeGreaterThan(before);
  });

  it("is gone below the page and beside it", () => {
    const ledge = card();
    const balls = createBalls(world([ledge]));
    roll(balls, ledge, 250, 500);
    const ball = balls.all[0]!;
    balls.take(ball.x, ball.y);
    pass(balls, 0.4, { x: 900, y: 300 });
    balls.letGo(1400, 0);
    pass(balls, 3);
    expect(balls.all).toHaveLength(0);
  });

  it("goes with its card, and keeps its place when the card changes its size", () => {
    const ledge = card();
    const balls = createBalls(world([ledge]));
    const ball = roll(balls, ledge, 250, 400);
    pass(balls, 1);
    const share = (ball.x - ledge.x) / ledge.w;
    const next = deepen(makeLedge(ledge.el, 0, 300, 300, 120, 12), 1);
    carry(ledge, next);
    balls.replaced(ledge, next);
    expect(ball.on).toBe(next);
    expect(ball.x / 300).toBeCloseTo(share);
    balls.replaced(next, null);
    expect(balls.all).toHaveLength(0);
  });

  /** Whether two balls on one card do not stand in each other. */
  const apart = (a: Ball, b: Ball) => Math.abs(a.x - b.x) >= 2 * Math.sqrt(a.r * b.r) * 0.9;

  it("never comes to rest inside another: a rolling ball stops there, or pushes it on", () => {
    for (const speed of [120, 300, 600]) {
      const ledge = card({ depth: 5, w: 900 });
      const balls = createBalls(world([ledge]));
      const [other, ball] = [500, 300].map((x) => {
        balls.take(x, surfaceAt(ledge, x - ledge.x));
        Object.assign(balls.held!, { x, y: 272, r: 26 });
        const one = balls.held!;
        balls.letGo(0, 0);
        return one;
      }) as [Ball, Ball];
      const { x } = other;
      ball.vx = speed;
      for (let t = 0; t < 4; t += 0.016) {
        balls.step(0.016, { x: 0, y: 0 });
        expect(ball.x).toBeLessThan(other.x); // it does not pass through
      }
      expect(apart(ball, other)).toBe(true);
      if (speed > 300) expect(other.x).toBeGreaterThan(x + 5);
    }
  });

  it("moves aside when it is let go inside another", () => {
    const ledge = card({ depth: 5 });
    const balls = createBalls(world([ledge], { stack: false }));
    for (const [from, x] of [
      [250, 400],
      [600, 410],
    ] as const) {
      balls.take(from, surfaceAt(ledge, from - ledge.x));
      Object.assign(balls.held!, { x, y: 272, r: 26 });
      balls.letGo(0, 0);
    }
    expect(balls.all).toHaveLength(2);
    pass(balls, 3);
    expect(apart(balls.all[0]!, balls.all[1]!)).toBe(true);
  });

  it("makes room for a new one when there are enough; with none allowed there is none", () => {
    const ledge = card({ w: 1000 });
    const balls = createBalls(world([ledge], { most: 3 }));
    for (let i = 0; i < 6; i++) {
      balls.take(200 + i * 120, surfaceAt(ledge, 100 + i * 120));
      balls.letGo(0, 0);
      pass(balls, 0.3);
      expect(balls.all.length).toBeLessThanOrEqual(3);
    }
    expect(createBalls(world([ledge], { most: 0 })).take(500, surfaceAt(ledge, 400))).toBe(false);
  });
});

describe("a ball before words", () => {
  const words: Box = { x: 440, y: 240, w: 120, h: 50 };
  const free = (box: Box) => !overlaps(box, words);

  it("rolls on to where there is room", () => {
    const ledge = card();
    const balls = createBalls(world([ledge], { free }));
    const ball = roll(balls, ledge, 250, 450);
    pass(balls, 6);
    expect(balls.all).toEqual([ball]);
    expect(free({ x: ball.x - ball.r, y: ball.y - ball.r, w: ball.r * 2, h: ball.r })).toBe(true);
  });

  it("bursts when there is none", () => {
    const ledge = card();
    const balls = createBalls(world([ledge], { free: () => false }));
    roll(balls, ledge, 250, 450);
    pass(balls, 1);
    expect(balls.all).toHaveLength(0);
  });

  it("is gone at once when nothing moves any more", () => {
    const ledge = card();
    let room = true;
    const balls = createBalls(world([ledge], { free: () => room }));
    roll(balls, ledge, 250, 450);
    pass(balls, 2);
    balls.settle();
    expect(balls.all).toHaveLength(1);
    room = false;
    balls.settle();
    expect(balls.all).toHaveLength(0);
  });
});

describe("a snowman", () => {
  function build(over: Partial<World> = {}) {
    const ledge = card();
    const balls = createBalls(world([ledge], over));
    const body = roll(balls, ledge, 250, 420);
    pass(balls, 3);
    expect(balls.take(620, surfaceAt(ledge, 520))).toBe(true);
    for (let i = 0; i <= 30; i++) balls.step(0.016, { x: 620 - i * 2, y: 292 });
    const head = balls.held!;
    pass(balls, 0.6, { x: body.x, y: body.y - body.r - head.r - 14 });
    balls.letGo(0, 0);
    pass(balls, 1);
    return { ledge, balls, body, head };
  }

  it("is one ball put on another, and stays together", () => {
    const { ledge, balls, body, head } = build();
    expect(head.under).toBe(body);
    expect(isHead(head)).toBe(true);
    expect(isHead(body)).toBe(false);
    expect(head.x).toBeCloseTo(body.x, 0);
    balls.moved(ledge, 10, 10);
    pass(balls, 5);
    expect(head.under).toBe(body);
  });

  it("is not made where the effect does not allow it", () => {
    expect(build({ stack: false }).head.under).toBeNull();
  });

  it("has a smaller head where there is little room above it, and none where there is less", () => {
    const whole = build().head.r;
    // words above, but only over the body: the ball comes in from the side
    const { head, body } = build({ free: (box) => !overlaps(box, { x: 380, y: 0, w: 80, h: 236 }) });
    expect(head.under).toBe(body);
    expect(head.r).toBeLessThan(whole);
    expect(head.y - head.r).toBeGreaterThanOrEqual(236);
    expect(build({ free: (box) => !overlaps(box, { x: 380, y: 0, w: 80, h: 250 }) }).head.under).toBeNull();
  });

  it("gets a smaller head when its room shrinks a little, and loses it when there is none", () => {
    let words = 226;
    const { ledge, balls, body, head } = build({ free: (box) => !overlaps(box, { x: 380, y: 0, w: 80, h: words }) });
    const { r } = head;
    words = Math.ceil(head.y - head.r) + 2;
    pass(balls, 1);
    expect(head.under).toBe(body);
    expect(head.r).toBeLessThan(r);
    expect(head.y - head.r).toBeGreaterThanOrEqual(words);
    const under = surfaceAt(ledge, body.x - ledge.x);
    words = body.y - body.r - 2;
    pass(balls, 1);
    expect(balls.all).toEqual([body]);
    // the snow of the head does not lift the body
    expect(surfaceAt(ledge, body.x - ledge.x)).toBeCloseTo(under, 0);
  });

  it("keeps its arms to itself where words are beside it", () => {
    const { head } = build({ free: (box) => !overlaps(box, { x: 0, y: 0, w: 385, h: 400 }) });
    expect(head.under).not.toBeNull();
    expect(head.arms).toEqual([false, true]);
  });

  it("stays where it is when a ball rolls against it", () => {
    const { ledge, balls, body, head } = build();
    const { x } = body;
    balls.take(560, surfaceAt(ledge, 460));
    Object.assign(balls.held!, { x: 560, y: 278, r: 20 });
    const ball = balls.held!;
    balls.letGo(0, 0);
    ball.vx = -400;
    pass(balls, 3);
    expect(Math.abs(body.x - x)).toBeLessThan(3);
    expect(head.under).toBe(body);
    expect(ball.x - body.x).toBeGreaterThan(2 * Math.sqrt(ball.r * body.r) * 0.9);
  });

  it("falls apart when its body is taken away", () => {
    const { balls, body, head } = build();
    expect(balls.at(body.x, body.y + body.r * 0.5)).not.toBe(body); // it is held at its head
    balls.take(head.x, head.y);
    expect(body.above).toBeNull();
    expect(head.under).toBeNull();
  });
});
