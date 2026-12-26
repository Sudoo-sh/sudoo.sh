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

/** The version a branch runs, or would run: its instance's, else its own, else the project's. */
export const branchVersion = (
  project: Pick<Project, "odoo" | "code">,
  branch: { odoo_version?: string | null },
  instance: Instance | undefined,
): string =>
  (instance && versionOf(instance)) || branch.odoo_version || projectVersion(project) || (project.code?.version ?? "");

/** What stands next to a project's version: Odoo's edition, or the other framework's name. */
export const projectKind = (project: Pick<Project, "odoo" | "framework_name">): string =>
  project.odoo ? editionName(project.odoo.edition) : (project.framework_name ?? "");

/** What an instance runs, as it is called in a sentence: "Odoo", or the other framework's name. */
export const applicationOf = (instance: Instance): string => (instance.odoo ? "Odoo" : kindOf(instance));

/** The version of a project of another framework, "" for Odoo's: that of `member`, its production or else its first
 *  instance ("" without any). */
export const otherVersion = (project: Pick<Project, "odoo">, member: Instance | null | undefined): string =>
  project.odoo || !member ? "" : versionOf(member);

/** What a project runs, with its version: "Odoo 18.0", "ERPNext 16". */
export const projectRuns = (
  project: Pick<Project, "odoo" | "framework_name">,
  member: Instance | null | undefined,
): string =>
  project.odoo ? `Odoo ${project.odoo.version}` : `${projectKind(project)} ${otherVersion(project, member)}`.trim();

const editionName = (edition: string) => (edition === "enterprise" ? "Enterprise" : "Community");

/** The apps of an instance built from apps, in one line: "frappe, erpnext". */
export const appNames = (instance: Instance): string => (instance.apps ?? []).map((app) => app.name).join(", ");
