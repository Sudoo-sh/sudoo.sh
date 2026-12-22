// A small live picture of an effect on a sample card, for the Plugins page. It moves for a few seconds when it comes
// into view and again under the pointer, then holds still, so nothing on the page moves for long by itself.

import { useEffect, useRef } from "react";
import { reducedMotion } from "@/lib/motion";
import { createEngine } from "./engine";
import { followTheme, loadImages, pageTheme } from "./run";
import { SURFACE } from "./surfaces";
import type { Effect } from "./types";

const MOVES_MS = 4800; // WCAG 2.2.2: what starts by itself and lasts longer needs a pause

interface Props {
  effect: Effect;
  images: Record<string, string>;
  strength: number;
}

export default function EffectPreview({ effect, images, strength }: Props) {
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const root = stage.current;
    const drawing = canvas.current;
    if (!root || !drawing) return;
    let gone = false;
    let stop: (() => void) | null = null;
    let starting = false;
    const begin = async () => {
      if (starting) return;
      starting = true;
      const pictures = await loadImages(images);
      if (gone) return;
      const still = reducedMotion();
      let hold = 0;
      const engine = createEngine({
        canvas: drawing,
        root,
        images: pictures,
        view: () => {
          const { left, top, width, height } = root.getBoundingClientRect();
          return { x: left, y: top, w: width, h: height };
        },
        effect,
        strength,
        crowd: 4,
        limits: { particles: 40, frame_ms: 4 },
        theme: pageTheme,
        mode: still ? "still" : "on",
      });
      const move = () => {
        if (still) return;
        window.clearTimeout(hold);
        engine.setMode("on");
        hold = window.setTimeout(() => engine.setMode("held"), MOVES_MS);
      };
      move();
      root.addEventListener("pointerenter", move);
      const sizes = new ResizeObserver(engine.resize);
      sizes.observe(root);
      const unfollow = followTheme(engine.repaint);
      stop = () => {
        window.clearTimeout(hold);
        root.removeEventListener("pointerenter", move);
        sizes.disconnect();
        unfollow();
        engine.destroy();
      };
    };
    const seen = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) void begin();
    });
    seen.observe(root);
    return () => {
      gone = true;
      seen.disconnect();
      stop?.();
    };
  }, [effect, images, strength]);
  return (
    <div ref={stage} className="effect-stage" aria-hidden data-effect-quiet="">
      <div className="card effect-sample" {...{ [SURFACE]: "frost" }}>
        <span className="effect-line" />
        <span className="effect-line short" />
      </div>
      <canvas ref={canvas} className="effect-stage-canvas" data-effect-canvas="" />
    </div>
  );
}
