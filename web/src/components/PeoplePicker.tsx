// Choosing several of the company's own people (selling: approval layers, demo specialists, suggestion leads): the
// chosen ones as chips with their avatar and a remove button, and a search field whose list shows the others that
// match. Only the people GET /sales/people lists (active accounts, never clients) can be chosen; the server checks
// again when the choice is saved.

import { Search, X } from "lucide-react";
import { useId, useMemo, useRef, useState } from "react";
import { initials } from "@/lib/initials";
import { Input } from "./ui/input";

export interface Person {
  name: string;
  display_name: string;
}

/** What to say next to a person: a hint ("Free", "Busy 10:00-11:00"), and whether they cannot be chosen now. */
export type PersonState = { hint?: string; disabled?: boolean };

export function PeoplePicker({
  value,
  onChange,
  people,
  label,
  placeholder,
  removeLabel,
  noneLabel,
  states,
  invalid,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  people: Person[];
  label: string;
  placeholder: string;
  removeLabel: (name: string) => string;
  noneLabel: string;
  states?: Record<string, PersonState>;
  invalid?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const list = useId();
  const input = useRef<HTMLInputElement>(null);
  const byName = useMemo(() => new Map(people.map((p) => [p.name, p])), [people]);
  const matches = useMemo(() => {
    const words = query.trim().toLowerCase();
    return people
      .filter((p) => !value.includes(p.name))
      .filter((p) => !words || p.name.toLowerCase().includes(words) || p.display_name.toLowerCase().includes(words))
      .sort((a, b) => Number(states?.[a.name]?.disabled ?? false) - Number(states?.[b.name]?.disabled ?? false))
      .slice(0, 8);
  }, [people, query, value, states]);
  const pickable = matches.filter((p) => !states?.[p.name]?.disabled);
  const add = (name: string) => {
    onChange([...value, name]);
    setQuery("");
    setActive(0);
    input.current?.focus();
  };
  return (
    <div className="sales-people">
      {value.length > 0 && (
        <ul className="sales-chips" aria-label={label}>
          {value.map((name) => {
            const person = byName.get(name);
            const shown = person?.display_name ?? name;
            const [first, last] = shown.split(" ");
            return (
              <li key={name} className="sales-chip" data-busy={states?.[name]?.disabled || undefined}>
                <span className="sales-chip-avatar" aria-hidden>
                  {initials(first, last)}
                </span>
                <bdi>{shown}</bdi>
                {states?.[name]?.disabled && states[name]?.hint && (
                  <span className="sales-chip-hint">{states[name]!.hint}</span>
                )}
                <button
                  type="button"
                  aria-label={removeLabel(shown)}
                  onClick={() => onChange(value.filter((n) => n !== name))}
                >
                  <X />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <div className="sales-people-search">
        <Search aria-hidden />
        <Input
          ref={input}
          style={{ paddingInlineStart: 32 }}
          dir="auto"
          role="combobox"
          aria-label={label}
          aria-expanded={open && matches.length > 0}
          aria-invalid={invalid || undefined}
          aria-controls={list}
          placeholder={placeholder}
          value={query}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 150)}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((i) => Math.min(i + 1, pickable.length - 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((i) => Math.max(i - 1, 0));
            } else if (e.key === "Enter" && pickable[active]) {
              e.preventDefault();
              add(pickable[active]!.name);
            } else if (e.key === "Escape") setOpen(false);
            else if (e.key === "Backspace" && !query && value.length) onChange(value.slice(0, -1));
          }}
        />
        {open && (
          <ul className="sales-people-list" id={list} role="listbox">
            {matches.length ? (
              matches.map((person) => {
                const [first, last] = person.display_name.split(" ");
                const state = states?.[person.name];
                const index = pickable.indexOf(person);
                return (
                  <li
                    key={person.name}
                    role="option"
                    aria-selected={index >= 0 && index === active}
                    aria-disabled={state?.disabled || undefined}
                    onMouseDown={(e) => e.preventDefault()}
                    onMouseEnter={() => index >= 0 && setActive(index)}
                    onClick={() => !state?.disabled && add(person.name)}
                  >
                    <span className="sales-chip-avatar" aria-hidden>
                      {initials(first, last)}
                    </span>
                    <bdi>{person.display_name}</bdi>
                    {state?.hint ? (
                      <span className={`xsmall ${state.disabled ? "sales-busy" : "sales-free"}`}>{state.hint}</span>
                    ) : (
                      <span className="faint mono xsmall">{person.name}</span>
                    )}
                  </li>
                );
              })
            ) : (
              <li className="faint small" aria-disabled>
                {noneLabel}
              </li>
            )}
          </ul>
        )}
      </div>
    </div>
  );
}
