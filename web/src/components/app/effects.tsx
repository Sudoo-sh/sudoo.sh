// The extra effects' components (docs/DESIGN.md, Motion, "Extra effects"; lib/effects.ts is the script side and
// styles/_effects.scss the CSS side). Each one draws the plain version when the panel's effects are off
// (PANEL_EFFECTS) or the device asks for reduced motion, and only transform, opacity and a small blur move.

import { ArrowRight, Plus } from "lucide-react";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type AnimationEvent as ReactAnimationEvent,
  type CSSProperties,
  type ElementType,
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  type ReactNode,
} from "react";
import { Link } from "react-router";
import { cn } from "@/lib/utils";
import { effectsOn, rollDigits, useEffectsOn, type RolledDigit } from "@/lib/effects";
import { DURATION } from "@/lib/motion";
import { AnimatedNumber } from "./motion";

// ---------------------------------------------------------------- a label that changes state

/** A label that changes state in place ("Restart", "Restarting…", "Restarted"): the old words leave upwards, softly
 *  blurred, while the new ones come up from below. `reserve` lists every label it may show, so it keeps the room of
 *  the longest and the button around it never changes size. Reduced motion or effects off: the new label at once. */
export function TextSwap({ text, reserve, className }: { text: string; reserve?: string[]; className?: string }) {
  const animate = useEffectsOn();
  const [shown, setShown] = useState(text);
  const [generation, setGeneration] = useState(0);
  const [leaving, setLeaving] = useState<{ text: string; key: number } | null>(null);
  if (text !== shown) {
    setLeaving(animate ? { text: shown, key: generation } : null);
    setShown(text);
    setGeneration(generation + 1);
  }
  useEffect(() => {
    if (!leaving) return;
    const timer = window.setTimeout(() => setLeaving(null), DURATION.surface);
    return () => window.clearTimeout(timer);
  }, [leaving]);
  return (
    <span className={cn("text-swap", className)}>
      {reserve?.map((label) => (
        <span key={`r-${label}`} className="text-swap-sizer" aria-hidden="true">
          {label}
        </span>
      ))}
      {leaving && (
        <span key={`l-${leaving.key}`} className="text-swap-item" data-state="leaving" aria-hidden="true">
          {leaving.text}
        </span>
      )}
      <span
        key={`s-${generation}`}
        className="text-swap-item"
        data-state={generation > 0 && animate ? "entering" : undefined}
      >
        {shown}
      </span>
    </span>
  );
}

/** True for `hold` ms after a new successful outcome arrives (`id`: the job that ended, `ok`: it succeeded), so a
 *  button can say "Restarted" for a moment; never for a failure, and once per outcome. */
export function useDone(id: string | null | undefined, ok: boolean, hold = 1600): boolean {
  const [done, setDone] = useState<string | null>(null);
  const seen = useRef<string | null>(null);
  useEffect(() => {
    if (!id || id === seen.current) return;
    seen.current = id;
    if (ok) setDone(id);
  }, [id, ok]);
  useEffect(() => {
    if (!done) return;
    const timer = window.setTimeout(() => setDone(null), hold);
    return () => window.clearTimeout(timer);
  }, [done, hold]);
  return done !== null && done === id;
}

// ---------------------------------------------------------------- a number rolling to its new value

type Rolled = { text: string; value: number; digits: RolledDigit[]; generation: number };

/** A figure whose digits roll to the new value: only the digits that changed, up when it grew and down when it
 *  shrank (a dashboard's counters, processor and memory). `from` given: the first value pops in digit by digit. The
 *  whole value is read out once; the rolling digits are hidden from screen readers. Effects off: the gliding
 *  AnimatedNumber; reduced motion: the new value at once. */
