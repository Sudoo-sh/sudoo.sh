// Deleting a project (components/ProjectDelete.tsx): an empty project with its id typed, as before; with
// PROJECT_DELETE_WITH_INSTANCES on and a role it allows, a project together with all its instances
// (GET /projects/<id>/deletion says what it removes and asks for; DELETE /projects/<id> with "with_instances").

/** One instance the deletion removes, as GET /projects/<id>/deletion lists it. */
export interface DeletionInstance {
  name: string;
  stage: string | null;
  branch: string;
  production: boolean;
  /** what keeps it from being deleted now */
  blocked: null | "creating" | "elsewhere" | "busy";
  /** a copy of production that was not finished: no backup is taken of what it holds now */
  unfinished?: boolean;
}

/** GET /projects/<id>/deletion */
export interface DeletionPlan {
  instances: DeletionInstance[];
  with_instances: { enabled: boolean; allowed: boolean; role: "admins" | "super_admins"; refusal: string | null };
  blockers: string[];
  /** "deletion": each instance gets its usual deletion backup first */
  backups: string;
  /** production instances are confirmed by typing "production" (CONFIRM_BY_TYPING with delete) */
  production_typed: boolean;
  /** the caller has no second factor: a code sent by e-mail is typed too */
  email_code: boolean;
}

/** What the danger zone offers: "empty" (no instances: the usual deletion), "with" (with its instances), "refused"
 *  (instances left, and the setting or the role does not allow deleting them with the project). */
export type DeleteMode = "empty" | "with" | "refused";

export function deleteMode(total: number, plan: DeletionPlan | undefined): DeleteMode {
  if (total === 0 && (!plan || plan.instances.length === 0)) return "empty";
  return plan?.with_instances.allowed ? "with" : "refused";
}

/** What the person has entered in the dialog. */
export interface DeletionInput {
  name: string;
  stage: string;
  productionTicked: boolean;
  code: string;
}

export const productionOf = (plan: DeletionPlan) => plan.instances.filter((i) => i.production).map((i) => i.name);

/** Whether the delete button may work: nothing blocks it, the name is typed exactly, production is confirmed the
 *  way the panel asks, and the e-mailed code is typed when one is needed (6 digits). */
export function withInstancesReady(plan: DeletionPlan, projectName: string, input: DeletionInput): boolean {
  if (!plan.with_instances.allowed || plan.blockers.length > 0) return false;
  if (input.name !== projectName) return false;
  if (productionOf(plan).length > 0) {
    if (plan.production_typed ? input.stage !== "production" : !input.productionTicked) return false;
  }
  if (plan.email_code && !/^\d{6}$/.test(input.code.replace(/\s/g, ""))) return false;
  return true;
}

/** The body of DELETE /projects/<id> for a deletion with the instances. */
export function withInstancesBody(plan: DeletionPlan, projectName: string, input: DeletionInput) {
  const production = productionOf(plan).length > 0;
  return {
    with_instances: true,
    confirm: projectName,
    ...(production ? (plan.production_typed ? { confirm_stage: "production" } : { confirm_production: true }) : {}),
    ...(plan.email_code ? { email_code: input.code.replace(/\s/g, "") } : {}),
  };
}
