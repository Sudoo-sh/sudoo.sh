// The rights a project's Access tab speaks of. What its instances run may not have everything a right is about
// (docs/FRAMEWORKS.md, section 6): such a right is not listed there. The names say what the instances run. A project
// without a repository has no branches and no builds: no right to create one, and none is named.

import type { Permission, Project } from "@/api/types";
import words from "@/i18n/teams";
import { projectKind } from "./runs";

type Facts = Pick<Project, "odoo" | "framework_name" | "capabilities" | "repository">;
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
  if (right === "branches.create") return !!project.odoo && !!project.repository;
  if (project.odoo) return true;
  const needed = NEEDS[right];
  return !needed || !project.capabilities || project.capabilities.includes(needed);
}

/** The right as people read it in this project. */
export function rightName(project: Facts, right: Permission, t: Words): string {
  const other = !project.odoo || (right === "instances.view" && !project.repository);
  return (other ? t.rightsOf(projectKind(project))[right] : undefined) ?? t.rights[right] ?? right;
}
