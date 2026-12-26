// Whether a new instance of the demo may keep the data of its backup as it is (instances/restore_copy.py keep_refusal,
// RECREATE_KEEP_DATA): only one that brings back a deleted instance, under its name and in its project.

import type { Instance, KeepDataOffer, Stage } from "@/api/types";
import { instances, setting } from "./state";

/** Where the deleted instances of the demo were, as their backups recorded it. */
const deleted = new Map<string, { project: string; stage: Stage }>([
  ["acme-retail-black-friday", { project: "acme-retail", stage: "staging" }],
]);

export function noteDeleted(instance: Instance) {
  deleted.set(instance.name, { project: instance.project?.id ?? "", stage: instance.stage });
}

export function keepDataOffer(
  source: string,
  name: string,
  project: string | null,
  stage: Stage,
  masked: boolean,
): KeepDataOffer {
  const no = (code: NonNullable<KeepDataOffer["code"]>, reason: string): KeepDataOffer => ({
    offered: false,
    instance: source,
    code,
    reason,
  });
  if (setting("recreate_keep_data") === false)
    return no("off", "Keeping the data as it is, is switched off on this panel (RECREATE_KEEP_DATA).");
  if (instances.has(source))
    return no("exists", `${source} still exists: only an instance that brings back a deleted one keeps its data.`);
  if (name !== source)
    return no("name", `Only a new instance with the name ${source} can keep the data of its backup as it is.`);
  const was = deleted.get(source);
  if (was?.project && was.project !== project)
    return no("project", `Only a new instance in the project that ${source} was in can keep the data as it is.`);
  if (stage !== "production" && (was?.stage ?? "production") === "production")
    return no("stage", `${source} was a production instance: only a production instance can keep its data as it is.`);
  if (stage !== "production" && masked)
    return no("masked", "Personal data is masked in this project's staging and development instances.");
  return { offered: true, instance: source, code: null, reason: null };
}
