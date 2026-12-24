// Ready pictures of what lies still. Painting snow with its soft shadow is most of what an effect costs, and lying
// snow looks the same from one frame to the next: it is painted once, and the picture is put on the canvas until the
// snow has really changed. What is being moved is painted directly.

import type { Ball } from "./balls";
import type { DeepLedge } from "./deep";
import { drawBall, drawGlints, drawSnow, HANGS_AT_MOST, type Scene } from "./snow-drawing";
import type { Settle, Theme } from "./types";

type Pen = CanvasRenderingContext2D;

/** The snow may grow, sink or gather this much, in pixels, before its picture is painted again. */
const CHANGED = 0.3;
/** Room around the snow and the balls for their shadows, in pixels. */
const AROUND = 16;
/** A ball turned this little, in pixels at its rim, looks the same. */
const TURNED = 0.15;
/** Seconds after which the picture of what is no longer drawn is given back. */
const UNUSED = 5;

interface Picture {
  canvas: HTMLCanvasElement;
  theme: Theme;
  dpr: number;
  /** where between two pixels of the screen its corner is, 0 to 1 */
  part: readonly [number, number];
  used: number;
}
interface SnowPicture extends Picture {
  heights: Float32Array;
  hang: Float32Array;
  /** pixels of the snow's room above the card's edge */
  above: number;
  /** where the card was on the screen in the frame before */
  at: readonly [number, number];
}
interface BallPicture extends Picture {
  r: number;
  turn: number;
}

function sheet(width: number, height: number, old?: HTMLCanvasElement): [HTMLCanvasElement, Pen] | null {
  const canvas = old ?? document.createElement("canvas");
  const pen = canvas.getContext("2d");
  if (!pen) return null;
  // the size is given also when it is the same: that empties the canvas
  canvas.width = Math.max(1, Math.ceil(width));
  canvas.height = Math.max(1, Math.ceil(height));
  return [canvas, pen];
}

const sameBall = (a: { r: number; turn: number }, b: { r: number; turn: number }) =>
  a.r === b.r && Math.abs(a.turn - b.turn) * a.r < TURNED;
const near = (a: readonly [number, number], b: readonly [number, number]) =>
  Math.abs(a[0] - b[0]) < 0.02 && Math.abs(a[1] - b[1]) < 0.02;

function changed(a: Float32Array, b: Float32Array, much: number) {
  if (a.length !== b.length) return true;
  for (let i = 0; i < a.length; i++) if (Math.abs(a[i]! - b[i]!) > much) return true;
  return false;
}

export function createPictures() {
  const snows = new Map<DeepLedge, SnowPicture>();
  const balls = new Map<Ball, BallPicture>();
  /** Balls painted directly in the frame before, as they were: one that stays so gets a picture. */
  const seen = new WeakMap<Ball, { r: number; turn: number }>();

  /** The snow of `ledge`; `left` and `top`: where the window's corner is on the canvas, in its own pixels. */
  function snow(q: Pen, ledge: DeepLedge, look: Settle, scene: Scene, left: number, top: number) {
    const { theme, dpr, clock } = scene;
    if (ledge.deep.stirred > 0) {
      drawSnow(q, ledge, look, scene);
      return;
    }
    const at = [left + ledge.x * dpr, top + ledge.y * dpr] as const;
    const whole = [Math.floor(at[0] + 0.01), Math.floor(at[1] + 0.01)] as const;
    const part = [at[0] - whole[0], at[1] - whole[1]] as const;
    let ready = snows.get(ledge);
    const moves = ready !== undefined && !near(ready.at, at);
    if (
      !ready ||
      ready.theme !== theme ||
      ready.dpr !== dpr ||
      // while the page scrolls the picture may be half a pixel of the screen off; at rest it is not
      (!moves && !near(ready.part, part)) ||
      changed(ready.heights, ledge.heights, CHANGED) ||
      changed(ready.hang, ledge.deep.hang, 0.01)
    ) {
      let highest = 0;
      for (const height of ledge.heights) highest = Math.max(highest, height);
      const above = Math.ceil(highest) + AROUND;
      const made = sheet(
        (ledge.w + AROUND * 2) * dpr + 1,
        (above + ledge.r + HANGS_AT_MOST + AROUND) * dpr + 1,
        ready?.canvas,
      );
      if (!made) {
        drawSnow(q, ledge, look, scene);
        return;
      }
      const [canvas, pen] = made;
      const edge = Math.round(above * dpr);
      const side = Math.round(AROUND * dpr);
      pen.setTransform(dpr, 0, 0, dpr, side + part[0] - ledge.x * dpr, edge + part[1] - ledge.y * dpr);
      drawSnow(pen, ledge, look, { ...scene, still: true });
      ready = {
        canvas,
        theme,
        dpr,
        part,
        heights: ledge.heights.slice(),
        hang: ledge.deep.hang.slice(),
        above: edge,
        at,
        used: clock,
      };
      snows.set(ledge, ready);
    }
    ready.at = at;
    ready.used = clock;
    q.save();
    q.setTransform(1, 0, 0, 1, 0, 0);
    q.drawImage(
      ready.canvas,
      Math.round(at[0] - ready.part[0]) - Math.round(AROUND * dpr),
      Math.round(at[1] - ready.part[1]) - ready.above,
    );
    q.restore();
    if (!scene.still) drawGlints(q, ledge, scene);
  }

  /** A ball; one that neither turns nor grows has a picture. */
  function ball(q: Pen, one: Ball, scene: Scene, left: number, top: number) {
    const { theme, dpr, clock } = scene;
    const { r, turn } = one;
    let ready = balls.get(one);
    if (!ready || !sameBall(ready, one) || ready.theme !== theme || ready.dpr !== dpr) {
      const before = seen.get(one);
      seen.set(one, { r, turn });
      const rests = before !== undefined && sameBall(before, one);
      const half = Math.ceil((r + AROUND) * dpr);
      const made = rests ? sheet(half * 2, half * 2, ready?.canvas) : null;
      if (!made) {
        balls.delete(one);
        drawBall(q, one, scene);
        return;
      }
      const [canvas, pen] = made;
      pen.setTransform(dpr, 0, 0, dpr, half - one.x * dpr, half - one.y * dpr);
      drawBall(pen, one, scene);
      ready = { canvas, theme, dpr, part: [0, 0], r, turn, used: clock };
      balls.set(one, ready);
    }
    ready.used = clock;
    const half = ready.canvas.width / 2;
    q.save();
    q.setTransform(1, 0, 0, 1, 0, 0);
    q.drawImage(ready.canvas, Math.round(left + one.x * dpr) - half, Math.round(top + one.y * dpr) - half);
    q.restore();
  }

  return {
    snow,
    ball,
    /** Gives back the pictures of what was not drawn for a while: cards scrolled away or gone, balls that burst. */
    tidy(clock: number) {
      for (const kept of [snows, balls] as Map<object, Picture>[])
        for (const [what, picture] of kept)
          if (Math.abs(clock - picture.used) > UNUSED) {
            picture.canvas.width = picture.canvas.height = 0; // frees its memory at once
            kept.delete(what);
          }
    },
    clear() {
      snows.clear();
      balls.clear();
    },
    /** For tests: how many pictures there are. */
    get count() {
      return snows.size + balls.size;
    },
  };
}
