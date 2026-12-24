// How deep snow, snowballs, loose snow and the snowman look. `q` always works in pixels of the window.

import { isHead, type Ball } from "./balls";
import { placeAt, type DeepLedge } from "./deep";
import type { Grain } from "./grains";
import { drop, STEP } from "./ledge";
import type { QuietMap } from "./quiet";
import { rgba } from "./random";
import type { Settle, Theme } from "./types";

type Pen = CanvasRenderingContext2D;
const ROUND = Math.PI * 2;
/** The snow hangs over the edge no further than this, in pixels. */
export const HANGS_AT_MOST = 6;

/** Snow and what a snowman wears; the snow on the cards has the colours of the effect's description. */
const LOOKS = {
  dark: {
    crest: "rgba(255,255,255,0.7)",
    glint: "#ffffff",
    ball: ["#ffffff", "#e6eefa", "#8ea5c6"],
    ballShadow: "rgba(0,0,0,0.5)",
    mark: "rgba(120,146,184,0.17)",
    grain: "#f3f8ff",
    coal: "#1c2230",
    stick: "#8b6f58",
    scarf: "#c79bbd",
  },
  light: {
    crest: "rgba(176,198,224,0.75)",
    glint: "#8fb2dd",
    ball: ["#ffffff", "#f2f6fc", "#b7cae1"],
    ballShadow: "rgba(90,118,158,0.45)",
    mark: "rgba(140,168,204,0.2)",
    grain: "#ffffff",
    coal: "#2a3140",
    stick: "#6d5442",
    scarf: "#714b67",
  },
} as const;
const CARROT = "#ef8a3c";
const GRAIN_SHADOW = "rgba(96,124,164,0.7)";

export interface Scene {
  theme: Theme;
  dpr: number;
  /** seconds */
  clock: number;
  /** pixels a second, for the scarf */
  wind: number;
  /** nothing moves: no glint, no blinking, no waving */
  still: boolean;
  /** where the snowman looks */
  eyes: { x: number; y: number };
  /** the panel's brand colour, for the scarf */
  brand: string;
}

export function drawSnow(q: Pen, ledge: DeepLedge, look: Settle, scene: Scene) {
  const { heights, w } = ledge;
  const { hang, seed } = ledge.deep;
  const { theme, dpr } = scene;
  const colours = look.colours?.[theme];
  const last = heights.length - 1;
  let highest = 0;
  for (const height of heights) if (height > highest) highest = height;
  if (highest < 0.4 || !colours?.length || last < 2) return;
  const across = (i: number) => ledge.x + Math.min(i * STEP, w);
  const edge = (i: number) => ledge.y + drop(ledge, Math.min(i * STEP, w));
  const top = (i: number) => edge(i) - heights[i]!;
  const curve = (i: number) =>
    q.quadraticCurveTo(across(i), top(i), (across(i) + across(i + 1)) / 2, (top(i) + top(i + 1)) / 2);

  q.beginPath();
  q.moveTo(across(0), top(0));
  for (let i = 1; i < last; i++) curve(i);
  q.lineTo(across(last), top(last));
  for (let i = last; i >= 0; i--) {
    // it hangs over the edge a little, unevenly
    const x = Math.min(i * STEP, w);
    const folds = 0.72 + 0.34 * Math.sin(x * 0.052 + seed) + 0.16 * Math.sin(x * 0.117 + seed * 3);
    q.lineTo(across(i), edge(i) + Math.max(0, Math.min(4.6, heights[i]! * 0.24) * folds * hang[i]!));
  }
  q.closePath();
  const light = q.createLinearGradient(0, ledge.y - Math.max(9, highest), 0, ledge.y + 5);
  colours.forEach((colour, i) => light.addColorStop(colours.length > 1 ? i / (colours.length - 1) : 0, colour));
  q.fillStyle = light;
  const shadow = look.shadow?.[theme];
  q.save();
  if (shadow && shadow.strength > 0) {
    q.shadowColor = rgba(shadow.colour, shadow.strength);
    q.shadowBlur = 6 * dpr;
    q.shadowOffsetY = 2 * dpr;
  }
  q.fill();
  q.restore();

  q.beginPath();
  let drawing = false;
  for (let i = 1; i < last; i++) {
    if (heights[i]! < 0.9) drawing = false;
    else if (drawing) curve(i);
    else {
      q.moveTo(across(i), top(i));
      drawing = true;
    }
  }
  q.strokeStyle = LOOKS[theme].crest;
  q.lineWidth = 0.9;
  q.stroke();
  if (!scene.still) drawGlints(q, ledge, scene);
}