export function RollingNumber({
  value,
  format = (n) => n.toFixed(0),
  from,
}: {
  value: number;
  format?: (n: number) => string;
  from?: number;
}) {
  const animate = useEffectsOn();
  const text = format(value);
  const last = useRef<Rolled | null>(null);
  if (!last.current)
    last.current = {
      text,
      value,
      digits: rollDigits(from === undefined ? text : "", text, from === undefined ? 0 : 1),
      generation: 0,
    };
  else if (last.current.text !== text)
    last.current = {
      text,
      value,
      digits: rollDigits(last.current.text, text, Math.sign(value - last.current.value)),
      generation: last.current.generation + 1,
    };
  if (!animate) return <AnimatedNumber value={value} format={format} from={from} />;
  const { digits, generation } = last.current;
  return (
    <span className="num roll-number">
      <span className="sr-only">{text}</span>
      <span className="roll" aria-hidden="true">
        {digits.map((digit, i) => {
          const place = digits.length - i; // counted from the right, where the units stay
          return (
            <span key={place} className="roll-slot">
              {digit.roll && digit.was && (
                <span key={`w${generation}`} className="roll-was" data-roll={digit.roll}>
                  {digit.was}
                </span>
              )}
              <span
                key={digit.roll ? `d${generation}` : "d"}
                className="roll-digit"
                data-roll={digit.roll ?? undefined}
                style={{ "--place": Math.min(i, 6) } as CSSProperties}
              >
                {digit.char}
              </span>
            </span>
          );
        })}
      </span>
    </span>
  );
}

// ---------------------------------------------------------------- a heading coming in word by word

/** A heading of a rare screen (sign-in, first run) that comes in word by word, each rising out of a soft blur. It is
 *  read out whole; effects off: the plain text. */
export function TextReveal({ text }: { text: string }) {
  const animate = useEffectsOn();
  const [shown, setShown] = useState(false);
  if (!animate || shown) return <>{text}</>;
  const words = text.split(/\s+/).filter(Boolean);
  // once the last word is in, the title is plain text again: copied, searched and wrapped like any other
  const ended = (event: ReactAnimationEvent) => {
    if ((event.target as HTMLElement).dataset.last !== undefined) setShown(true);
  };
  return (
    <span className="text-reveal" onAnimationEnd={ended}>
      <span className="sr-only">{text}</span>
      <span className="text-reveal-words" aria-hidden="true">
        {words.map((word, i) => (
          <span key={i}>
            {i > 0 && " "}
            <span
              className="text-reveal-word"
              data-last={i === words.length - 1 ? "" : undefined}
              style={{ "--word": Math.min(i, 12) } as CSSProperties}
            >
              {word}
            </span>
          </span>
        ))}
      </span>
    </span>
  );
}

/** A title that is given as anything: plain words come in as TextReveal does, the rest (names with tags, links) is
 *  shown as it is. Another title in the same place comes in anew. */
export function RevealTitle({ children }: { children: ReactNode }) {
  return typeof children === "string" ? <TextReveal key={children} text={children} /> : <>{children}</>;
}

let pageTitle: string | null = null;

/** The title of a page, on arrival only: a page that draws its title again (its data came, another tab of it opened)
 *  shows the same words at once. */
export function PageTitle({ children }: { children: ReactNode }) {
  const text = typeof children === "string" ? children : null;
  const [now, setNow] = useState(() => ({ text, again: text !== null && pageTitle === text }));
  if (text !== now.text) setNow({ text, again: false });
  useEffect(() => {
    pageTitle = text;
    return () => {
      pageTitle = null;
    };
  }, [text]);
  return now.again ? <>{children}</> : <RevealTitle>{children}</RevealTitle>;
}

/** The steps of a flow in one place (a dialog with several steps): the next one comes in from the side it lies on,
 *  as on the sign-in page, and going back brings the one before from the other side. `order` says which is further
 *  on. The first one is simply there: the dialog around it already comes in. */
export function StepIn({
  step,
  order,
  className,
  children,
}: {
  step: string | number;
  order: number;
  className?: string;
  children: ReactNode;
}) {
  const [now, setNow] = useState<{ step: string | number; order: number; from?: "forward" | "back" }>({ step, order });
  if (step !== now.step) setNow({ step, order, from: order < now.order ? "back" : "forward" });
  return (
    <div key={step} className={cn("step-in", className)} data-from={now.from} data-step={step}>
      {children}
    </div>
  );
}

// ---------------------------------------------------------------- shimmer on words of something running

