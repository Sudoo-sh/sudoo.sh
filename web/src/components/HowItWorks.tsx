// The sign-in page's other half: a short story of how a change travels (push to a branch, a test copy is built,
// review on staging, live after a backup), for the panel's staff and for client accounts alike. Drawn with a small
// inline SVG and the stylesheet (no library, no picture to download, nothing the strict CSP refuses); it loads after
// the form (pages/Login.tsx imports it lazily), steps on by itself, waits while a pointer or the keyboard is on it,
// and stands still, every step shown, with reduced motion or on a narrow screen (a strip under the form there).

import { useEffect, useRef, useState } from "react";
import { Mark } from "@/components/app/Brand";
import { useT } from "@/i18n";
import auth from "@/i18n/auth";
import { NARROW, useMedia } from "@/lib/media";
import { useReducedMotion } from "@/lib/motion";

/** How long each step is shown before the next one. */
export const STORY_STEP_MS = 3600;
export const STORY_STEPS = 4;

/** The step after `step`, back to the first after the last. */
export const nextStep = (step: number) => (step + 1) % STORY_STEPS;

export interface StoryCompany {
  name: string | null;
  logo_url: string | null;
}

export default function HowItWorks({ company }: { company?: StoryCompany | null }) {
  const all = useT(auth);
  const t = all.story;
  const reduced = useReducedMotion();
  const narrow = useMedia(NARROW);
  const fine = useMedia("(pointer: fine)");
  const still = reduced || narrow; // nothing moves: every step is shown at once
  const [step, setStep] = useState(0);
  const [held, setHeld] = useState(false); // a pointer or the keyboard is on the story: it waits
  const frame = useRef(0);
  useEffect(() => {
    if (still || held) return;
    const timer = setTimeout(() => setStep(nextStep), STORY_STEP_MS);
    return () => clearTimeout(timer);
  }, [still, held, step]);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);
  const shown = still ? STORY_STEPS - 1 : step;
  const name = company?.name || null;
  // a little depth: the cards lean toward the pointer (a real mouse only, never with reduced motion)
  const lean = (event: React.PointerEvent<HTMLElement>) => {
    if (still || !fine) return;
    const box = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width - 0.5) * 2;
    const y = ((event.clientY - box.top) / box.height - 0.5) * 2;
    const target = event.currentTarget;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      target.style.setProperty("--px", x.toFixed(3));
      target.style.setProperty("--py", y.toFixed(3));
    });
  };
  return (
    <section
      className="auth-story"
      aria-labelledby="story-title"
      data-motion={still ? "static" : "play"}
      data-step={shown}
      data-held={held || undefined}
      onPointerEnter={() => setHeld(true)}
      onPointerLeave={(e) => {
        setHeld(false);
        e.currentTarget.style.setProperty("--px", "0");
        e.currentTarget.style.setProperty("--py", "0");
      }}
      onPointerMove={lean}
      onFocus={() => setHeld(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setHeld(false);
      }}
    >
      <div className="story-brand">
        {name && company?.logo_url ? (
          <img src={company.logo_url} alt="" className="story-logo" />
        ) : (
          <span className="mark">
            <Mark size={28} />
          </span>
        )}
        <span>
          <span className="story-brand-name">{name ?? "Sudoo.sh"}</span>
          <span className="story-tagline">{all.login.tagline}</span>
        </span>
      </div>
      <header className="story-head">
        <h2 id="story-title">{t.title}</h2>
        <p>{t.text}</p>
      </header>
      <div className="story-deck" aria-hidden="true">
        {t.steps.map((s, i) => (
          <div key={s.title} className="story-card" data-pos={(i - shown + STORY_STEPS) % STORY_STEPS}>
            <div className="story-card-head">
              <span className="story-card-num">{String(i + 1).padStart(2, "0")}</span>
              <span className="story-card-title">{s.title}</span>
            </div>
            <Scene index={i} />
            <p className="story-card-text">{s.text}</p>
          </div>
        ))}
      </div>
      <ol className="story-steps" aria-label={t.label}>
        {t.steps.map((s, i) => {
          const state = still || i < shown ? "done" : i === shown ? "active" : "next";
          const inside = (
            <>
              <span className="story-bar" aria-hidden="true">
                {state === "active" && <span className="story-timer" key={shown} />}
              </span>
              <span className="story-num">{i + 1}</span>
              <span className="story-words">
                <span className="story-title">{s.title}</span>
              </span>
            </>
          );
          return (
            <li key={s.title} data-state={state}>
              {still ? (
                <div className="story-step">{inside}</div>
              ) : (
                <button
                  type="button"
                  className="story-step"
                  aria-current={i === shown ? "step" : undefined}
                  aria-label={`${t.stepOf(i + 1, STORY_STEPS)}: ${s.title}`}
                  onClick={() => setStep(i)}
                >
                  {inside}
                </button>
              )}
            </li>
          );
        })}
      </ol>
      {name && <p className="story-foot">{t.poweredBy}</p>}
    </section>
  );
}

