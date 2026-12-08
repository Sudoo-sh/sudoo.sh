// The one "type the name to confirm" of the panel: deleting an instance, upgrading its database to a newer Odoo
// version, restoring a backup, rolling back, rebuilding or importing a database over it. A dialog asks
// `const typed = useTypedConfirm(name, "delete", production)`, draws {typed.field} and keeps its button disabled until
// typed.ready. With CONFIRM_BY_TYPING off (GET /session "confirm_by_typing": false), or the action not among
// CONFIRM_BY_TYPING_ACTIONS ("confirm_by_typing_actions"), there is no field and the dialog is a plain question; the
// request still says it is confirmed (lib/typed-confirm.ts).

import { useState } from "react";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/typed-confirm";
import { deleteConfirmation, typedReady, typingFor, type TypedAction } from "@/lib/typed-confirm";
import { useMe } from "../Session";
import { Field } from "./basics";

/** Whether the panel asks for the name to be typed before `action` (CONFIRM_BY_TYPING, CONFIRM_BY_TYPING_ACTIONS). */
export function useConfirmByTyping(action: TypedAction): boolean {
  const me = useMe();
  return typingFor(me?.confirm_by_typing, me?.confirm_by_typing_actions, action);
}

export function useTypedConfirm(name: string, action: TypedAction, production = false, disabled = false) {
  const typing = useConfirmByTyping(action);
  const [typed, setTyped] = useState({ name: "", stage: "" });
  return {
    typing,
    ready: typedReady(typing, name, production, typed),
    /** the body DELETE /instances/<name> needs */
    deletion: deleteConfirmation(typing, name, production),
    field: typing ? (
      <TypedConfirmFields name={name} production={production} disabled={disabled} value={typed} onChange={setTyped} />
    ) : null,
  };
}

export function TypedConfirmFields({
  name,
  production,
  disabled,
  value,
  onChange,
}: {
  name: string;
  production: boolean;
  disabled?: boolean;
  value: { name: string; stage: string };
  onChange: (value: { name: string; stage: string }) => void;
}) {
  const t = useT(words);
  return (
    <div className="stack-sm typed-confirm">
      <Field label={<>{t.typeName(<code key="n">{name}</code>)}</>} hint={t.why}>
        <Input
          dir="ltr"
          autoFocus
          autoComplete="off"
          spellCheck={false}
          disabled={disabled}
          value={value.name}
          aria-invalid={value.name !== "" && !name.startsWith(value.name) ? true : undefined}
          onChange={(e) => onChange({ ...value, name: e.target.value })}
        />
      </Field>
      {production && (
        <Field label={<>{t.typeProduction(<code key="p">production</code>)}</>}>
          <Input
            dir="ltr"
            autoComplete="off"
            spellCheck={false}
            disabled={disabled}
            value={value.stage}
            aria-invalid={value.stage !== "" && !"production".startsWith(value.stage) ? true : undefined}
            onChange={(e) => onChange({ ...value, stage: e.target.value })}
          />
        </Field>
      )}
    </div>
  );
}