/** Single crystals that catch the light now and then. */
export function drawGlints(q: Pen, ledge: DeepLedge, { theme, clock }: Scene) {
  q.fillStyle = LOOKS[theme].glint;
  for (let n = 0; n < ledge.w / 26; n++) {
    const shine = Math.sin(clock * 1.3 + n * 2.4);
    if (shine < 0.82) continue;
    const x = (n * 61.8 + ledge.deep.seed * 37) % ledge.w;
    const height = ledge.heights[placeAt(ledge, x)]!;
    if (height < 3) continue;
    const y = ledge.y + drop(ledge, x) - height * (0.25 + ((n * 0.37) % 1) * 0.6);
    const strength = (shine - 0.82) * 9;
    q.globalAlpha = Math.min(1, strength);
    q.beginPath();
    q.arc(ledge.x + x, y, 0.5 + strength * 0.45, 0, ROUND);
    q.fill();
  }
  q.globalAlpha = 1;
}

export function drawBall(q: Pen, ball: Ball, { theme, dpr }: Scene) {
  const { r, turn, seed } = ball;
  const look = LOOKS[theme];
  q.save();
  q.translate(ball.x, ball.y);
  q.save();
  q.shadowColor = look.ballShadow;
  q.shadowBlur = 7 * dpr;
  q.shadowOffsetY = 2.5 * dpr;
  const light = q.createRadialGradient(-r * 0.35, -r * 0.42, r * 0.1, 0, 0, r);
  light.addColorStop(0, look.ball[0]);
  light.addColorStop(0.55, look.ball[1]);
  light.addColorStop(1, look.ball[2]);
  q.fillStyle = light;
  q.beginPath();
  for (let i = 0; i <= 72; i++) {
    const way = (i / 72) * ROUND;
    const own = way - turn; // its bumps turn with it, the light does not
    const far = r * (1 + 0.018 * Math.sin(own * 3 + seed) + 0.012 * Math.sin(own * 5 - seed));
    q.lineTo(Math.cos(way) * far, Math.sin(way) * far);
  }
  q.closePath();
  q.fill();
  q.restore();
  q.fillStyle = look.mark;
  for (const [angle, far, size] of ball.marks) {
    const way = angle + turn;
    q.beginPath();
    q.ellipse(Math.cos(way) * far * r, Math.sin(way) * far * r, size * r, size * r * 0.7, way, 0, ROUND);
    q.fill();
  }
  q.restore();
}

