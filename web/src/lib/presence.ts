// Whether the person is here, for "Confirm it's you" (components/ConfirmDialog.tsx, src/sudoo/web/step_up.py).
//
// - A request carries `X-Sudoo-Activity: 1` only when it follows a real input (pointer, key, touch): a change within
//   CHANGE_MS of one, a read (opening a page) within READ_MS. Polls and refetches run on timers, so they do not carry it
//   unless the person happened to act a moment before (then the person was indeed there). The server moves the
//   confirmation's last activity only on such requests, and ends the confirmation after CONFIRM_IDLE_MINUTES without one.
// - The web app also ends it quietly (DELETE /session/confirm) when the person is away: no input for the idle limit,
//   the tab hidden longer than that, or the computer asleep (a one-second timer that fires more than a minute late).

export const CHANGE_MS = 10_000;
export const READ_MS = 1_000;
export const SLEEP_MS = 60_000;
export const TICK_MS = 1_000;

let lastInput = 0;

/** A real input of the person (pointer, key, touch). */
export function noteInput(now = Date.now()) {
  lastInput = now;
}

/** Whether a request sent now with `method` follows a real input closely enough to carry the activity header. */
export function isActivity(method: string, now = Date.now()) {
  if (!lastInput) return false;
  return now - lastInput <= (method === "GET" ? READ_MS : CHANGE_MS);
}

export type AwayReason = "idle" | "hidden" | "sleep";

/** The decisions, apart from the browser: fed with times, it says when the person counts as away (once per absence:
 *  after "idle" or "hidden" it waits for the next input; "sleep" is told every time it is seen). */
export class Presence {
  private input: number;
  private tickAt: number;
  private hiddenAt: number | null = null;
  private told = false;

  constructor(
    private readonly idleMs: () => number,
    now: number,
  ) {
    this.input = now;
    this.tickAt = now;
  }

  onInput(now: number) {
    this.input = now;
    this.told = false;
  }

  onHidden(now: number) {
    this.hiddenAt = now;
  }

  onVisible(now: number): AwayReason | null {
    const since = this.hiddenAt;
    this.hiddenAt = null;
    if (since !== null && now - since > this.idleMs()) return this.tell("hidden");
    return null;
  }

  /** Every TICK_MS: a tick much later than expected means the computer slept. */
  onTick(now: number): AwayReason | null {
    const late = now - this.tickAt - TICK_MS;
    this.tickAt = now;
    if (late > SLEEP_MS) {
      this.told = true;
      return "sleep";
    }
    if (this.hiddenAt === null && now - this.input > this.idleMs()) return this.tell("idle");
    return null;
  }

  private tell(reason: AwayReason): AwayReason | null {
    if (this.told) return null;
    this.told = true;
    return reason;
  }
}

/** Follow the page: inputs, the tab's visibility and the timer. Calls `onAway` when the person counts as away.
 *  Returns the function that stops it. */
export function watchPresence(idleMs: () => number, onAway: (reason: AwayReason) => void): () => void {
  const presence = new Presence(idleMs, Date.now());
  const input = () => {
    const now = Date.now();
    noteInput(now);
    presence.onInput(now);
  };
  const events = ["pointerdown", "pointermove", "keydown", "touchstart", "wheel"] as const;
  for (const name of events) window.addEventListener(name, input, { capture: true, passive: true });
  const visibility = () => {
    const now = Date.now();
    if (document.hidden) presence.onHidden(now);
    else {
      const away = presence.onVisible(now);
      if (away) onAway(away);
    }
  };
  document.addEventListener("visibilitychange", visibility);
  const timer = setInterval(() => {
    const away = presence.onTick(Date.now());
    if (away) onAway(away);
  }, TICK_MS);
  return () => {
    for (const name of events) window.removeEventListener(name, input, { capture: true });
    document.removeEventListener("visibilitychange", visibility);
    clearInterval(timer);
  };
}