/** Words of something running right now ("Installing modules"): a soft light sweeps across them in the reading
 *  direction. `organic`: a slower, uneven sweep of two lights for long waits (an instance being created). Effects
 *  off or reduced motion: the plain words. */
export function ShimmerText({
  children,
  organic,
  className,
}: {
  children: ReactNode;
  organic?: boolean;
  className?: string;
}) {
  return (
    <span className={cn("shimmer-text", className)} data-organic={organic || undefined}>
      {children}
    </span>
  );
}

// ---------------------------------------------------------------- "Learn more"

/** A link to the help pages: under the pointer its arrow slides on and its underline draws in from the start of the
 *  words (the right in Arabic, where the arrow turns round). */
export function LearnMore({
  to,
  children,
  onClick,
  className,
}: {
  to: string;
  children: ReactNode;
  onClick?: () => void;
  className?: string;
}) {
  return (
    <Link to={to} viewTransition onClick={onClick} className={cn("learn-more", className)}>
      <span className="learn-more-text">{children}</span>
      <ArrowRight className="learn-more-arrow flip-rtl" aria-hidden="true" />
    </Link>
  );
}

// ---------------------------------------------------------------- skeleton, then the content

/** The skeleton while `loading`, then the content revealing itself (fading in out of a little blur). Content that
 *  was there from the start (nothing was waited for) shows plainly. */
export function SkeletonReveal({
  loading,
  skeleton,
  children,
  as: Tag = "span",
}: {
  loading: boolean;
  skeleton: ReactNode;
  children: ReactNode;
  as?: ElementType;
}) {
  const waited = useRef(loading);
  if (loading) waited.current = true;
  if (loading) return <>{skeleton}</>;
  if (!waited.current) return <>{children}</>;
  return <Tag className="skeleton-reveal">{children}</Tag>;
}

// ---------------------------------------------------------------- a search field cleared

const ARABIC = /\p{Script=Arabic}/u;
/** The first letter of a text, which sets the order its pieces are laid out in (Latin words keep their order in an
 *  Arabic page, Arabic words theirs in an English one). */
const FIRST_LETTER = /\p{L}/u;
const RIGHT_TO_LEFT = /[\p{Script=Arabic}\p{Script=Hebrew}]/u;

/** For a search field: when its words are cleared at once (Escape, the clear button), they dissolve where they
 *  stood instead of vanishing: each letter (each word in Arabic, whose letters join) drifts up a little, blurs and
 *  fades. Nothing for a single letter deleted, nor with the effects off or reduced motion. Returns the input's ref
 *  (`input`: the field's own ref, when it already has one). */
export function useClearDissolve<T extends HTMLInputElement>(value: string, existing?: RefObject<T | null>) {
  const own = useRef<T>(null);
  const input = existing ?? own;
  const before = useRef(value);
  useLayoutEffect(() => {
    const was = before.current;
    before.current = value;
    const field = input.current;
    if (!field || value !== "" || was.length < 2 || !effectsOn()) return;
    dissolve(field, was);
  }, [value]);
  return input;
}

