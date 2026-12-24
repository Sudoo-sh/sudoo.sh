// The drawing engine of visual effects. It is given a checked description (types.ts) and one canvas, and draws:
// falling things, what settles on the top edge of the cards that offer themselves (surfaces.ts), and frost in their
// corners (frost.ts).
//
// It keeps out of the way: the canvas takes no clicks and is hidden from screen readers, nothing is drawn over words,
// fields, buttons, charts or logs (quiet.ts), it waits while a dialog is open, and it never changes the page's
// layout. It keeps cheap: one frame at most every 1/60 s, a limited number of things, at most 2 pixels per pixel,
// nothing at all while the tab is hidden, fewer things when frames are slow, and still when that is not enough.
// `destroy` leaves nothing behind.
//
// Snow that gets deeper and can be played with (settle.deep and play in a description) is snow.ts and what it uses;
// without those fields nothing of it is made. When frames are slow it has less loose snow, then no play, before the
// falling things get fewer. Slow is a frame that takes too long to draw (limits.frame_ms), and a page that gets too few
// frames (limits.min_fps, pace.ts).

import { drawFrost, CLEAR, type Box } from "./frost";
import {
  agePieces,
  drawLedge,
  drop,
  fill,
  findRoom,
  lieDown,
  makeLedge,
  mostPieces,
  settle,
  smooth,
  STEP,
  type Ledge,
} from "./ledge";
import { followDialogs } from "./dialogs";
import { createPace, type Step } from "./pace";
import { mapQuietPlaces, type QuietMap } from "./quiet";
import { between } from "./random";
import { createSnow, type Snow, type Snowed } from "./snow";
import { spritesFor, type Sprite } from "./sprites";
import { SURFACE } from "./surfaces";
import type { Effect, Layer, Limits, Mode, Theme } from "./types";

const MAX_DPR = 2;
const MAX_SURFACES = 16;
const FRAME_MS = 1000 / 60;
const TYPING = ["keydown", "input"];
/** Work on the map of quiet places in one frame, in milliseconds. */
const MAP_SLICE_MS = 0.5;
/** The map is made again at most this often after the page changed. */
const MAP_EVERY_MS = 700;
/** Somebody played this many seconds ago or less: that may be what is slow. */
const JUST_PLAYED = 10;
const SLOW_FRAMES = 45; // so many slow frames in a row before anything is changed

interface Particle {
  layer: number;
  sprite: number;
  /** 0 far (small, slow, faint) to 1 near */
  depth: number;
  x: number;
  y: number;
  size: number;
  speed: number;
  alpha: number;
  phase: number;
  turn: number;
  spin: number;
  /** 0 hidden (over something to read) to 1 */
  seen: number;
  /** pixels a second given by the pointer that stirred it */
  pushX: number;
  pushY: number;
}

export interface EngineOptions {
  canvas: HTMLCanvasElement;
  /** The part of the page the effect belongs to: its surfaces and words are looked for in here. */
  root: HTMLElement;
  /** Where the canvas is, in the window. */
  view: () => { x: number; y: number; w: number; h: number };
  effect: Effect;
  images?: ReadonlyMap<string, HTMLImageElement>;
  /** percent */
  strength: number;
  limits: Limits;
  theme: () => Theme;
  mode: Mode;
  /** More things in a small picture of the effect, where the usual number would be two or three. */
  crowd?: number;
  /** Whether people may play with the snow, where the description allows it. */
  play?: boolean;
  /** How long it has snowed, kept between two engines. */
  snowed?: Snowed;
  /** The panel's brand colour now. */
  brand?: () => string;
  /** Said when the engine stops moving by itself because frames are slow. */
  onSlow?: () => void;
}

export interface EngineStats {
  running: boolean;
  frames: number;
  /** the average time one frame takes to work out and draw, in milliseconds */
  cost: number;
  particles: number;
  surfaces: number;
  /** of an effect with deep snow: how deep it lies now, whether it can be played with, and what lies or flies */
  snow: { depth: number; playing: boolean; balls: number; grains: number } | null;
}

export interface Engine {
  setMode(mode: Mode): void;
  /** Whether the person may play with the snow. */
  setPlay(on: boolean): void;
  /** The page's theme changed. */
  repaint(): void;
  /** The window or the canvas changed its size. */
  resize(): void;
  stats(): EngineStats;
  destroy(): void;
}

