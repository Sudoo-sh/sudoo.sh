// Typing the instance's name before a dangerous action (components/app/typed-confirm.tsx): deleting an instance,
// upgrading its database to a newer Odoo version, restoring, rolling back, rebuilding or importing over it. The
// panel's CONFIRM_BY_TYPING (GET /session "confirm_by_typing", on unless it says false) and CONFIRM_BY_TYPING_ACTIONS
// ("confirm_by_typing_actions") decide whether the name is typed or a plain question is enough; the server checks what
// its API takes (DELETE /instances/<name>: "confirm").

/** The actions CONFIRM_BY_TYPING_ACTIONS can name (config.CONFIRM_ACTIONS). */
export const TYPED_ACTIONS = ["delete", "upgrade", "restore", "rollback", "rebuild", "import"] as const;
export type TypedAction = (typeof TYPED_ACTIONS)[number];

/** Whether `action` asks for the name: the switch is on (missing: on), and the action is listed (missing: all). */
export function typingFor(on: boolean | undefined, actions: string[] | undefined, action: TypedAction): boolean {
  return on !== false && (actions === undefined || actions.includes(action));
}

export interface Typed {
  name: string;
  stage: string;
}

/** Whether the button may work: typing is off, or the name (and "production" for a production instance) is typed
 *  exactly as shown, as the server compares it. */
export function typedReady(typing: boolean, name: string, production: boolean, typed: Typed): boolean {
  if (!typing) return true;
  return typed.name === name && (!production || typed.stage === "production");
}

/** The confirmation DELETE /instances/<name> needs: the typed name (and "production"), or, with typing off, an
 *  explicit true (and confirm_production for a production instance). */
export function deleteConfirmation(typing: boolean, name: string, production: boolean): Record<string, unknown> {
  if (typing) return { confirm: name, ...(production ? { confirm_stage: "production" } : {}) };
  return { confirm: true, ...(production ? { confirm_production: true } : {}) };
}
