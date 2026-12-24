// Deep snow and the play with it, for the engine: it keeps the snow on the cards, the balls, the loose snow and the
// hand together. An effect without settle.deep has none of this (engine.ts makes it only then).

import { createBalls, isHead, snowAt, type Balls } from "./balls";
import { brush } from "./brush";
import { carry, deepen, depthAfter, gatherFalling, heap, isDeep, lay, limitDeep, rise, slump, surfaceAt } from "./deep";
import { createGrains } from "./grains";
import { createHand, type Hand } from "./hand";
import { drop, STEP, type Ledge } from "./ledge";
import { createPictures } from "./pictures";
import { roomAbove, type QuietMap } from "./quiet";
import { drawGrains, drawSnowman, type Scene } from "./snow-drawing";
import type { Limits, Play, Settle } from "./types";

/** Snow at rest is looked at this often, in seconds. */
const QUIET_STEP = 0.2;
/** The layer hangs over the edge up to here; words that begin above it keep it back. */
const HANGS = 8;
const LIMITS = { snow: 34, balls: 14, grains: 700 };
/** How far from the pointer falling things are stirred, in pixels. */
const STIRS = 90;

/** How long it has snowed in this visit, so that a new page or a reload does not begin with a bare card. */
export interface Snowed {
  get(): number;
  set(seconds: number): void;
}

export interface SnowOptions {
  root: HTMLElement;
  look: Settle & { deep: { height: number; minutes: number } };
  /** the layer's height at first, in pixels */
  first: number;
  /** 1: as its author made it */
  strength: number;
  play: Play;
  limits: Limits;
  view: () => { x: number; y: number; w: number; h: number };
  ledges: () => readonly Ledge[];
  quiet: () => QuietMap | null;
  snowed?: Snowed;
}

export type Snow = ReturnType<typeof createSnow>;

