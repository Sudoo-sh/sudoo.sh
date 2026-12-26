import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { useLocale, useT } from "@/i18n";
import tourWords from "@/i18n/tour";
import {
  PANEL_TOUR_DEF,
  PANEL_TOUR_ID,
  TOUR_RESTART_EVENT,
  mayAutoStartTour,
  place,
  pointsAtPlace,
  bringIntoView,
  settle,
  shouldStart,
  visibleSteps,
  type TourDef,
} from "@/lib/tour";
import { api } from "@/api/client";
import { keys } from "@/api/queries";
import type { Session } from "@/api/types";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "./app/overlay";
import { useMe } from "./Session";
import { useSaveTours } from "./useTours";
import { TourCard } from "./TourCard";

const targetOf = (name: string) => document.querySelector<HTMLElement>(`[data-tour="${name}"]`);
const isVisible = (name: string) => {
  const el = targetOf(name);
  return !!el && el.getClientRects().length > 0;
};
/** A dialog, drawer or menu of the page is open (not the tour's own): the tour waits. */
const overlayOpen = () =>
  [...document.querySelectorAll('[role="dialog"], [role="alertdialog"], [role="menu"]')].some(
    (el) => !el.hasAttribute("data-tour-popover"),
  );
const clearHighlight = () =>
  document.querySelectorAll("[data-tour-current]").forEach((el) => el.removeAttribute("data-tour-current"));

/** The id of the one tour that is open now. Set in the same step that opens it, so two starts cannot both pass. */
let running: string | null = null;
export const runningTour = () => running;

/** Whether this visit of the page came for one place of it. It stays so until the person goes to another page: Settings
 *  takes "focus" out of the address as soon as it has scrolled there. */
function useCameForPlace(): boolean {
  const location = useLocation();
  const points = pointsAtPlace(location);
  const [visit, setVisit] = useState({ pathname: location.pathname, points });
  if (visit.pathname !== location.pathname || (points && !visit.points))
    setVisit({ pathname: location.pathname, points });
  return visit.points;
}

/**
 * The first-visit tour of the panel's frame: one popover at a time, no dimming, Skip and Esc always work. It looks at
 * the screen again when the window or the language changes or a dialog opens: a step whose item is gone moves on, a
 * dialog hides the tour until it closes.
 *
 * It never takes the keyboard focus by itself (opening, or coming back after a dialog): it is announced politely, Tab
 * reaches its buttons, and F6 moves focus into it and back. When it ends with focus inside it, focus goes back to where
 * it came from; otherwise focus stays where the person left it.
 */
