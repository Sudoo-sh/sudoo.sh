// A project's health dot (PROJECT_HEALTH_DOT): green, amber or red from its production instance's state and checks,
// with the reasons, the worst first. Pure, so it is checked in plain tests.

import type { Instance } from "@/api/types";

export type HealthLevel = "green" | "amber" | "red" | "none";
export type HealthReason =
  | "running"
  | "noProduction"
  | "updateFailed"
  | "unreachable"
  | "gatewayError"
  | "deployFailed"
  | "paused"
  | "off"
  | "updating"
  | "drift"
  | "branchDeleted"
  | "expiring"
  | "attention";

const DAY = 86_400_000;
const RED: HealthReason[] = ["updateFailed", "unreachable", "gatewayError", "deployFailed"];

export function healthOf(
  production: Instance | null,
  facts: { deployFailed?: boolean; attention?: boolean } = {},
  now = Date.now(),
): { level: HealthLevel; reasons: HealthReason[] } {
  if (!production) return { level: "none", reasons: ["noProduction"] };
  const reasons: HealthReason[] = [];
  if (production.update_failure) reasons.push("updateFailed");
  if (production.status === "unreachable") reasons.push("unreachable");
  if (production.gateway_error) reasons.push("gatewayError");
  if (facts.deployFailed) reasons.push("deployFailed");
  if (production.status === "paused") reasons.push("paused");
  if (production.status === "switched_off" || production.status === "stopped") reasons.push("off");
  if (["busy", "creating", "starting"].includes(production.status)) reasons.push("updating");
  if (production.drift) reasons.push("drift");
  if (production.git.branch_deleted_on_github) reasons.push("branchDeleted");
  const ends = production.expires_at ? new Date(production.expires_at).getTime() : NaN;
  if (!Number.isNaN(ends) && ends - now < 7 * DAY) reasons.push("expiring");
  if (facts.attention) reasons.push("attention");
  if (!reasons.length) return { level: "green", reasons: ["running"] };
  return { level: reasons.some((r) => RED.includes(r)) ? "red" : "amber", reasons };
}
