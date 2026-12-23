// The production instances a safe copy can be made of (docs/FRAMEWORKS.md, "A safe copy of production").

import type { Instance, Stage } from "@/api/types";

/** The stages of a copy: never production. */
export const COPY_STAGES: readonly Stage[] = ["development", "staging"];

/** Odoo has its own way to copy production (a project's staging branches). */
export const isCopied = (instance: Instance): boolean =>
  instance.odoo === null && !!instance.runtime && instance.stage === "production" && !instance.expired_at;

export const copySources = (instances: Instance[], framework: string): Instance[] =>
  instances.filter((instance) => isCopied(instance) && instance.runtime?.framework === framework);
