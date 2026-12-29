/**
 * The Arabic of what the server says in English about a failure ("Why it failed", what a failed update or a build
 * says) and about a checked part of a project's Status tab. The server's sentence stays what it is, in the API too; it
 * is translated where it is shown.
 *
 * server-reasons.json holds one entry per sentence. In the English, {} is a value (a name, a version, another sentence),
 * {n} a number and {step} the title of a job's step; in the Arabic, {1} is the first of them and {1#minute} a number
 * with its counted word. The sentences of the rules (i18n/failure.ts) and of a code that could not be built
 * (i18n/build-reasons.ts) are added from there. A text of several sentences is translated one by one; what has no Arabic,
 * such as a line of a log, stays as the server wrote it.
 *
 * The Arabic e-mails do the same in Python (src/sudoo/core/reasons_ar.py) with a file written from here:
 * server-reasons.test.ts keeps the two equal.
 */
import buildWords from "@/i18n/build-reasons";
import failureWords from "@/i18n/failure";
import { stepTitle } from "@/i18n/jobs";
import { countIn, ltr, type Plural } from "@/i18n/plural";
import own from "./server-reasons.json";

export const units: Record<string, Plural> = own.units;

/** "{app} needs {other}" as "{} needs {}", and its Arabic with the places of those values. */
function numbered(english: string, arabic: string): [string, string] {
  const names = [...english.matchAll(/\{(\w+)\}/g)].map((found) => found[1]!);
  return [
    english.replace(/\{\w+\}/g, "{}"),
    arabic.replace(/\{(\w+)\}/g, (_, name: string) => `{${names.indexOf(name) + 1}}`),
  ];
}

function collected(): Record<string, string> {
  const { en, ar } = failureWords;
  const built = buildWords;
  const found: [string, string][] = [];
  for (const [id, rule] of Object.entries(en.rules)) {
    const other = ar.rules[id as keyof typeof ar.rules];
    found.push([`${rule.title}.`, `${other.title}.`], [rule.explanation, other.explanation], [rule.fix, other.fix]);
  }
  for (const [code, reason] of Object.entries(built.en.reasons)) {
    const other = built.ar.reasons[code]!;
    found.push(numbered(reason.what, other.what), numbered(reason.todo, other.todo));
  }
  for (const kept of ["version", "nothing"] as const) found.push([built.en.kept[kept], built.ar.kept[kept]]);
  found.push([built.en.again, built.ar.again]);
  return { ...Object.fromEntries(found), ...own.texts };
}

/** Every English sentence with its Arabic. */
export const texts: Record<string, string> = collected();

type Kind = "value" | "number" | "step";
const HOLE = /\{(n|step)?\}/g;
const KINDS: Record<string, Kind> = { n: "number", step: "step" };

interface Pattern {
  test: RegExp;
  kinds: Kind[];
  arabic: string;
  /** How much of the sentence is fixed: the most precise pattern is tried first. */
  weight: number;
}

const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
let patterns: Pattern[] | undefined;
const known = () =>
  (patterns ??= Object.entries(texts)
    .filter(([english]) => english.includes("{"))
    .map(([english, arabic]) => {
      const kinds = [...english.matchAll(HOLE)].map((found): Kind => KINDS[found[1] ?? ""] ?? "value");
      const fixed = english.split(/\{(?:n|step)?\}/);
      const source = fixed.map((part, i) => escaped(part) + (i < kinds.length ? hole(kinds[i]!) : "")).join("");
      return { test: new RegExp(`^${source}$`), kinds, arabic, weight: fixed.join("").length };
    })
    .sort((a, b) => b.weight - a.weight));
const hole = (kind: Kind) => (kind === "number" ? "(\\d[\\d.,]*)" : "(.+?)");

const LATIN = /[A-Za-z]/;

function value(text: string, kind: Kind): string {
  if (kind === "number") return text;
  if (kind === "step") {
    const title = stepTitle(text);
    return title === text ? ltr(text) : title;
  }
  const found = sentences(text);
  if (found.whole) return found.text.replace(/\.$/, "");
  return found.some ? found.text : LATIN.test(text) || /^[\d#]/.test(text) ? ltr(text) : text;
}

const fill = (arabic: string, values: string[], kinds: Kind[]) =>
  arabic.replace(/\{(\d)(?:#(\w+))?\}/g, (_, place: string, unit?: string) => {
    const at = Number(place) - 1;
    const text = values[at]!;
    if (!unit) return value(text, kinds[at]!);
    const n = Number(text.replaceAll(",", ""));
    return Number.isInteger(n) ? countIn("ar", n, units[unit]!) : units[unit]!.other.replace("#", text);
  });

/** The Arabic of a fixed sentence, or null. */
function fixed(text: string): string | null {
  const small = text.charAt(0).toLowerCase() + text.slice(1);
  const big = text.charAt(0).toUpperCase() + text.slice(1);
  // the server also ends a short message with a full stop, or begins it with a capital, to make it a sentence
  for (const form of new Set([text, small, big, `${text}.`])) if (Object.hasOwn(texts, form)) return texts[form]!;
  if (text.endsWith("."))
    for (const form of [text, small, big])
      if (Object.hasOwn(texts, form.slice(0, -1))) return `${texts[form.slice(0, -1)]}.`;
  return null;
}

/** The Arabic of a sentence with values in it, or null. */
function withValues(text: string): string | null {
  const small = text.charAt(0).toLowerCase() + text.slice(1);
  for (const { test, kinds, arabic } of known())
    for (const form of new Set([text, small])) {
      const found = test.exec(form);
      if (found) return fill(arabic, found.slice(1), kinds);
    }
  if (!text.endsWith(".")) return null;
  for (const { test, kinds, arabic } of known())
    for (const form of new Set([text, small])) {
      const found = test.exec(form.slice(0, -1));
      if (found) return `${fill(arabic, found.slice(1), kinds)}.`;
    }
  return null;
}

/** A text of sentences: `some` of it, or the `whole`, has Arabic. */
function sentences(text: string): { text: string; some: boolean; whole: boolean } {
  const parts = text.trim().split(/(?<=[.!?:]) +/);
  const said: string[] = [];
  let kept: string[] = []; // neighbours without Arabic: one piece of the server's text
  const keep = () => {
    if (kept.length) said.push(ltr(kept.join(" ")));
    kept = [];
  };
  let some = false;
  let whole = true;
  for (let from = 0; from < parts.length;) {
    const upTo = (to: number) => parts.slice(from, to).join(" ");
    let to = parts.length;
    let found: string | null = null;
    while (to > from && !(found = fixed(upTo(to)))) to--; // the longest: an entry can be several sentences
    if (!found) for (to = from + 1; to <= parts.length; to++) if ((found = withValues(upTo(to)))) break;
    if (found) {
      keep();
      said.push(found);
      some = true;
      from = to;
    } else {
      whole = false;
      kept.push(parts[from]!);
      from += 1;
    }
  }
  keep();
  return { text: said.join(" "), some, whole };
}

const cache = new Map<string, string>();

/** A sentence of the server in the panel's language: Arabic where there is some, else as the server wrote it. */
export function serverReason(text: string): string {
  if (!text || globalThis.document?.documentElement.lang !== "ar") return text; // also drawn without a page, in tests
  let shown = cache.get(text);
  if (shown === undefined) {
    const found = sentences(text);
    shown = found.some ? found.text : text;
    if (cache.size > 500) cache.clear();
    cache.set(text, shown);
  }
  return shown;
}
