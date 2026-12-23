// What an instance or a project runs: Odoo, whose facts are in `odoo`, or another framework, for which `odoo` is null
// and `runtime` says it (docs/FRAMEWORKS.md, section 6).

import type { Instance, Project } from "@/api/types";

export type OdooInstance = Instance & { odoo: NonNullable<Instance["odoo"]> };

/** Whether it runs Odoo: the parts of the panel made for Odoo's own database and modules are shown only then. */
export const runsOdoo = (instance: Instance): instance is OdooInstance => instance.odoo !== null;

/** Its version: Odoo's, or the other framework's ("" when its framework is not installed any more). */
export const versionOf = (instance: Instance): string => instance.odoo?.version ?? instance.runtime?.version ?? "";

/** What stands next to the version: Odoo's edition, or the other framework's name. */
export const kindOf = (instance: Instance): string =>
  instance.odoo ? editionName(instance.odoo.edition) : (instance.runtime?.name ?? "");

/** The version of a project's Odoo; "" for a project of another framework, whose instances have each their own. */
export const projectVersion = (project: Pick<Project, "odoo">): string => project.odoo?.version ?? "";

/** What stands next to a project's version: Odoo's edition, or the other framework's name. */
export const projectKind = (project: Pick<Project, "odoo" | "framework_name">): string =>
  project.odoo ? editionName(project.odoo.edition) : (project.framework_name ?? "");

const editionName = (edition: string) => (edition === "enterprise" ? "Enterprise" : "Community");

/** The apps of an instance built from apps, in one line: "frappe, erpnext". */
export const appNames = (instance: Instance): string => (instance.apps ?? []).map((app) => app.name).join(", ");
