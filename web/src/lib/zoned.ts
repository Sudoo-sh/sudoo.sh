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

/** How far `zone` is ahead of UTC at `at`, in milliseconds. */
function offsetAt(at: number, zone: string): number {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: safe(zone) ?? "UTC",
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    })
      .formatToParts(new Date(at))
      .map((p) => [p.type, p.value]),
  );
  const n = (key: string) => Number(parts[key] ?? 0);
  return Date.UTC(n("year"), n("month") - 1, n("day"), n("hour"), n("minute"), n("second")) - at;
}

/** An ISO time as the value of a datetime field showing `zone`'s wall clock ("2026-12-03T09:00"). */
export function toZonedInput(value: string, zone: string): string {
  const at = new Date(value).getTime();
  return new Date(at + offsetAt(at, zone)).toISOString().slice(0, 16);
}

/** A datetime field's value read as `zone`'s wall clock, as an ISO time in UTC; null when it is not a time. */
export function fromZonedInput(value: string, zone: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null;
  const wall = Date.parse(`${value}:00Z`);
  let at = wall - offsetAt(wall, zone);
  at = wall - offsetAt(at, zone); // once more, for a wall time near a daylight saving change
  return new Date(at).toISOString().replace(".000Z", "Z");
}
