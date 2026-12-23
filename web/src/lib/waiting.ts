// Asking again and again while a person does something elsewhere: one question at a time, never while the page is
// hidden (it asks at once when it is seen again), and not for ever.

import { useCallback, useEffect, useRef, useState } from "react";

export function useWaiting(active: boolean, ask: () => Promise<unknown>, seconds: number, minutes: number) {
  const [checking, setChecking] = useState(false);
  const [stopped, setStopped] = useState(false);
  const [round, setRound] = useState(0); // "Check now" begins a new wait
  const latest = useRef(ask);
  latest.current = ask;
  const running = useRef(false);
  const once = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    setChecking(true);
    try {
      await latest.current();
    } catch {
      // the next question may be answered
    } finally {
      running.current = false;
      setChecking(false);
    }
  }, []);
  useEffect(() => {
    if (!active || seconds <= 0) return;
    let over = false;
    let timer: number | undefined;
    let left = minutes * 60;
    setStopped(false);
    const next = () => {
      window.clearTimeout(timer);
      if (over || document.hidden) return;
      if (left <= 0) {
        setStopped(true);
        return;
      }
      timer = window.setTimeout(() => {
        left -= seconds;
        void once().then(next);
      }, seconds * 1000);
    };
    const seen = () => {
      if (document.hidden) window.clearTimeout(timer);
      else if (left > 0) void once().then(next);
    };
    next();
    document.addEventListener("visibilitychange", seen);
    return () => {
      over = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", seen);
    };
  }, [active, seconds, minutes, round, once]);
  const checkNow = useCallback(() => {
    void once().then(() => setRound((n) => n + 1));
  }, [once]);
  return { checking, stopped, checkNow };
}
