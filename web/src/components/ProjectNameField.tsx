// A project's name, as people read it everywhere in the panel: unique in the panel, compared the way the server
// compares names (lib/naming.ts normalName: NFKC, any case, spaces collapsed). While someone types, the field says
// at once when a project they can see has the name, and asks the server (debounced) about the ones they cannot;
// creating or renaming checks again on the server, under its lock (409 when another project took it meanwhile).

import { Check } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import { useProjects } from "@/api/queries";
import { Field, MarkSpinner } from "@/components/app/basics";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/projects";
import { cleanName, hasHiddenCharacters, normalName } from "@/lib/naming";

export type NameState = "empty" | "hidden" | "unchanged" | "checking" | "free" | "taken";

/** How long typing must pause before the server is asked. */
export const NAME_CHECK_DELAY_MS = 350;

/**
 * Whether `name` is free for a project (`projectId`: the one being renamed, whose own name stays free for it).
 * `held`: true from the moment the form is sent until the page moves on or the request fails. Saving refreshes the
 * list of projects before the page moves on, and that list then has the saved name, so the check would say for a
 * moment that the project's own name is taken: while held, nothing is asked and the last answer stays.
 */
export function useProjectNameCheck(name: string, projectId?: string, current?: string, held = false): NameState {
  const live = useLiveNameCheck(name, projectId, current, held);
  const [kept, setKept] = useState(live);
  if (!held && kept !== live) setKept(live);
  return held ? kept : live;
}

function useLiveNameCheck(
  name: string,
  projectId: string | undefined,
  current: string | undefined,
  held: boolean,
): NameState {
  const { data } = useProjects();
  const cleaned = cleanName(name);
  const wanted = normalName(cleaned);
  const hidden = hasHiddenCharacters(name); // refused by the server: said at once, never asked about
  const unchanged = !hidden && current != null && wanted === normalName(current);
  const seenTaken =
    !!wanted && !unchanged && (data?.projects ?? []).some((p) => p.id !== projectId && normalName(p.name) === wanted);
  const [asked, setAsked] = useState<{ name: string; free: boolean } | null>(null);
  const known = !wanted || hidden || unchanged || seenTaken;
  useEffect(() => {
    if (known || held) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      const query = new URLSearchParams({ name: cleaned, ...(projectId ? { project: projectId } : {}) });
      api
        .get<{ name: string; available: boolean }>(`/projects/name-check?${query}`)
        .then((answer) => !controller.signal.aborted && setAsked({ name: wanted, free: answer.available }))
        .catch(() => undefined); // the server checks again when the project is saved
    }, NAME_CHECK_DELAY_MS);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [cleaned, wanted, projectId, known, held]);
  if (hidden) return "hidden";
  if (!wanted) return "empty";
  if (unchanged) return "unchanged";
  if (seenTaken) return "taken";
  if (asked?.name !== wanted) return "checking";
  return asked.free ? "free" : "taken";
}

export function ProjectNameField({
  label,
  value,
  onChange,
  onBlur,
  state,
  hint,
  disabled,
  clearable,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  state: NameState;
  hint?: string;
  disabled?: boolean;
  clearable?: boolean;
  className?: string;
}) {
  const t = useT(words).names;
  const error =
    state === "taken"
      ? t.taken(cleanName(value))
      : state === "empty"
        ? t.empty
        : state === "hidden"
          ? t.hidden
          : undefined;
  const status =
    state === "checking" ? (
      <span className="name-check" role="status">
        <MarkSpinner /> {t.checking}
      </span>
    ) : state === "free" ? (
      <span className="name-check free" role="status">
        <Check aria-hidden /> {t.free}
      </span>
    ) : null;
  return (
    <Field className={className} label={label} error={disabled ? undefined : error} hint={status ?? hint ?? t.hint}>
      <Input
        value={value}
        maxLength={60}
        disabled={disabled}
        clearable={clearable}
        aria-invalid={!disabled && !!error}
        onChange={(e) => onChange(e.target.value)}
        onBlur={onBlur}
      />
    </Field>
  );
}