export function createSnow(options: SnowOptions) {
  const { look, first, strength, limits, root, ledges, quiet, view } = options;
  const deepest = Math.min(limits.snow ?? LIMITS.snow, Math.max(look.deep.height * strength, first));
  const pace = ((Math.max(deepest, first) - first) / (look.deep.minutes * 60)) * 1.3;
  /** heaps may be somewhat higher than what falls by itself */
  const highest = Math.min(limits.snow ?? LIMITS.snow, deepest * 1.42);
  const grains = createGrains(limits.grains ?? LIMITS.grains);
  const balls: Balls = createBalls({
    ledges,
    grains,
    free: (box, on) => quiet()?.free(box, on?.el ?? null) ?? false,
    area: view,
    most: limits.balls ?? LIMITS.balls,
    stack: options.play.snowman === true,
  });
  const pictures = createPictures();
  let hand: Hand | null = null;
  let seconds = options.snowed?.get() ?? 0;
  let keptAt = seconds;
  let since = 0;
  let made = 0;
  let playedAt = -Infinity;
  const deepOnes = () => ledges().filter(isDeep);
  const depth = () => depthAfter(seconds, first, deepest, look.deep.minutes);

  const keep = () => {
    if (seconds !== keptAt) options.snowed?.set((keptAt = seconds));
  };
  const inView = (x: number, y: number) => {
    const { x: left, y: top, w, h } = view();
    return x >= left && x < left + w && y >= top && y < top + h;
  };

  function setPlaying(on: boolean) {
    const { brush: brushes, balls: rolls } = options.play;
    if (on === (hand !== null) || (on && !brushes && !rolls)) return;
    if (!on) {
      hand!.destroy();
      hand = null;
      return;
    }
    hand = createHand({
      root,
      offers: (x, y) =>
        !rolls || !inView(x, y) ? null : balls.at(x, y) ? "ball" : snowAt(ledges(), x, y) ? "snow" : null,
      take: balls.take.bind(balls),
      letGo: balls.letGo,
    });
  }

  return {
    get playing() {
      return hand !== null;
    },
    /** Seconds since snow was brushed, or a ball was in the hand, in the air or rolling. */
    get playedAgo() {
      return seconds - playedAt;
    },
    get depth() {
      return depth();
    },
    balls: balls.all,
    grains,
    setPlaying,
    /** Balls and loose snow are gone: playing was switched off. */
    tidy() {
      balls.clear();
      grains.clear();
    },
    /** Nothing moves from now on (a pause, less motion, a slow computer). */
    settle() {
      keep();
      grains.clear();
      balls.settle();
    },
    /** Remembers how long it has snowed, at a stop. */
    keep,
    /** A new card, or a card in a new size (`old`). */
    begin(ledge: Ledge, old?: Ledge) {
      const next = deepen(ledge, ++made * 1.7 + ledge.w);
      if (!old || !isDeep(old)) return;
      carry(old, next);
      balls.replaced(old, next);
    },
    gone: (ledge: Ledge) => balls.replaced(ledge, null),
    moved: balls.moved,
    /** After the page was looked at: how much room there is above each card. */
    dress(map: QuietMap) {
      const cards = [...root.querySelectorAll(".card, .bh-card")];
      for (const ledge of deepOnes()) {
        const { el, deep } = ledge;
        if (!map.knows(ledge.y)) continue; // far away: looked at when it comes nearer
        const others = cards.filter((card) => !card.contains(el) && !el.contains(card));
        const above = [
          ...map.boxes((place) => !el.contains(place)),
          ...others.map((card) => {
            const { left: x, top: y, width: w, height: h } = card.getBoundingClientRect();
            return { x, y, w, h: Math.max(0, h - 1) }; // the snow may touch the card above
          }),
        ];
        deep.clear = roomAbove(ledge, above, STEP, ledge.heights.length, highest);
        const words = map.boxes((place) => el.contains(place) && !place.closest("[aria-hidden=true]"));
        const near = words.filter((box) => box.y < ledge.y + HANGS);
        // mirrored on the edge: words just below it are "above" a card that is upside down
        const below = roomAbove(
          { ...ledge, y: 0 },
          near.map((box) => ({ ...box, y: -HANGS, h: Math.max(0.1, HANGS - (box.y - ledge.y)) })),
          STEP,
          ledge.heights.length,
          HANGS,
        );
        deep.hang = below.map((free) => Math.min(1, free / HANGS));
        limitDeep(ledge, highest);
        rise(ledge, depth());
        if (!deep.known) lay(ledge);
        deep.known = true;
      }
    },
    /** What falls lies down at `x` of a card; false when it falls past. */
    catches(ledge: Ledge, x: number, before: number, now: number, size: number): boolean {
      if (!isDeep(ledge)) return false;
      const top = surfaceAt(ledge, x);
      const i = Math.round(x / STEP);
      if (before > top + 2 || now < top || !ledge.room[i]) return false;
      if (ledge.heights[i]! < ledge.room[i]!) heap(ledge, x, size * 0.7, 2);
      return true;
    },
    /** How the pointer pushes something falling at (x, y), in pixels a second; null when it is far. */
    stirs(x: number, y: number, dt: number): [number, number] | null {
      if (!hand || !options.play.brush) return null;
      const far = Math.hypot(x - hand.x, y - hand.y);
      const speed = Math.min(1, Math.hypot(hand.vx, hand.vy) / 900);
      if (far > STIRS || speed < 0.05) return null;
      const share = (1 - far / STIRS) * speed * dt * 2.5;
      return [hand.vx * share, hand.vy * share];
    },
    step(dt: number) {
      seconds += dt;
      if (seconds - keptAt > 10) keep();
      const all = deepOnes();
      const stroke = hand?.stroke();
      const brushed = stroke && options.play.brush && brush(all, grains, stroke.from, stroke.to, dt);
      if (brushed || balls.all.some((ball) => ball === balls.held || ball.vx || !(ball.on || ball.under)))
        playedAt = seconds;
      since += dt;
      const look = since >= QUIET_STEP;
      for (const ledge of all) {
        const { deep } = ledge;
        if (!deep.known) continue;
        const off = (side: -1 | 1, much: number) => {
          if (Math.random() < Math.min(0.4, much))
            grains.spray(ledge.x + (side < 0 ? 0 : ledge.w), ledge.y + drop(ledge, 0) * 0.5, side, 10, 1, 1.4);
        };
        if (deep.stirred > 0) {
          deep.stirred -= dt;
          slump(ledge, off);
        } else if (look) slump(ledge, off);
        if (look) {
          rise(ledge, depth());
          gatherFalling(ledge, since, pace);
        }
      }
      if (look) since = 0;
      const { y, h } = view();
      grains.step(dt, all, y + h);
      if (hand || balls.all.length) balls.step(dt, hand ?? { x: 0, y: 0 });
      hand?.step(dt);
      hand?.watch(
        balls.all.length > 0 || all.some((ledge) => ledge.y > y && ledge.y < y + h && ledge.deep.most.some(Boolean)),
      );
    },
    /** `q` works in pixels of the window; `left` and `top`: the window's corner in the canvas's own pixels. */
    draw(q: CanvasRenderingContext2D, map: QuietMap, scene: Omit<Scene, "eyes">, left: number, top: number) {
      const full: Scene = { ...scene, eyes: hand ?? { x: NaN, y: NaN } };
      const { y, h } = view();
      for (const ball of balls.all) if (ball.on || ball.under) pictures.ball(q, ball, full, left, top);
      for (const ledge of deepOnes())
        if (ledge.y > y - 8 && ledge.y < y + h + highest && ledge.w > 4) pictures.snow(q, ledge, look, full, left, top);
      for (const ball of balls.all) if (!ball.on && !ball.under) pictures.ball(q, ball, full, left, top);
      for (const ball of balls.all) if (isHead(ball)) drawSnowman(q, ball, full);
      drawGrains(q, grains.all, map, full);
      pictures.tidy(full.clock);
    },
    destroy() {
      keep();
      setPlaying(false);
      balls.clear();
      grains.clear();
      pictures.clear();
    },
    /** For tests: how many ready pictures there are. */
    get pictures() {
      return pictures.count;
    },
  };
}
