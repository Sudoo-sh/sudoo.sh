// The effect that shows on the panel's pages. Loaded only while one is turned on and the person has not turned
// effects off (components/VisualEffects.tsx); when it goes, nothing of it stays.

import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { createEngine, type Engine } from "./engine";
import { brandColour, followTheme, loadImages, pageArea, pageTheme, snowedHere } from "./run";
import { setEffectShowing } from "./surfaces";
import type { CurrentEffect, Mode } from "./types";

interface Props {
  revision: string;
  still: boolean;
  /** the panel and the person allow playing with the snow, where the effect has it */
  play: boolean;
}

export default function VisualEffect({ revision, still, play }: Props) {
  const { data } = useQuery({
    queryKey: ["visual-effects", "current", revision],
    queryFn: () => api.get<CurrentEffect>("/visual-effects/current"),
    staleTime: Infinity,
    retry: false,
  });
  return data ? <Drawing current={data} mode={still ? "still" : "on"} play={play} /> : null;
}

function Drawing({ current, mode, play }: { current: CurrentEffect; mode: Mode; play: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const engine = useRef<Engine | null>(null);
  const wanted = useRef({ mode, play });
  wanted.current = { mode, play };

  useEffect(() => {
    const canvas = ref.current;
    const root = canvas?.closest<HTMLElement>(".main");
    if (!canvas || !root) return;
    let gone = false;
    let stop = () => {};
    const fit = () => {
      for (const [side, pixels] of Object.entries(pageArea(root))) canvas.style.setProperty(side, `${pixels}px`);
    };
    void loadImages(current.images).then((images) => {
      if (gone) return;
      fit();
      const running = createEngine({
        canvas,
        root,
        images,
        view: () => ({
          x: canvas.offsetLeft,
          y: canvas.offsetTop,
          w: canvas.offsetWidth,
          h: canvas.offsetHeight,
        }),
        effect: current.effect,
        strength: current.strength,
        limits: current.limits,
        theme: pageTheme,
        mode: wanted.current.mode,
        play: wanted.current.play,
        snowed: snowedHere,
        brand: brandColour,
      });
      engine.current = running;
      setEffectShowing(true);
      const resized = () => {
        fit();
        running.resize();
      };
      const sizes = new ResizeObserver(resized);
      sizes.observe(canvas.parentElement ?? root);
      window.addEventListener("resize", resized);
      const unfollow = followTheme(running.repaint);
      stop = () => {
        sizes.disconnect();
        window.removeEventListener("resize", resized);
        unfollow();
        engine.current = null;
        setEffectShowing(false);
        running.destroy();
      };
    });
    return () => {
      gone = true;
      stop();
    };
  }, [current]);

  useEffect(() => engine.current?.setMode(mode), [mode]);
  useEffect(() => engine.current?.setPlay(play), [play]);

  return <canvas ref={ref} className="effect-canvas" aria-hidden data-effect-canvas="" />;
}