/** The face, the scarf, the arms and the buttons of a snowman whose head is `head`. */
export function drawSnowman(q: Pen, head: Ball, scene: Scene) {
  const body = head.under;
  if (!body || !isHead(head)) return;
  const { x, y, r } = head;
  const { clock, still, eyes, wind } = scene;
  const look = LOOKS[scene.theme];
  const towards = (from: number, to: number) => Math.max(-1, Math.min(1, (to - from) / 160));
  const sees = !still && Number.isFinite(eyes.x) && Math.abs(eyes.x) < 9e4;
  const dx = sees ? towards(x, eyes.x) * r * 0.14 : 0;
  const dy = sees ? towards(y, eyes.y) * r * 0.1 : 0;

  const lid = !still && Math.sin(clock * 0.9 + head.seed) > 0.985 ? 0.15 : 1;
  q.fillStyle = look.coal;
  for (const side of [-1, 1]) {
    q.beginPath();
    q.ellipse(x + side * r * 0.32 + dx, y - r * 0.16 + dy, r * 0.095, r * 0.115 * lid, 0, 0, ROUND);
    q.fill();
  }
  q.fillStyle = CARROT;
  q.beginPath();
  q.moveTo(x + dx - r * 0.04, y - r * 0.03 + dy);
  q.lineTo(x + dx * 2.2 + r * 0.62 * (dx < 0 ? -1 : 1), y + r * 0.12 + dy);
  q.lineTo(x + dx - r * 0.02, y + r * 0.17 + dy);
  q.closePath();
  q.fill();
  q.strokeStyle = look.coal;
  q.lineWidth = Math.max(0.8, r * 0.07);
  q.lineCap = "round";
  q.beginPath();
  q.arc(x + dx, y + r * 0.16 + dy, r * 0.34, 0.35, Math.PI - 0.35);
  q.stroke();

  const neck = y + r * 0.82;
  q.strokeStyle = look.scarf;
  if (scene.brand) q.strokeStyle = scene.brand; // a colour the canvas cannot read changes nothing
  q.lineWidth = r * 0.34;
  q.beginPath();
  q.moveTo(x - r * 0.72, neck - r * 0.06);
  q.quadraticCurveTo(x, neck + r * 0.3, x + r * 0.72, neck - r * 0.06);
  q.stroke();
  const blows = still ? 0 : Math.sin(clock * 2.2) * r * 0.12 + wind * 0.12;
  q.lineWidth = r * 0.28;
  q.beginPath();
  q.moveTo(x + r * 0.42, neck + r * 0.08);
  q.quadraticCurveTo(x + r * 0.62 + blows, neck + r * 0.5, x + r * 0.56 + blows * 2, neck + r * 0.95);
  q.stroke();

  const near = sees && Math.hypot(eyes.x - x, eyes.y - y) < 150;
  q.strokeStyle = look.stick;
  q.lineWidth = Math.max(1, body.r * 0.08);
  for (const side of [-1, 1] as const) {
    if (!head.arms[side < 0 ? 0 : 1]) continue;
    const wave = side > 0 && near ? Math.sin(clock * 9) * body.r * 0.22 - body.r * 0.5 : 0;
    const handX = body.x + side * body.r * 1.75;
    const handY = body.y - body.r * 0.6 + wave;
    q.beginPath();
    q.moveTo(body.x + side * body.r * 0.85, body.y - body.r * 0.15);
    q.lineTo(handX, handY);
    q.moveTo(handX - side * body.r * 0.22, handY + body.r * 0.13 - wave * 0.1);
    q.lineTo(handX + side * body.r * 0.02, handY - body.r * 0.25);
    q.stroke();
  }
  q.fillStyle = look.coal;
  for (const down of [-0.2, 0.2, 0.58]) {
    q.beginPath();
    q.arc(body.x, body.y + body.r * down, body.r * 0.07, 0, ROUND);
    q.fill();
  }
}

/** Loose snow, but never over something to read. */
export function drawGrains(q: Pen, grains: readonly Grain[], quiet: QuietMap, { theme, dpr }: Scene) {
  if (!grains.length) return;
  q.save();
  q.fillStyle = LOOKS[theme].grain;
  if (theme === "light") {
    q.shadowColor = GRAIN_SHADOW;
    q.shadowBlur = 2 * dpr;
  }
  for (const { x, y, r, alpha } of grains) {
    if (quiet.at(x, y, r)) continue;
    q.globalAlpha = alpha;
    q.beginPath();
    q.arc(x, y, r, 0, ROUND);
    q.fill();
  }
  q.restore();
}
