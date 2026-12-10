// The second-factor screen has as long as the panel says (SIGN_IN_PENDING_SECONDS; the answer's `expires_in` is the
// seconds left). When that is over, the server has dropped the sign-in, so the page goes back to the start by itself.

/** Calls `onEnd` once `seconds` have passed; returns the function that cancels it (on leaving, or on success). */
export function startDeadline(seconds: number | undefined, onEnd: () => void): () => void {
  // an older panel sends no `expires_in`: nothing to count, the server's answer ends the screen as before
  if (seconds === undefined || !Number.isFinite(seconds)) return () => {};
  const timer = setTimeout(onEnd, Math.max(0, seconds) * 1000);
  return () => clearTimeout(timer);
}

/** The server's refusal of a sign-in that waited too long (web/signin.py _pending: 401, "took too long"). */
export function isTooLong(status: number, detail: string): boolean {
  return status === 401 && /too long/.test(detail);
}
