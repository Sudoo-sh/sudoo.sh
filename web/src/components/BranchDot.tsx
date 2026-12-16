// The dot before each branch in a project's branch list: one look per state of the branch's instances, never colour
// alone (each look also has its own shape), with its name on hover and for screen readers.
import { useT } from "@/i18n";
import words from "@/i18n/branch-dots";
import type { Instance } from "@/api/types";

/** How the dot looks. */
export type BranchLook = "running" | "working" | "paused" | "off" | "expired" | "checking" | "failed" | "none";

/** Why it looks so: the sentence it reads out (i18n/branch-dots.ts `reason`). */
export type BranchReason =
  | "running"
  | "creating"
  | "starting"
  | "working"
  | "paused"
  | "switchedOff"
  | "stopped"
  | "expired"
  | "checking"
  | "unreachable"
  | "gatewayError"
  | "buildFailed"
  | "buildFailedRolledBack"
  | "none";

export interface BranchState {
  look: BranchLook;
  reason: BranchReason;
  /** the job running on the instance, for "Working: …" */
  action?: string;
}

const LOOK: Record<BranchReason, BranchLook> = {
  running: "running",
  creating: "working",
  starting: "working",
  working: "working",
  paused: "paused",
  switchedOff: "off",
  stopped: "off",
  expired: "expired",
  checking: "checking",
  unreachable: "failed",
  gatewayError: "failed",
  buildFailed: "failed",
  buildFailedRolledBack: "failed",
  none: "none",
};

const state = (reason: BranchReason, action?: string): BranchState => ({ look: LOOK[reason], reason, action });

/** The state of a branch from its instances, the most telling first: something running on one, one in trouble (its
 *  server offline, not reachable, its last build failed), one running, one not checked yet, one paused, stopped or
 *  switched off. `trashed`: the branch's instances stopped at the end of their lifetime (in Recently deleted), shown
 *  only when it has no other. `loaded`: false while the instances are still being read (never "No instance yet"). */
export function branchState(members: Instance[], trashed: Instance[] = [], loaded = true): BranchState {
  if (!members.length) {
    if (trashed.length) return state("expired");
    return state(loaded ? "none" : "checking");
  }
  const busy = members.find((i) => i.current_job || ["creating", "starting", "busy"].includes(i.status));
  if (busy) {
    if (busy.status === "creating") return state("creating");
    if (busy.status === "starting" && !busy.current_job) return state("starting");
    return state("working", busy.current_job?.action || undefined);
  }
  if (members.some((i) => i.status === "unreachable")) return state("unreachable");
  if (members.some((i) => i.gateway_error)) return state("gatewayError");
  if (members.some((i) => i.update_failure && !i.update_failure.rolled_back)) return state("buildFailed");
  if (members.some((i) => i.update_failure)) return state("buildFailedRolledBack");
  if (members.some((i) => i.status === "online")) return state("running");
  if (members.some((i) => i.status === "unknown")) return state("checking");
  if (members.some((i) => i.status === "paused")) return state("paused");
  if (members.some((i) => i.status === "stopped")) return state("stopped");
  return state("switchedOff");
}

/** The sentence a state reads out, in the panel's language. */
export function useBranchStateLabel() {
  const t = useT(words);
  return ({ reason, action }: BranchState) =>
    reason === "working" && action ? t.reason.workingOn(action) : t.reason[reason];
}

/** The dot itself: its shape and colour by `look`, its name on hover and for screen readers. */
export function BranchDot({ state: s }: { state: BranchState }) {
  const label = useBranchStateLabel()(s);
  return <span className="ws-dot" data-look={s.look} title={label} role="img" aria-label={label} />;
}

const LEGEND: BranchLook[] = ["running", "working", "paused", "off", "expired", "checking", "failed", "none"];

/** Every look of the dot and what it means: a closed disclosure under the branch list. */
export function BranchDotLegend() {
  const t = useT(words).legend;
  return (
    <details className="ws-legend" data-testid="branch-dot-legend">
      <summary>{t.title}</summary>
      <ul>
        {LEGEND.map((look) => (
          <li key={look}>
            <span className="ws-dot" data-look={look} aria-hidden="true" />
            {t[look]}
          </li>
        ))}
      </ul>
    </details>
  );
}