/** One step's picture; the stylesheet plays its small movement when its card comes to the front. */
function Scene({ index }: { index: number }) {
  return (
    <svg viewBox="0 0 360 200" className="story-svg" focusable="false">
      {SCENES[index]}
    </svg>
  );
}

/** The four pictures, one per step. */
const SCENES = [
  // 1. push: a branch leaves main, and a new commit arrives on it
  <g className="scene" data-scene="0">
    <g className="flow">
      <path className="line soft" d="M30 140 H330" />
      <path className="line brand" d="M120 140 C150 140 150 80 185 80 H300" />
      <circle className="node soft" cx="60" cy="140" r="8" />
      <circle className="node soft" cx="120" cy="140" r="8" />
      <circle className="node soft" cx="250" cy="140" r="8" />
      <circle className="node brand" cx="200" cy="80" r="8" />
      <circle className="node brand fill pop" cx="262" cy="80" r="10" />
      <path className="arrow rise" d="M262 60 V30 M250 42 L262 30 L274 42" />
    </g>
  </g>,
  // 2. build: the layers of a new Odoo stack up while the bar fills
  <g className="scene" data-scene="1">
    <rect className="frame" x="110" y="28" width="140" height="118" rx="14" />
    <rect className="layer l1" x="128" y="104" width="104" height="24" rx="6" />
    <rect className="layer l2" x="128" y="74" width="104" height="24" rx="6" />
    <rect className="layer l3" x="128" y="44" width="104" height="24" rx="6" />
    <rect className="track" x="110" y="164" width="140" height="8" rx="4" />
    <rect className="fill-bar" x="110" y="164" width="140" height="8" rx="4" />
  </g>,
  // 3. review: the staging copy in a window, the checks tick one by one
  <g className="scene" data-scene="2">
    <rect className="frame" x="60" y="26" width="240" height="148" rx="14" />
    <path className="line soft" d="M60 54 H300" />
    <circle className="dot-soft" cx="80" cy="40" r="4" />
    <circle className="dot-soft" cx="94" cy="40" r="4" />
    <circle className="dot-soft" cx="108" cy="40" r="4" />
    <rect className="pill" x="236" y="33" width="50" height="14" rx="7" />
    <g className="check c1">
      <circle cx="92" cy="86" r="9" />
      <path d="M87.5 86 L91 89.5 L97 82.5" />
    </g>
    <rect className="text-line" x="112" y="82" width="120" height="8" rx="4" />
    <g className="check c2">
      <circle cx="92" cy="116" r="9" />
      <path d="M87.5 116 L91 119.5 L97 112.5" />
    </g>
    <rect className="text-line" x="112" y="112" width="150" height="8" rx="4" />
    <g className="check c3">
      <circle cx="92" cy="146" r="9" />
      <path d="M87.5 146 L91 149.5 L97 142.5" />
    </g>
    <rect className="text-line" x="112" y="142" width="96" height="8" rx="4" />
  </g>,
  // 4. live: a backup first (the shield), then production goes live
  <g className="scene" data-scene="3">
    <g className="first">
      <path className="shield" d="M96 46 L136 60 V96 C136 122 118 138 96 148 C74 138 56 122 56 96 V60 Z" />
      <path className="shield-check" d="M80 96 L92 108 L114 84" />
    </g>
    <path className="line soft dash" d="M150 98 H206" />
    <g className="then">
      <circle className="live-ring" cx="262" cy="98" r="42" />
      <circle className="live" cx="262" cy="98" r="34" />
      <path className="live-mark" d="M246 98 L258 110 L280 86" />
    </g>
  </g>,
];
