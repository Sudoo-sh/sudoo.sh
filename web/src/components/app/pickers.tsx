// Searchable pickers in place of typed codes and comma-separated lists: SearchSelect chooses one value from a long
// list (a language, a country, a currency) by typing part of its name or code; ChipsInput holds several (modules,
// branch patterns) as chips, with suggestions, and accepts a typed value when it is valid. Both are comboboxes in the
// ARIA sense: the arrow keys move in the list, Enter chooses, Escape closes; the list is drawn under the field.

import { X } from "lucide-react";
import { useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import type { Choice } from "@/lib/world";

const SHOWN = 60;

function useList(options: Choice[], query: string, exclude: string[] = []) {
  return useMemo(() => {
    const q = query.trim().toLowerCase();
    // the code typed in full first, then names that start with what was typed, then the rest that has it
    const rank = (o: Choice) =>
      o.value.toLowerCase() === q
        ? 0
        : o.label.toLowerCase().startsWith(q)
          ? 1
          : o.value.toLowerCase().startsWith(q)
            ? 2
            : 3;
    return options
      .filter((o) => !exclude.includes(o.value))
      .filter((o) => !q || o.label.toLowerCase().includes(q) || o.value.toLowerCase().includes(q))
      .map((o, index) => ({ o, index, rank: q ? rank(o) : 0 }))
      .sort((a, b) => a.rank - b.rank || a.index - b.index)
      .map(({ o }) => o)
      .slice(0, SHOWN);
  }, [options, query, exclude]);
}

function Listbox({
  id,
  items,
  active,
  onPick,
}: {
  id: string;
  items: Choice[];
  active: number;
  onPick: (choice: Choice) => void;
}) {
  return (
    <ul className="picker-list" role="listbox" id={id}>
      {items.map((item, index) => (
        <li
          key={item.value}
          id={`${id}-${index}`}
          role="option"
          aria-selected={index === active}
          // mousedown: chosen before the field loses its focus (which closes the list)
          onMouseDown={(event) => {
            event.preventDefault();
            onPick(item);
          }}
        >
          <bdi>{item.label}</bdi>
        </li>
      ))}
    </ul>
  );
}

/** One value of a long list, found by typing; "" for none when `empty` names it. */
export function SearchSelect({
  id,
  value,
  options,
  onChange,
  placeholder,
  empty,
  disabled,
  invalid,
}: {
  id?: string;
  value: string;
  options: Choice[];
  onChange: (value: string) => void;
  placeholder?: string;
  /** the words for no value (offered first); without it a value must be chosen */
  empty?: string;
  disabled?: boolean;
  invalid?: boolean;
}) {
  const own = useId();
  const listId = `${id ?? own}-list`;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const all = useMemo(() => (empty ? [{ value: "", label: empty }, ...options] : options), [options, empty]);
  const items = useList(all, query);
  const current = all.find((o) => o.value === value)?.label ?? value;
  const pick = (choice: Choice) => {
    onChange(choice.value);
    setOpen(false);
    setQuery("");
  };
  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActive((a) => Math.max(0, Math.min(items.length - 1, a + (event.key === "ArrowDown" ? 1 : -1))));
    } else if (event.key === "Enter" && open && items[active]) {
      event.preventDefault();
      pick(items[active]!);
    } else if (event.key === "Escape") {
      setOpen(false);
      setQuery("");
    }
  };
  return (
    <div className="picker">
      <Input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && items[active] ? `${listId}-${active}` : undefined}
        aria-invalid={invalid || undefined}
        dir="auto"
        disabled={disabled}
        placeholder={placeholder}
        value={open ? query : current}
        onFocus={() => {
          setOpen(true);
          setActive(0);
        }}
        onBlur={() => {
          setOpen(false);
          setQuery("");
        }}
        onChange={(event) => {
          setQuery(event.target.value);
          setOpen(true);
          setActive(0);
        }}
        onKeyDown={keys}
      />
      {open && items.length > 0 && <Listbox id={listId} items={items} active={active} onPick={pick} />}
    </div>
  );
}

/** Several values as chips: chosen from `options` by typing, or typed in full when `valid` accepts them. */
export function ChipsInput({
  id,
  values,
  options = [],
  onChange,
  placeholder,
  valid,
  disabled,
  invalid,
  mono,
  label,
}: {
  id?: string;
  values: string[];
  options?: Choice[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  /** whether a typed value may be added as it is (a technical name, a branch pattern) */
  valid?: (value: string) => boolean;
  disabled?: boolean;
  invalid?: boolean;
  mono?: boolean;
  /** what the chips are, for screen readers ("Modules") */
  label?: string;
}) {
  const own = useId();
  const listId = `${id ?? own}-list`;
  const c = useT(common).common;
  const field = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const items = useList(options, query, values);
  const add = (value: string) => {
    const clean = value.trim();
    if (!clean || values.includes(clean)) return;
    onChange([...values, clean]);
    setQuery("");
    setActive(0);
  };
  const typed = query.trim();
  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      setActive((a) => Math.max(0, Math.min(items.length - 1, a + (event.key === "ArrowDown" ? 1 : -1))));
    } else if (event.key === "Enter" || event.key === "," || event.key === "Tab") {
      if (open && items[active] && (event.key === "Enter" || !typed)) {
        event.preventDefault();
        add(items[active]!.value);
      } else if (typed && (valid?.(typed) ?? false)) {
        event.preventDefault();
        add(typed);
      } else if (event.key !== "Tab") event.preventDefault();
    } else if (event.key === "Backspace" && !query && values.length) {
      onChange(values.slice(0, -1));
    } else if (event.key === "Escape") {
      setOpen(false);
    }
  };
  return (
    <div className="picker">
      <div
        className="chips-field"
        data-invalid={invalid || undefined}
        data-disabled={disabled || undefined}
        onClick={() => field.current?.focus()}
      >
        <ul className="chips" aria-label={label}>
          {values.map((value) => (
            <li key={value} className="chip">
              <bdi className={mono ? "mono" : undefined}>{value}</bdi>
              {!disabled && (
                <button
                  type="button"
                  aria-label={`${c.remove} ${value}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    onChange(values.filter((v) => v !== value));
                  }}
                >
                  <X size={12} />
                </button>
              )}
            </li>
          ))}
        </ul>
        <input
          ref={field}
          id={id}
          role="combobox"
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && items[active] ? `${listId}-${active}` : undefined}
          aria-label={label}
          dir="auto"
          disabled={disabled}
          placeholder={values.length ? "" : placeholder}
          value={query}
          onFocus={() => setOpen(true)}
          onBlur={() => {
            setOpen(false);
            if (typed && (valid?.(typed) ?? false)) add(typed);
          }}
          onChange={(event) => {
            setQuery(event.target.value.replace(",", ""));
            setOpen(true);
            setActive(0);
          }}
          onKeyDown={keys}
        />
      </div>
      {open && items.length > 0 && (
        <Listbox id={listId} items={items} active={active} onPick={(choice) => add(choice.value)} />
      )}
    </div>
  );
}
