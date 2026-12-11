// Open Odoo's settings as the web app shows them (src/sudoo/instances/open_odoo.py, src/sudoo/layered.py): which
// production confirmations a level may choose under a lock, the line that says where a value comes from, and what a
// refused Open Odoo leads to.

import type { OpenConfirmation, SettingLevel } from "@/api/types";

/** Weakest first, as the server orders them. */
export const CONFIRMATIONS: OpenConfirmation[] = ["off", "any_second_factor", "passkey_only"];

/** Whether a level bounded by `floor` may choose `value`: the same or a stricter one. */
export function permitted(value: OpenConfirmation, floor: OpenConfirmation | null): boolean {
  return floor == null || CONFIRMATIONS.indexOf(value) >= CONFIRMATIONS.indexOf(floor);
}

/** The values a level may choose: every one at least as strict as the lock above it. */
export function choices(floor: OpenConfirmation | null): OpenConfirmation[] {
  return CONFIRMATIONS.filter((value) => permitted(value, floor));
}

export type SourceLine =
  "setOnProject" | "setOnBranch" | "requiredByServer" | "requiredByProject" | "fromServer" | "fromProject";

/** Where the value shown on `level`'s card comes from: its own value, a lock above it that requires it, or the level
 *  it inherits from. */
export function sourceLine(
  source: SettingLevel,
  level: "project" | "branch",
  lockedBy: SettingLevel | null,
): SourceLine {
  if (source === level) return level === "project" ? "setOnProject" : "setOnBranch";
  if (lockedBy && source === lockedBy) return lockedBy === "server" ? "requiredByServer" : "requiredByProject";
  return source === "project" ? "fromProject" : "fromServer";
}

/** What to do when Open Odoo is refused: choose a user (the default one is missing), or show the error. */
export function afterRefusal(error: unknown): { choose: true; login: string } | { choose: false } {
  // an ApiError (api/client.ts), read by its fields so this file stays free of the browser's globals
  const found = error as { status?: unknown; code?: unknown; extra?: { login?: unknown } } | null;
  if (found && typeof found === "object" && found.status === 409 && found.code === "default_user_missing")
    return { choose: true, login: String(found.extra?.login ?? "") };
  return { choose: false };
}