function dissolve(field: HTMLInputElement, text: string) {
  const parent = field.parentElement;
  if (!parent) return;
  const style = getComputedStyle(field);
  const rtl = style.direction === "rtl";
  const ghost = document.createElement("span");
  ghost.className = "dissolve";
  ghost.setAttribute("aria-hidden", "true");
  // each piece is a box of its own, which the page's direction would line up: lay them out in the text's own order
  const letter = text.match(FIRST_LETTER)?.[0];
  ghost.dir = (letter ? RIGHT_TO_LEFT.test(letter) : rtl) ? "rtl" : "ltr";
  ghost.style.font = style.font;
  ghost.style.letterSpacing = style.letterSpacing;
  const parts = ARABIC.test(text) ? text.split(/(\s+)/) : [...text];
  for (const part of parts.slice(0, 80)) {
    const piece = document.createElement("span");
    piece.className = "dissolve-char";
    piece.textContent = part;
    ghost.append(piece);
  }
  parent.append(ghost);
  // where the field's words stood: its box, inside its padding, measured from the box the ghost is placed in
  const box = field.getBoundingClientRect();
  const frame = (ghost.offsetParent ?? parent).getBoundingClientRect();
  const start = parseFloat(rtl ? style.paddingRight : style.paddingLeft) || 0;
  ghost.style.top = `${box.top - frame.top}px`;
  ghost.style.height = `${box.height}px`;
  if (rtl) ghost.style.right = `${frame.right - box.right + start}px`;
  else ghost.style.left = `${box.left - frame.left + start}px`;
  const pieces = [...ghost.children] as HTMLElement[];
  const flights = pieces.map((piece, i) =>
    piece.animate(
      [
        { opacity: 1, transform: "translate(0, 0)", filter: "blur(0)" },
        {
          opacity: 0,
          transform: `translate(${(Math.random() - 0.5) * 10}px, ${-6 - Math.random() * 8}px) scale(0.9)`,
          filter: "blur(4px)",
        },
      ],
      { duration: 380, delay: Math.min(i, 24) * 10, easing: "cubic-bezier(0.23, 1, 0.32, 1)", fill: "both" },
    ),
  );
  // the field's hint waits until the words have gone, so the two are not seen on top of each other
  field.dataset.dissolving = "";
  void Promise.allSettled(flights.map((flight) => flight.finished)).then(() => {
    ghost.remove();
    delete field.dataset.dissolving;
  });
}

// ---------------------------------------------------------------- a 3D tilt under the pointer

const FINE_POINTER = "(hover: hover) and (pointer: fine)";

/** A card that tilts a little towards the pointer (at most 6 degrees), lifted as cards that open something are;
 *  only with a real pointer, the effects on and no reduced motion. Returns the card's ref. Only transform moves,
 *  written on the card itself once a frame (no re-render). */
export function useTilt<T extends HTMLElement>(max = 6) {
  const node = useRef<T>(null);
  const animate = useEffectsOn();
  useEffect(() => {
    const card = node.current;
    if (!card || !animate || !window.matchMedia?.(FINE_POINTER).matches) return;
    let frame = 0;
    const move = (event: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const box = card.getBoundingClientRect();
        if (!box.width || !box.height) return;
        const x = (event.clientX - box.left) / box.width - 0.5;
        const y = (event.clientY - box.top) / box.height - 0.5;
        card.style.transform = `perspective(800px) rotateX(${(-y * max).toFixed(2)}deg) rotateY(${(x * max).toFixed(2)}deg) translateY(var(--lift))`;
      });
    };
    const leave = () => {
      cancelAnimationFrame(frame);
      card.style.transform = "";
    };
    card.dataset.tilt = "";
    card.addEventListener("pointermove", move);
    card.addEventListener("pointerleave", leave);
    return () => {
      leave();
      delete card.dataset.tilt;
      card.removeEventListener("pointermove", move);
      card.removeEventListener("pointerleave", leave);
    };
  }, [animate, max]);
  return node;
}

// ---------------------------------------------------------------- a "+" that opens into its choices

export type PlusMenuItem = { key: string; label: string; to: string; icon: ReactNode };

/** How long the pointer rests on the "+" before it opens, and how long it may be away before the menu closes: short
 *  enough to feel immediate, long enough that passing over it, or slipping off the edge for a moment, does nothing. */
export const PLUS_OPEN_DELAY = 120;
export const PLUS_CLOSE_DELAY = 300;

/** A round "+" that opens upwards into its choices: they flow out of it as one soft shape (a gooey blur on the shapes
 *  only, never on the words) while the "+" turns into a "×". It opens under a mouse that rests on it and closes when
 *  the mouse has left it and its choices for a moment; a press (or a tap, or Enter) opens and closes it too. Escape,
 *  a press outside or the keyboard focus leaving it close it; closed, its choices are out of the keyboard's way. The
 *  open choices, the gaps between them and their words are one area: the pointer never reaches the page under them. */
