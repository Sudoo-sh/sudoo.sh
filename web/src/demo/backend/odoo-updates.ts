/**
 * Odoo updates in the demo (src/sudoo/instances/odoo_updates.py): which instances have a newer Odoo waiting, whether
 * the panel updates them by itself (ODOO_AUTO_UPDATE, the project's choice, ODOO_AUTO_UPDATE_PRODUCTION) and the
 * next default maintenance window.
 */
import type {
  InstanceOdooUpdates,
  OdooAutoUpdateChoice,
  OdooAutoUpdateMode,
  ProjectOdooUpdates,
  Stage,
} from "@/api/types";
import type { OdooInstance as Instance } from "@/lib/runs";
import { projects, type DemoProject } from "./projects";
import { setting } from "./state";
import { iso } from "./util";

/** Instances with a newer Odoo of their version on the demo server; Update Odoo takes them out. */
export const NEWER = new Set<string>();
let seeded = false;

function seed(all: Iterable<Instance>): void {
  if (seeded) return;
  seeded = true;
  const list = [...all];
  // one production instance (the server asks: Update Odoo) and one development instance (updated in the window)
  const production = list.find((i) => i.stage === "production" && i.project);
  const development = list.find((i) => i.stage === "development" && i.project);
  for (const found of [production, development]) if (found) NEWER.add(found.name);
}

export function hasNewer(instance: Instance, all: Iterable<Instance>): boolean {
  seed(all);
  return NEWER.has(instance.name);
}

const mode = (): OdooAutoUpdateMode => String(setting("odoo_auto_update") ?? "per_project") as OdooAutoUpdateMode;

export function choiceOf(project: DemoProject | undefined): OdooAutoUpdateChoice {
  const value = project?.own.odoo_auto_update ?? setting("project_odoo_auto_update") ?? "server";
  return (["server", "on", "off"].includes(String(value)) ? value : "server") as OdooAutoUpdateChoice;
}

export function decision(stage: Stage, project: DemoProject | undefined): { automatic: boolean; reason: string } {
  const server = mode();
  if (server === "off") return { automatic: false, reason: "server_off" };
  if (server === "automatic") return { automatic: true, reason: "server_automatic" };
  const choice = choiceOf(project);
  if (choice === "on") return { automatic: true, reason: "project_on" };
  if (choice === "off") return { automatic: false, reason: "project_off" };
  return {
    automatic: stage !== "production" || Boolean(setting("odoo_auto_update_production")),
    reason: "server_default",
  };
}

export function projectSummary(project: DemoProject): ProjectOdooUpdates {
  return {
    choice: choiceOf(project),
    server_mode: mode(),
    production_follows_server: Boolean(setting("odoo_auto_update_production")),
    applies: {
      production: decision("production", project).automatic,
      staging: decision("staging", project).automatic,
      development: decision("development", project).automatic,
    },
  };
}

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

/** The next start of the default maintenance window (MAINTENANCE_DEFAULT_WINDOW on MAINTENANCE_DEFAULT_DAYS), in the
 *  browser's time zone for the demo. */
export function nextWindow(now = Date.now()): string | null {
  const [start] = String(setting("maintenance_default_window") ?? "01:00-05:00").split("-");
  const [hours, minutes] = (start ?? "01:00").split(":").map(Number);
  const days = new Set(String(setting("maintenance_default_days") ?? DAYS.join(",")).split(","));
  for (let offset = 0; offset < 8; offset++) {
    const at = new Date(now);
    at.setDate(at.getDate() + offset);
    at.setHours(hours ?? 1, minutes ?? 0, 0, 0);
    const day = DAYS[(at.getDay() + 6) % 7]!;
    if (at.getTime() >= now && days.has(day)) return iso(at.getTime());
  }
  return null;
}

export function instanceUpdates(instance: Instance, newer: boolean): InstanceOdooUpdates {
  const project = instance.project ? projects.get(instance.project.id) : undefined;
  const found = decision(instance.stage, project);
  return {
    automatic: found.automatic,
    reason: found.reason,
    next_window: found.automatic && newer ? nextWindow() : null,
    failure: null,
  };
}
