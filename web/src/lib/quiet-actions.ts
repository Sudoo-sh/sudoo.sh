// Which instance actions open the job drawer when they start. Pausing and switching off are quick, one-step jobs:
// like the instance card's and the command palette's actions, they say so with a toast, the instance's header shows
// the job while it runs, and the drawer opens only when the job fails (to show why). Every other action opens the
// drawer at once, with its steps.

import type { JobStatus } from "@/api/types";

export const QUIET_ACTIONS: ReadonlySet<string> = new Set(["pause", "switch-off"]);

/** Whether the job drawer opens for `action`: at once for most actions; for a quiet one only once its job failed. */
export function opensDrawer(action: string, status?: JobStatus): boolean {
  return !QUIET_ACTIONS.has(action) || status === "failed";
}

/** Whether a job has ended (nothing more will change in it). */
export const ended = (status: JobStatus | undefined): boolean => status === "success" || status === "failed";
