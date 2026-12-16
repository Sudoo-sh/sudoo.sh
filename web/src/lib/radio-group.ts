// A group of options where exactly one is chosen (role="radiogroup" with role="radio" buttons), keyboard as the WAI-ARIA
// pattern asks: the group is one Tab stop, the arrow keys (and Home, End) move the choice, left and right follow the
// reading direction, and options that cannot be chosen are skipped.

import type { KeyboardEvent } from "react";

/** The option the key moves to (an index into `enabled`), or null when the key is not one of the group's keys. */
export function nextRadio(index: number, enabled: readonly boolean[], key: string, rtl: boolean): number | null {
  const count = enabled.length;
  const open = enabled.map((on, i) => (on ? i : -1)).filter((i) => i >= 0);
  if (!open.length) return null;
  if (key === "Home") return open[0]!;
  if (key === "End") return open[open.length - 1]!;
  const steps: Record<string, number> = {
    ArrowUp: -1,
    ArrowDown: 1,
    ArrowLeft: rtl ? 1 : -1,
    ArrowRight: rtl ? -1 : 1,
  };
  const step = steps[key];
  if (step === undefined) return null;
  let next = index;
  for (let tries = 0; tries < count; tries++) {
    next = (next + step + count) % count;
    if (enabled[next]) return next;
  }
  return null;
}

/** The tabIndex of an option: the chosen one is the group's Tab stop, or the first one while none is chosen. */
export function rovingTabIndex(checked: boolean, index: number, anyChecked: boolean): 0 | -1 {
  return checked || (!anyChecked && index === 0) ? 0 : -1;
}

/** onKeyDown for the element with role="radiogroup": moves focus to the next option and chooses it (a click). */
export function radioGroupKeys(event: KeyboardEvent<HTMLElement>) {
  const radios = [...event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="radio"]')];
  const index = radios.indexOf(event.target as HTMLButtonElement);
  if (index < 0) return;
  const rtl = event.currentTarget.closest('[dir="rtl"]') !== null;
  const next = nextRadio(
    index,
    radios.map((radio) => !radio.disabled),
    event.key,
    rtl,
  );
  if (next === null) return;
  event.preventDefault();
  radios[next]!.focus();
  if (next !== index) radios[next]!.click();
}