export function PlusMenu({
  label,
  items,
  tour,
  className,
}: {
  label: string;
  items: PlusMenuItem[];
  tour?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const id = useId().replace(/:/g, "");
  const wait = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
  }, []);
  const later = useCallback(
    (next: boolean, ms: number) => {
      wait();
      timer.current = setTimeout(() => {
        timer.current = null;
        setOpen(next);
      }, ms);
    },
    [wait],
  );
  const close = useCallback(
    (focus: boolean) => {
      wait();
      setOpen(false);
      if (focus) trigger.current?.focus();
    },
    [wait],
  );
  useEffect(() => wait, [wait]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) close(false);
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open, close]);
  // only a mouse (or a pen) hovers: a finger's tap is a press, and a press toggles
  const hovering = (event: ReactPointerEvent) => event.pointerType === "mouse" || event.pointerType === "pen";
  return (
    <div
      className={cn("plus-menu", className)}
      ref={box}
      data-open={open || undefined}
      style={{ "--count": items.length } as CSSProperties}
      onPointerEnter={(event) => {
        if (!hovering(event)) return;
        if (open) wait();
        else later(true, PLUS_OPEN_DELAY);
      }}
      onPointerLeave={(event) => {
        if (!hovering(event)) return;
        if (open) later(false, PLUS_CLOSE_DELAY);
        else wait();
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.stopPropagation();
          close(true);
        }
      }}
      onBlur={(event) => {
        if (open && !event.currentTarget.contains(event.relatedTarget as Node | null) && event.relatedTarget)
          close(false);
      }}
    >
      <svg className="plus-menu-defs" width="0" height="0" aria-hidden="true" focusable="false">
        <filter id={`goo-${id}`}>
          <feGaussianBlur in="SourceGraphic" stdDeviation="5" result="blur" />
          <feColorMatrix in="blur" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 18 -8" result="goo" />
          <feComposite in="SourceGraphic" in2="goo" operator="atop" />
        </filter>
      </svg>
      <span className="plus-menu-shapes" style={{ filter: `url(#goo-${id})` }} aria-hidden="true">
        <span className="plus-menu-shape" />
        {items.map((item, i) => (
          <span key={item.key} className="plus-menu-shape" style={{ "--i": i + 1 } as CSSProperties} />
        ))}
      </span>
      <button
        ref={trigger}
        type="button"
        className="plus-menu-trigger"
        aria-label={label}
        title={label}
        aria-expanded={open}
        aria-controls={`plus-${id}`}
        data-tour={tour}
        onClick={() => {
          wait();
          setOpen(!open);
        }}
      >
        <Plus aria-hidden="true" />
      </button>
      <ul id={`plus-${id}`} className="plus-menu-list" inert={!open}>
        {items.map((item, i) => (
          <li key={item.key} style={{ "--i": i + 1 } as CSSProperties}>
            <Link
              to={item.to}
              viewTransition
              className="plus-menu-item"
              tabIndex={open ? 0 : -1}
              onClick={() => close(false)}
            >
              <span className="plus-menu-label">{item.label}</span>
              <span className="plus-menu-icon" aria-hidden="true">
                {item.icon}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- a stack of cards

/** The newest few things of a kind (backups) as a small stack of cards, the newest on top; under the pointer or the
 *  keyboard focus the stack fans out towards the start of the line so each can be read. */
export function CardStack({
  items,
  label,
  max = 3,
}: {
  items: { key: string; content: ReactNode }[];
  label: string;
  max?: number;
}) {
  const shown = items.slice(0, max);
  return (
    <ul className="card-stack" aria-label={label} tabIndex={0} style={{ "--count": shown.length } as CSSProperties}>
      {shown.map((item, i) => (
        <li
          key={item.key}
          className="card-stack-item"
          style={{ "--depth": i, zIndex: shown.length - i } as CSSProperties}
        >
          {item.content}
        </li>
      ))}
    </ul>
  );
}

// ---------------------------------------------------------------- a burst on a star

/** The burst around a star turned on (a project pinned): a ring and six sparks, once. Give it a new `key` for each
 *  press; nothing with the effects off. */
export function LikeBurst() {
  const animate = useEffectsOn();
  if (!animate) return null;
  return (
    <span className="like-burst" aria-hidden="true">
      {Array.from({ length: 6 }, (_, i) => (
        <i key={i} style={{ "--spark": i } as CSSProperties} />
      ))}
    </span>
  );
}
