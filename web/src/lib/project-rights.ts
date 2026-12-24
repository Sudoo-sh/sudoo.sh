// The rights a project's Access tab speaks of. What its instances run may not have everything a right is about
// (docs/FRAMEWORKS.md, section 6): such a right is not listed there. The names say what the instances run.

import type { Permission, Project } from "@/api/types";
import words from "@/i18n/teams";
import { projectKind } from "./runs";

type Facts = Pick<Project, "odoo" | "framework_name" | "capabilities">;
type Words = (typeof words)["en"]["roles"];

const NEEDS: Partial<Record<Permission, string>> = {
  "instances.connect": "connect_as",
  "instances.upgrade": "upgrades",
  "instances.profile": "profiler",
  "caught_mail.view": "mail_catcher",
  "caught_mail.manage": "mail_catcher",
};

/** Whether the right means something in this project (a server of an earlier version does not say: it does). */
export function hasRight(project: Facts, right: Permission): boolean {
  if (project.odoo) return true;
  const needed = NEEDS[right];
  return right !== "branches.create" && (!needed || !project.capabilities || project.capabilities.includes(needed));
}

/** The right as people read it in this project. */
export const rightName = (project: Facts, right: Permission, t: Words): string =>
  (project.odoo ? undefined : t.rightsOf(projectKind(project))[right]) ?? t.rights[right] ?? right;