export function Tour({ def = PANEL_TOUR_DEF }: { def?: TourDef }) {
  const me = useMe();
  const t = useT(tourWords);
  const toast = useToast();
  const saveTours = useSaveTours();
  const client = useQueryClient();
  const tours = useRef(me.tours);
  tours.current = me.tours;
  const locale = useLocale();
  const [active, setActive] = useState(false);
  const [stepId, setStepId] = useState("");
  const [tick, setTick] = useState(0);
  const [paused, setPaused] = useState(false);
  const [at, setAt] = useState<{ left: number; top: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const mounted = useRef(true);
  // the step the page was last scrolled to (so a later scroll of the visitor's own is left alone)
  const brought = useRef<string | null>(null);
  /** Counts the times this tour's page or account went away: an answer that began before that is obsolete. */
  const life = useRef(0);
  const open = useRef(false);
  const welcomeSeen = me.tours.seen.includes(PANEL_TOUR_ID);
  // a page tour would scroll away from the place a link led to: it waits, unseen, for the next ordinary visit
  const cameForPlace = useCameForPlace();
  const held = cameForPlace && def.id !== PANEL_TOUR_ID;

  /** `asked`: the person asked for it (Help), so tips and "seen" do not count, and a screen too narrow says why. */
  const begin = useCallback(
    async (asked: boolean, cancelled: () => boolean = () => false): Promise<"started" | "retry" | "done"> => {
      const born = life.current;
      // this attempt is obsolete once the page or account it began on is gone, or its own effect was cleaned up
      const obsolete = () => !mounted.current || life.current !== born || cancelled();
      // ask the server again first: another browser, or the administrator's switch, may have changed things
      let fresh: Session;
      try {
        fresh = await api.get<Session>("/session");
      } catch {
        // cannot confirm the current switch: do not start from a possibly stale copy
        if (asked && !obsolete()) toast("error", tourWords[locale].checkFailed, tourWords[locale].checkFailedText);
        return "done";
      }
      // the answer came after the person left this page or changed account: publish nothing, start nothing
      if (obsolete()) return "done";
      client.setQueryData(keys.session, fresh);
      tours.current = fresh.tours;
      if (!tours.current.enabled) {
        if (asked) toast("info", tourWords[locale].off);
        return "done";
      }
      const shown = visibleSteps(def.steps, isVisible);
      if (asked && !shouldStart(shown, false, false)) {
        const w = tourWords[locale];
        if (def.id === PANEL_TOUR_ID) toast("info", w.narrowTitle, w.narrowText);
        else toast("info", w.nothingTitle, w.nothingText);
        return "done";
      }
      // one tour at a time (checked and taken in this one step, so two starts cannot both pass)
      if (running || document.querySelector("[data-tour-popover]")) return "done";
      if (!asked && !mayAutoStartTour(tours.current, def.id)) return "done";
      // targets not drawn yet (data still loading) or a dialog open: the first-visit check tries again shortly
      if (!shouldStart(shown, false, overlayOpen())) return "retry";
      running = def.id;
      open.current = true;
      opener.current = null;
      setStepId(shown[0]?.id ?? "");
      setAt(null);
      setActive(true);
      return "started";
    },
    [locale, toast, client, def],
  );

  const stop = useCallback(
    (seen: boolean) => {
      if (seen)
        void saveTours({ mark: [def.id] }).then((saved) => {
          if (!saved) toast("error", tourWords[locale].notSaved, tourWords[locale].notSavedText);
        });
      // focus goes back only from inside the tour (its own buttons, or reached with F6 or Tab)
      const inside = !!box.current?.contains(document.activeElement);
      clearHighlight();
      if (running === def.id) running = null;
      open.current = false;
      setActive(false);
      setPaused(false);
      const back = opener.current;
      opener.current = null;
      if (inside && back?.isConnected) back.focus();
    },
    [saveTours, toast, locale, def.id],
  );

  // leaving the page (or the panel) with a tour open: take its outline away, free the slot, give focus back
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      life.current += 1;
      if (open.current) {
        open.current = false;
        if (running === def.id) running = null;
        clearHighlight();
        const back = opener.current;
        opener.current = null;
        // the tour held the focus as it went away: the browser dropped it on the page
        const lost = !document.activeElement || document.activeElement === document.body;
        if (lost && back?.isConnected) back.focus();
      }
    };
  }, [def.id, me.user]);

  // the first visit: wait for the frame to draw, then decide. A page tour also waits for the welcome tour to be
  // seen (this runs again then), and tries a few times more while its items are still loading.
  useEffect(() => {
    if (held) return;
    let timer = 0;
    let tries = 0;
    let stale = false;
    const attempt = () => {
      void begin(false, () => stale).then((result) => {
        if (result === "retry" && !stale && mounted.current && ++tries < 5) timer = window.setTimeout(attempt, 1500);
      });
    };
    timer = window.setTimeout(attempt, 1200);
    return () => {
      stale = true;
      window.clearTimeout(timer);
    };
    // once per person (and when the welcome tour is done): a later language change must not start it
  }, [me.user, welcomeSeen, held]);

  // "Show the tour again" on the Help page
  useEffect(() => {
    const again = (event: Event) => {
      const wanted = (event as CustomEvent<string | undefined>).detail ?? PANEL_TOUR_ID;
      if (wanted === def.id) void begin(true);
    };
    window.addEventListener(TOUR_RESTART_EVENT, again);
    return () => window.removeEventListener(TOUR_RESTART_EVENT, again);
  }, [begin, def.id]);

  // look again when the window changes, anything scrolls, or the page's own elements change
  useEffect(() => {
    if (!active) return;
    let frame = 0;
    const later = () => {
      if (frame) return;
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        setTick((n) => n + 1);
      });
    };
    const watch = new MutationObserver((records) => {
      if (records.every((r) => box.current?.contains(r.target))) return;
      later();
    });
    // also attributes: a sidebar that goes from hidden to shown changes a class or attribute, not the tree
    watch.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["class", "style", "hidden", "aria-hidden", "data-state", "open"],
    });
    window.addEventListener("resize", later);
    window.addEventListener("scroll", later, true);
    return () => {
      watch.disconnect();
      window.removeEventListener("resize", later);
      window.removeEventListener("scroll", later, true);
      if (frame) window.cancelAnimationFrame(frame);
    };
  }, [active]);

  useLayoutEffect(() => {
    if (!active) {
      brought.current = null;
      return;
    }
    if (overlayOpen()) {
      clearHighlight();
      setPaused(true);
      return;
    }
    setPaused(false);
    const now = settle(def.steps, stepId, isVisible);
    if (!now) {
      stop(false);
      return;
    }
    if (now.id !== stepId) {
      setStepId(now.id);
      return;
    }
    clearHighlight();
    const step = now.steps.find((s) => s.id === stepId);
    const target = step?.target ? targetOf(step.target) : null;
    target?.setAttribute("data-tour-current", "");
    // a step further down the page: bring it into view once, when the step opens, and only when it is not on screen.
    // Not again when the page scrolls or changes: this effect also runs on every scroll, and pulling the page back to
    // the step each time would hold it still (a target taller than the screen is never fully on it).
    const box0 = target?.getBoundingClientRect();
    const stepKey = `${def.id}:${stepId}`;
    if (target && box0 && brought.current !== stepKey) {
      brought.current = stepKey;
      const how = bringIntoView(box0, window.innerHeight);
      if (how) target.scrollIntoView({ block: how, behavior: "instant" as ScrollBehavior });
    }
    const size = box.current?.getBoundingClientRect() ?? { width: 320, height: 200 };
    const screen = { width: window.innerWidth, height: window.innerHeight };
    const next = target
      ? place(target.getBoundingClientRect(), size, screen)
      : {
          left: Math.max(8, (screen.width - size.width) / 2),
          top: Math.max(8, Math.min((screen.height - size.height) / 3, screen.height - size.height - 8)),
        };
    setAt((old) => (old && old.left === next.left && old.top === next.top ? old : next));
  }, [active, stepId, tick, locale, stop, def]);

  const shownSteps = active ? visibleSteps(def.steps, isVisible) : [];
  const step = shownSteps.find((s) => s.id === stepId);
  const index = step ? shownSteps.indexOf(step) : -1;

  // no focus taken here: Esc closes the tour, F6 moves into it and back to where focus was (WCAG 3.2.1)
  useEffect(() => {
    if (!active || paused || !step) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") stop(true);
      if (event.key !== "F6" || event.altKey || event.ctrlKey || event.metaKey) return;
      const card = box.current;
      if (!card) return;
      event.preventDefault();
      if (card.contains(document.activeElement)) {
        const back = opener.current;
        if (back?.isConnected) back.focus();
      } else card.focus();
    };
    // where focus came from as it entered the tour (F6 or Tab): where it goes back to
    const onFocusIn = (event: FocusEvent) => {
      const card = box.current;
      const from = event.relatedTarget;
      if (card?.contains(event.target as Node) && from instanceof HTMLElement && !card.contains(from))
        opener.current = from;
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocusIn);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocusIn);
    };
  }, [active, paused, step, stop]);

  const shown = active && !paused && step;
  return (
    <>
      {/* said once as each step shows, without moving the focus; empty while no tour is shown */}
      <div className="sr-only" role="status" aria-live="polite">
        {shown ? t.announce(t.steps[step.id as keyof typeof t.steps].title) : ""}
      </div>
      {shown && (
        <TourCard
          ref={box}
          step={step}
          index={index}
          total={shownSteps.length}
          words={t}
          at={at}
          onBack={() => setStepId(shownSteps[index - 1]?.id ?? stepId)}
          onNext={() => (index === shownSteps.length - 1 ? stop(true) : setStepId(shownSteps[index + 1]?.id ?? ""))}
          onSkip={() => stop(true)}
          onLearn={() => stop(true)}
        />
      )}
    </>
  );
}
