import { useEffect, useId, useState } from "react";
import { Check, X } from "lucide-react";
import { useT } from "@/i18n";
import auth from "@/i18n/auth";
import { PASSWORD_LINES, passwordAccepted, strength, unmetLines, type PasswordLine, type Person } from "@/lib/password";
import { Field } from "./app/basics";
import { Input } from "@/components/ui/input";

type Mark = "met" | "unmet" | "none";

/** How long the typing must pause before a screen reader hears how many rules are met. */
const SAY_AFTER_MS = 1200;

/** The rules, each with its mark: a tick when met, a cross when not, a dot while there is nothing to say yet. */
export function PasswordRules({ id, marks }: { id: string; marks: Record<PasswordLine, Mark> }) {
  const t = useT(auth).password;
  const missing = PASSWORD_LINES.filter((line) => marks[line] !== "met");
  const typed = PASSWORD_LINES.some((line) => marks[line] !== "none");
  const now = !typed
    ? ""
    : missing.length === 0
      ? t.allMet
      : `${t.someMet(PASSWORD_LINES.length - missing.length, PASSWORD_LINES.length)} ${missing.map((line) => t.rules[line]).join("; ")}`;
  const [said, setSaid] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSaid(now), SAY_AFTER_MS);
    return () => clearTimeout(timer);
  }, [now]);
  return (
    <div>
      <ul id={id} role="list" className="password-rules" aria-label={t.rulesLabel}>
        {PASSWORD_LINES.map((line) => (
          <li key={line} data-mark={marks[line]}>
            <span className="password-mark" aria-hidden="true">
              {marks[line] === "met" ? <Check /> : marks[line] === "unmet" ? <X /> : <i />}
            </span>
            <span>
              {marks[line] !== "none" && <span className="sr-only">{t.marks[marks[line]]} </span>}
              {t.rules[line]}
            </span>
          </li>
        ))}
      </ul>
      <p role="status" className="sr-only">
        {said}
      </p>
    </div>
  );
}

/**
 * A new password, typed twice, with the server's rules under it: each gets a tick once it is met. One that is not met
 * says so only after the field is left, and until it is met; nothing turns red while a password is first typed.
 */
export function PasswordFields({
  value,
  onChange,
  person = {},
  label,
  autoFocus,
}: {
  value: [string, string];
  onChange: (value: [string, string]) => void;
  person?: Person;
  label?: string;
  autoFocus?: boolean;
}) {
  const t = useT(auth).password;
  const id = useId();
  label ??= t.label;
  const [first, again] = value;
  const [left, setLeft] = useState(false); // the field was left with what is in it now
  const [told, setTold] = useState<PasswordLine[]>([]); // the lines already marked as not met
  const mismatch = again.length > 0 && first !== again;
  const unmet = unmetLines(first, person);
  // before the account exists its owner may not be filled in yet: then nobody can say the password avoids their name
  const known = person.username !== undefined || (!!person.email?.includes("@") && !!person.names?.[0]?.trim());
  const markOf = (line: PasswordLine): Mark => {
    if (!first) return "none";
    if (unmet.includes(line)) return left || told.includes(line) ? "unmet" : "none";
    return line === "personal" && !known ? "none" : "met";
  };
  const marks = Object.fromEntries(PASSWORD_LINES.map((line) => [line, markOf(line)])) as Record<PasswordLine, Mark>;
  const type = (next: string) => {
    const still = next ? unmetLines(next, person) : [];
    setTold(PASSWORD_LINES.filter((line) => marks[line] === "unmet" && still.includes(line)));
    setLeft(false);
    onChange([next, again]);
  };
  const level = first ? strength(first, person) : 0;
  return (
    <>
      <Field label={label} htmlFor={`${id}-new`} className="full" hint={level ? t.strength[level] : t.hint}>
        <Input
          id={`${id}-new`}
          type="password"
          autoComplete="new-password"
          autoFocus={autoFocus}
          value={first}
          aria-invalid={Object.values(marks).includes("unmet")}
          aria-describedby={`${id}-rules`}
          onChange={(e) => type(e.target.value)}
          onBlur={() => setLeft(first !== "")}
        />
        <span className="strength" data-level={level} aria-hidden="true">
          <i />
          <i />
          <i />
          <i />
        </span>
        <PasswordRules id={`${id}-rules`} marks={marks} />
      </Field>
      <Field label={t.again(label)} htmlFor={`${id}-again`} className="full" error={mismatch && t.mismatch}>
        <Input
          id={`${id}-again`}
          type="password"
          autoComplete="new-password"
          value={again}
          aria-invalid={mismatch}
          onChange={(e) => onChange([first, e.target.value])}
        />
      </Field>
    </>
  );
}

/** Both fields filled, the same, and accepted by the rules. */
export const passwordReady = ([first, again]: [string, string], person?: Person) =>
  !!first && first === again && passwordAccepted(first, person);
