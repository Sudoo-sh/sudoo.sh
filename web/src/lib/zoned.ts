// Times shown in the company's time zone (the panel's TIMEZONE setting), not the browser's: a demo at 09:00 or a
// subscription's last day reads the same for everyone in the company, wherever they are. Western digits in Arabic
// too, as everywhere in the panel (lib/format.ts).

import { getLocale, intlTag } from "@/i18n";

function safe(zone: string): string | undefined {
  try {
    new Intl.DateTimeFormat("en", { timeZone: zone });
    return zone;
  } catch {
    return undefined; // an unknown zone: the browser's own
  }
}

/** "Thu 3 Dec 2026, 09:00" in `zone`. */
export function zonedDateTime(value: string | null | undefined, zone: string): string {
  if (!value) return "—";
  return new Date(value).toLocaleString(intlTag(getLocale()), {
    timeZone: safe(zone),
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: uses24Hours() ? "h23" : "h12",
  });
}

/** Whether the person's own locale (the browser's) writes the time with a 24-hour clock. */
export function uses24Hours(locale = typeof navigator === "undefined" ? "en-GB" : navigator.language): boolean {
  try {
    const cycle = new Intl.DateTimeFormat(locale, { hour: "numeric" }).resolvedOptions().hourCycle;
    return cycle === "h23" || cycle === "h24";
  } catch {
    return true;
  }
}

/** "09:00" (or "9:00 AM" where the person's locale writes it so) in `zone`. */
export function zonedTime(value: string, zone: string, hour24 = uses24Hours()): string {
  return new Date(value).toLocaleTimeString(intlTag(getLocale()), {
    timeZone: safe(zone),
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: hour24 ? "h23" : "h12",
  });
}

/** "3 December 2026": a day as written in the API (YYYY-MM-DD), read as that calendar day wherever the browser is. */
export function calendarDay(day: string | null | undefined): string {
  if (!day) return "—";
  const [year, month, date] = day.split("-").map(Number);
  return new Date(Date.UTC(year!, month! - 1, date!)).toLocaleDateString(intlTag(getLocale()), {
    timeZone: "UTC",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

/** Today's date (YYYY-MM-DD) in `zone`. */
export function todayIn(zone: string, plusDays = 0): string {
  const moment = new Date(Date.now() + plusDays * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: safe(zone) }).format(moment);
}