export function createEngine(options: EngineOptions): Engine {
  const { canvas, root, effect, limits } = options;
  const q = canvas.getContext("2d");
  const strength = options.strength / 100;
  const settleLook = effect.settle?.on ? effect.settle : null;
  const pieces = settleLook?.look === "pieces";
  const height = Math.min(12, (settleLook?.height ?? 5) * (pieces ? 1 : strength));
  const growth = effect.growth?.on ? effect.growth : null;
  const deep = settleLook?.deep;

  let mode: Mode = options.mode;
  let theme = options.theme();
  let dpr = 1;
  let view = options.view();
  let sprites: Sprite[][] = [];
  let particles: Particle[] = [];
  let ledges: Ledge[] = [];
  const frosts = new Map<HTMLElement, { canvas: HTMLCanvasElement; key: string; clear: Box[] }>();
  let quiet: QuietMap | null = null;
  let mapping: ReturnType<typeof mapQuietPlaces> | null = null;
  let mapDue = 0;
  let surfacesChanged = true;
  let mapAgain = true;
  const toFrost = new Map<Ledge, Box[]>();
  let frosting = 0;
  let frame = 0;
  let timer = 0;
  let last = 0;
  let clock = 0;
  let quality = 1;
  let slow = 0;
  let cost = 0;
  let frames = 0;
  let destroyed = false;
  const pace = limits.min_fps ? createPace(limits.min_fps, tryLess) : null;
  const dialogs = followDialogs(() => start());
  let play = options.play === true;
  let tooSlowToPlay = false;
  let trying = false; // without play, to see whether that helps: the balls stay until it is known
  let brand = "";
  let wind = 0;
  const snow: Snow | null =
    settleLook && deep && !pieces
      ? createSnow({
          root,
          look: { ...settleLook, deep },
          first: height,
          strength,
          play: effect.play ?? {},
          limits,
          view: () => view,
          ledges: () => ledges,
          quiet: () => quiet,
          snowed: options.snowed,
        })
      : null;

  // ---------------------------------------------------------------- size, theme, surfaces

  function measure() {
    view = options.view();
    dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
    const w = Math.max(1, Math.round(view.w * dpr));
    const h = Math.max(1, Math.round(view.h * dpr));
    if (canvas.width !== w) canvas.width = w;
    if (canvas.height !== h) canvas.height = h;
  }

  function paintSprites() {
    theme = options.theme();
    if (snow) brand = options.brand?.() ?? "";
    sprites = effect.particles.map((layer) => spritesFor(layer, theme, dpr, options.images ?? new Map()));
  }

  function findSurfaces() {
    surfacesChanged = false;
    const known = new Map(ledges.map((ledge) => [ledge.el, ledge]));
    const before = ledges;
    // a small picture of an effect, on a page that has the effect itself, draws its own
    const found = [...root.querySelectorAll<HTMLElement>(`[${SURFACE}]`)].filter((el) => {
      const apart = el.closest("[data-effect-quiet]");
      return !apart || apart === root || !root.contains(apart);
    });
    ledges = found.slice(0, MAX_SURFACES).map((el) => {
      const rect = el.getBoundingClientRect();
      const old = known.get(el);
      if (old && Math.abs(old.w - rect.width) < 1 && Math.abs(old.h - rect.height) < 1) {
        place(old, rect);
        return old;
      }
      const radius = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0;
      const made = makeLedge(el, rect.left, rect.top, rect.width, rect.height, radius);
      known.delete(el);
      snow?.begin(made, old);
      return made;
    });
    // cards came or went: another page, or one that is still loading
    if (before.length !== ledges.length || before.some((ledge, i) => ledge.el !== ledges[i]!.el)) pace?.disturb();
    if (snow) for (const [el, old] of known) if (!ledges.some((ledge) => ledge.el === el)) snow.gone(old);
    for (const [el, frost] of frosts)
      if (!ledges.some((ledge) => ledge.el === el)) {
        frost.canvas.remove();
        frosts.delete(el);
      }
  }

  function place(ledge: Ledge, rect: DOMRect) {
    snow?.moved(ledge, rect.left - ledge.x, rect.top - ledge.y);
    ledge.x = rect.left;
    ledge.y = rect.top;
  }

  /** After the page changed: what may settle where, and the frost, which keeps clear of words. */
  function dress(map: QuietMap) {
    snow?.dress(map);
    if (mode === "still") snow?.settle(); // no ball rolls out of the way of new words now
    for (const ledge of ledges) {
      const fresh = !ledge.room.some((most) => most > 0);
      if (settleLook && !snow) {
        findRoom(ledge, height, (x) => !map.at(ledge.x + x, ledge.y - height / 2 - 1, height / 2));
        if (fresh && !pieces) fill(ledge);
        if (fresh && pieces) scatter(ledge);
      }
      if (growth && ledge.el.getAttribute(SURFACE) === "frost") toFrost.set(ledge, map.inside(ledge.el));
    }
    frostNext();
  }

  /** Frost takes a few milliseconds a card: one card at a time, between frames. */
  function frostNext() {
    if (frosting || !toFrost.size || destroyed) return;
    frosting = window.setTimeout(() => {
      frosting = 0;
      const [next] = toFrost;
      if (!next || destroyed) return;
      toFrost.delete(next[0]);
      if (ledges.includes(next[0])) frostOn(next[0], next[1]);
      frostNext();
    }, 24);
  }

  /** Some pieces are there from the start. */
  function scatter(ledge: Ledge) {
    const layer = effect.particles[0];
    if (!layer) return;
    for (let i = 0; i < mostPieces(ledge) * 0.6 * strength; i++)
      lieDown(
        ledge,
        between(0, ledge.w),
        between(layer.size[0], layer.size[1]),
        Math.floor(Math.random() * 6),
        height,
        between(0, 60),
      );
  }

  function frostOn(ledge: Ledge, clear: Box[]) {
    if (!growth) return;
    const { el, w, h, r } = ledge;
    let frost = frosts.get(el);
    const key = `${Math.round(w)}x${Math.round(h)}/${theme}/${dpr}`;
    // the words may move a little within the room already kept free
    const covered = frost?.key === key && clear.every((box) => frost!.clear.some((kept) => within(box, kept, CLEAR)));
    if (covered && frost?.canvas.parentElement === el) return;
    if (!frost) {
      const made = document.createElement("canvas");
      made.className = "effect-frost";
      made.setAttribute("aria-hidden", "true");
      made.setAttribute("data-effect-canvas", "");
      frost = { canvas: made, key, clear };
      frosts.set(el, frost);
    }
    frost.key = key;
    frost.clear = clear;
    const rtl = getComputedStyle(el).direction === "rtl";
    drawFrost(frost.canvas, growth, theme, { w, h, r, rtl, dpr, seed: Math.round(w * 31 + h) }, clear, strength);
    if (frost.canvas.parentElement !== el) el.append(frost.canvas);
  }

  // ---------------------------------------------------------------- the falling things

  function wanted(layer: Layer): number {
    const all = effect.particles.reduce((sum, one) => sum + one.density, 0) || 1;
    const most = (limits.particles * layer.density) / all;
    return Math.round(
      Math.min(((view.w * view.h) / 1e6) * layer.density * strength * (options.crowd ?? 1), most) * quality,
    );
  }

  function born(index: number, anywhere: boolean): Particle {
    const layer = effect.particles[index]!;
    const depth = Math.random();
    const [small, large] = layer.size;
    const [slowest, fastest] = layer.speed;
    const [faint, clear] = layer.opacity ?? [0.4, 0.9];
    // most are small and far
    const size = small + depth * depth * (large - small);
    return {
      layer: index,
      sprite: Math.floor(Math.random() * 60),
      depth,
      size,
      x: view.x + between(-40, view.w + 40),
      y: view.y + (anywhere ? between(-view.h * 0.3, view.h) : between(-60, 0) - size),
      speed: slowest + depth * (fastest - slowest),
      alpha: faint + depth * (clear - faint),
      phase: Math.random() * Math.PI * 2,
      turn: layer.shape === "dot" || layer.shape === "streak" ? 0 : Math.random() * Math.PI * 2,
      spin: ((layer.spin ? between(layer.spin[0], layer.spin[1]) : 0) * Math.PI) / 180,
      seen: 0,
      pushX: 0,
      pushY: 0,
    };
  }

  function move(seconds: number) {
    clock += seconds;
    const gust = (Math.sin(clock / 9) * 0.74 + Math.sin(clock / 3.1) * 0.26 + 1) / 2;
    effect.particles.forEach((layer, index) => {
      const want = wanted(layer);
      let have = 0;
      for (const particle of particles) if (particle.layer === index) have++;
      const first = particles.length === 0;
      for (; have < want; have++) particles.push(born(index, first || frames === 0));
      if (have > want) {
        let extra = have - want;
        particles = particles.filter((particle) => particle.layer !== index || extra-- <= 0);
      }
    });
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i]!;
      const layer = effect.particles[p.layer]!;
      const wind = layer.wind ? layer.wind[0] + gust * (layer.wind[1] - layer.wind[0]) : 0;
      const before = p.y;
      p.phase += seconds;
      p.turn += p.spin * seconds;
      const across = wind * (0.4 + p.depth) + Math.sin(p.phase) * (layer.sway ?? 0);
      if (snow) push(p, seconds);
      if (layer.shape === "streak") p.turn = -Math.atan2(across, p.speed);
      p.x += (across + p.pushX) * seconds;
      p.y += (p.speed + p.pushY) * seconds;
      if (rests(p, before) || p.y > view.y + view.h + p.size || p.x < view.x - 60 || p.x > view.x + view.w + 60)
        particles[i] = born(p.layer, false);
    }
    if (snow) {
      const [slowest, fastest] = effect.particles[0]?.wind ?? [0, 0];
      wind = slowest + gust * (fastest - slowest);
      snow.step(seconds);
      return;
    }
    for (const ledge of ledges) {
      if (pieces) agePieces(ledge, seconds);
      else smooth(ledge, seconds * 0.12);
    }
  }

  /** The pointer stirs what falls near it. */
  function push(p: Particle, seconds: number) {
    const more = snow!.stirs(p.x, p.y, seconds);
    const less = 1 - Math.min(1, 2.2 * seconds);
    p.pushX = (p.pushX + (more?.[0] ?? 0)) * less;
    p.pushY = (p.pushY + (more?.[1] ?? 0)) * less;
  }

  function rests(p: Particle, before: number): boolean {
    if (!settleLook || p.depth <= 0.35 || p.seen === 0) return false;
    for (const ledge of ledges) {
      const x = p.x - ledge.x;
      if (x <= 2 || x >= ledge.w - 2) continue;
      if (snow) {
        if (snow.catches(ledge, x, before, p.y, p.size)) return true;
        continue;
      }
      const top = ledge.y + drop(ledge, x) - ledge.heights[Math.floor(x / STEP)]!;
      if (before > top + 2 || p.y < top || !ledge.room[Math.floor(x / STEP)]) continue;
      if (pieces) return p.layer === 0 && lieDown(ledge, x, p.size, p.sprite, height);
      settle(ledge, x, p.size / 3.1);
      return true;
    }
    return false;
  }

  // ---------------------------------------------------------------- drawing

  function draw(seconds: number) {
    if (!q) return;
    q.setTransform(1, 0, 0, 1, 0, 0);
    q.clearRect(0, 0, canvas.width, canvas.height);
    const left = -view.x * dpr;
    const top = -view.y * dpr;
    if (mode !== "still" && quiet)
      for (const p of particles) {
        const around = p.size / 2;
        // fades before it reaches something to read, and is gone when it is there
        const ahead = p.speed * 0.3 + 6;
        const over = quiet.at(p.x, p.y, around);
        const near = over || quiet.at(p.x, p.y + ahead, around);
        p.seen = over ? 0 : Math.max(0, Math.min(1, p.seen + (near ? -seconds * 4 : seconds * 2.5)));
        if (p.seen <= 0.02) continue;
        const set = sprites[p.layer]!;
        const sprite = set[p.sprite % Math.max(1, set.length)];
        if (!sprite) continue;
        q.globalAlpha = p.alpha * p.seen;
        const size = p.size * dpr;
        const x = left + p.x * dpr;
        const y = top + p.y * dpr;
        if (p.turn) {
          const cos = Math.cos(p.turn);
          const sin = Math.sin(p.turn);
          q.setTransform(cos, sin, -sin, cos, x, y);
          q.drawImage(sprite, -size / 2, -size / 2, size, size);
        } else {
          q.setTransform(1, 0, 0, 1, 0, 0);
          q.drawImage(sprite, x - size / 2, y - size / 2, size, size);
        }
      }
    q.globalAlpha = 1;
    if (!settleLook) return;
    q.setTransform(dpr, 0, 0, dpr, left, top);
    if (snow) {
      if (quiet) snow.draw(q, quiet, { theme, dpr, clock, wind, brand, still: mode === "still" }, left, top);
      return;
    }
    for (const ledge of ledges)
      if (ledge.y > view.y - 4 && ledge.y < view.y + view.h + 14 && ledge.w > 4)
        drawLedge(q, ledge, settleLook, theme, sprites[0] ?? [], dpr);
  }

  // ---------------------------------------------------------------- the page's changes

  /** One small step of keeping up with the page. True when something to draw changed. */
  function keepUp(now: number, slice: number): boolean {
    let changed = false;
    if (surfacesChanged) {
      findSurfaces();
      mapDue ||= now;
      changed = true;
    }
    for (const ledge of ledges) {
      const rect = ledge.el.getBoundingClientRect();
      if (rect.left !== ledge.x || rect.top !== ledge.y) {
        place(ledge, rect);
        changed = true;
      }
      if (Math.abs(rect.width - ledge.w) >= 1 || Math.abs(rect.height - ledge.h) >= 1) {
        surfacesChanged = true;
        mapDue ||= now;
      }
    }
    if (quiet && !mapping && Math.abs(window.scrollY - quiet.scrolled) > view.h * 0.35) mapDue = now;
    if (!mapping && mapDue && now >= mapDue) {
      mapDue = 0;
      mapping = mapQuietPlaces(root, view);
    }
    if (mapping) {
      const made = mapping.step(slice);
      if (made) {
        mapping = null;
        quiet = made;
        dress(made);
        changed = true;
        // what just arrived may still be moving to its place: look once more
        if (mapAgain) mapDue = now + MAP_EVERY_MS;
        mapAgain = false;
      }
    }
    return changed;
  }

  const pageChanged = () => {
    surfacesChanged = mapAgain = true;
    mapDue ||= performance.now() + (quiet ? MAP_EVERY_MS : 0);
    if (mode === "still") wake();
  };

  // ---------------------------------------------------------------- running and stopping

  const moving = () => mode === "on" && !dialogs.open && !document.hidden && !destroyed;

  function loop(now: number) {
    frame = 0;
    if (!moving()) return;
    frame = requestAnimationFrame(loop);
    const since = now - last;
    if (since < FRAME_MS - 2) return;
    last = now;
    const start = performance.now();
    const seconds = Math.min(0.05, since / 1000);
    view = options.view();
    keepUp(start, MAP_SLICE_MS);
    if (quiet) {
      move(seconds);
      draw(seconds);
      frames++;
    }
    const took = performance.now() - start;
    cost += (took - cost) * (frames < 20 ? 0.2 : 0.03);
    watchSpeed(since, took);
    if (document.readyState === "complete") pace?.frame(now);
  }

  const mostGrains = snow?.grains.limit ?? 0;
  const fewGrains = Math.round(mostGrains * 0.25);

  /** Playing goes with moving: not while a dialog is open or the tab is hidden. What was made in play goes when
   *  playing is switched off. */
  function followPlay() {
    if (!snow) return;
    snow.setPlaying(play && !tooSlowToPlay && moving());
    if (!play || (tooSlowToPlay && !trying)) snow.tidy();
  }

  function setPlay(on: boolean) {
    if (on === play || destroyed) return;
    play = on;
    followPlay();
    if (!frame) draw(0);
  }

  /** Slow frames in a row: fewer things, then none that move. */
  function watchSpeed(since: number, took: number) {
    if (frames < 30) return; // the page itself is still arriving
    // without a count of the frames, a long time between two is all there is to go by
    slow = took > limits.frame_ms || (!pace && since > 45 && since < 1000) ? slow + 1 : Math.max(0, slow - 2);
    if (slow < SLOW_FRAMES) return;
    slow = 0;
    pace?.forget();
    if (snow?.playing) {
      if (snow.grains.limit > fewGrains) snow.grains.limit = fewGrains;
      else {
        tooSlowToPlay = true;
        followPlay();
      }
      return;
    }
    quality *= 0.6;
    if (quality < 0.3) {
      setMode("still");
      options.onSlow?.();
    }
  }

  /** The page gets too few frames: one step down, which can be taken back. Snow that lies costs next to nothing, so
   *  playing is only looked at when somebody just played. */
  function tryLess(): Step | null {
    slow = 0;
    if (snow?.playing && snow.playedAgo < JUST_PLAYED) {
      if (snow.grains.limit > fewGrains) {
        snow.grains.limit = fewGrains;
        return { keep() {}, undo: () => void (snow.grains.limit = mostGrains) };
      }
      const play = (without: boolean, sure: boolean) => {
        tooSlowToPlay = without;
        trying = !sure;
        followPlay();
      };
      play(true, false);
      return { keep: () => play(true, true), undo: () => play(false, true) };
    }
    const before = quality;
    quality *= 0.6;
    if (quality >= 0.3) return { keep() {}, undo: () => void (quality = before) };
    setMode("still");
    options.onSlow?.();
    return null;
  }

  /** The still picture: drawn when something changed, by a short timer, never by a running loop. */
  function wake() {
    if (timer || destroyed || document.hidden || mode !== "still") return;
    timer = window.setTimeout(() => {
      timer = 0;
      if (destroyed || document.hidden || mode !== "still") return;
      view = options.view();
      const now = performance.now();
      if (keepUp(now, 6)) draw(0);
      if (mapping || surfacesChanged) wake();
      else if (mapDue) timer = window.setTimeout(() => ((timer = 0), wake()), Math.max(16, mapDue - now));
    }, 16);
  }

  function start() {
    pace?.disturb();
    followPlay();
    if (moving()) {
      if (!frame) {
        last = performance.now();
        frame = requestAnimationFrame(loop);
      }
    } else if (frame) {
      cancelAnimationFrame(frame);
      frame = 0;
      snow?.keep();
    }
    if (mode === "still") {
      snow?.settle();
      particles = [];
      surfacesChanged = true;
      wake();
    }
  }

  function setMode(next: Mode) {
    if (next === mode || destroyed) return;
    mode = next;
    slow = 0;
    pace?.forget();
    if (next === "on") {
      quality = Math.max(quality, 0.6);
      tooSlowToPlay = false;
      if (snow) snow.grains.limit = mostGrains;
    }
    start();
  }

  function resize() {
    if (destroyed) return;
    const before = dpr;
    measure();
    if (dpr !== before) paintSprites();
    surfacesChanged = true;
    mapDue = performance.now();
    mapping = null;
    if (!frame) draw(0);
    wake();
  }

  function repaint() {
    if (destroyed) return;
    paintSprites();
    if (quiet) dress(quiet);
    if (!frame) draw(0);
  }

  const onVisible = () => start();
  const onBusy = () => pace?.disturb();
  const onScroll = () => {
    onBusy();
    if (mode === "still") {
      // the settled layer moves with its card at once
      view = options.view();
      for (const ledge of ledges) place(ledge, ledge.el.getBoundingClientRect());
      draw(0);
      wake();
    } else mapDue ||= performance.now() + MAP_EVERY_MS; // something inside the page may have scrolled
  };
  const pages = new MutationObserver((changes) => {
    if (changes.some((change) => !isOurs(change))) pageChanged();
  });

  measure();
  paintSprites();
  pages.observe(root, { childList: true, subtree: true, characterData: true, attributeFilter: [SURFACE, "dir"] });
  document.addEventListener("visibilitychange", onVisible);
  window.addEventListener("scroll", onScroll, { passive: true, capture: true });
  if (pace) for (const name of TYPING) window.addEventListener(name, onBusy, { passive: true, capture: true });
  start();

  return {
    setMode,
    setPlay,
    repaint,
    resize,
    stats: () => ({
      running: frame !== 0,
      frames,
      cost,
      particles: particles.length,
      surfaces: ledges.length,
      snow: snow && {
        depth: snow.depth,
        playing: snow.playing,
        balls: snow.balls.length,
        grains: snow.grains.all.length,
      },
    }),
    destroy() {
      destroyed = true;
      if (frame) cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      window.clearTimeout(frosting);
      frame = timer = frosting = 0;
      toFrost.clear();
      snow?.destroy();
      pages.disconnect();
      dialogs.stop();
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("scroll", onScroll, { capture: true });
      for (const name of TYPING) window.removeEventListener(name, onBusy, { capture: true });
      for (const frost of frosts.values()) frost.canvas.remove();
      frosts.clear();
      particles = [];
      ledges = [];
      quiet = mapping = null;
      canvas.width = canvas.height = 0;
    },
  };
}

/** A change made by the frost's own canvases. */
function isOurs(change: MutationRecord): boolean {
  if (change.type !== "childList") return false;
  const nodes = [...change.addedNodes, ...change.removedNodes];
  return nodes.length > 0 && nodes.every((node) => node instanceof Element && node.hasAttribute("data-effect-canvas"));
}

/** Whether `box` lies within `kept`, give or take `room`. */
export function within(box: Box, kept: Box, room: number): boolean {
  return (
    box.x >= kept.x - room &&
    box.y >= kept.y - room &&
    box.x + box.w <= kept.x + kept.w + room &&
    box.y + box.h <= kept.y + kept.h + room
  );
}
