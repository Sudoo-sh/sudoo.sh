// Deploy windows in the web app (components/DeployWindows.tsx): checking a policy before it is saved, the days of a
// window, and the times shown (the next opening in the policy's time zone, the browser's local time sent as UTC). The
// server checks everything again (projects/deploy_policy.py).

import type { DeployPolicy, DeployWindow } from "@/api/types";

const START = /^([01]\d|2[0-3]):[0-5]\d$/;
const END = /^(([01]\d|2[0-3]):[0-5]\d|24:00)$/;
const DAY = /^\d{4}-\d\d-\d\d$/;

export type PolicyProblem = "noDays" | "badTime" | "freezeDates" | "freezeOrder" | "freezeReason";

/** The first problem of a policy (the words are in i18n/deploy-windows.ts), or null when it can be saved. */
export function policyProblem(policy: DeployPolicy): PolicyProblem | null {
  for (const found of policy.windows) {
    if (found.days.length === 0) return "noDays";
    if (!START.test(found.start) || !END.test(found.end)) return "badTime";
  }
  for (const freeze of policy.freezes) {
    if (!DAY.test(freeze.start) || !DAY.test(freeze.end)) return "freezeDates";
    if (freeze.end < freeze.start) return "freezeOrder";
    if (!freeze.reason.trim()) return "freezeReason";
  }
  return null;
}

/** A window whose end is not after its start runs past midnight into the next day. */
export const windowCrossesMidnight = (found: DeployWindow) => found.end <= found.start;

/** The days with `day` added, or taken out when it is there; Monday (0) first. */
export const withDay = (days: number[], day: number) =>
  (days.includes(day) ? days.filter((d) => d !== day) : [...days, day]).sort((a, b) => a - b);

/** The day (YYYY-MM-DD) and the time (HH:MM, 24 hours) of a UTC moment in `timezone`, in Western digits whatever the
 *  language shown (the words around them are translated). */
export function openingParts(iso: string, timezone: string): { day: string; time: string } {
  const parts = new Intl.DateTimeFormat("en", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return { day: `${part("year")}-${part("month")}-${part("day")}`, time: `${part("hour")}:${part("minute")}` };
}

/** A date and time typed in the browser (an <input type="datetime-local"> value, the browser's time zone) as UTC. */
export function localToIso(value: string): string | null {
  if (!value) return null;
  const found = new Date(value);
  if (Number.isNaN(found.getTime())) return null;
  return found.toISOString().replace(/\.\d{3}Z$/, "Z");
}

export const EMPTY_POLICY: DeployPolicy = { timezone: null, windows: [], freezes: [] };
export const NEW_WINDOW: DeployWindow = { days: [0, 1, 2, 3, 4, 5, 6], start: "22:00", end: "23:59" };
