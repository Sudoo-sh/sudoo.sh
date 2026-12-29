/**
 * The Arabic of the action names in the audit log. The server writes them in English (audit.record), and the log, the
 * API, its filter and the export keep that text; the panel shows its own words for it.
 *
 * audit-names.json holds the words: `events`, a whole action; `actions`, the name of something that was refused
 * ("delete this backup"); `slugs`, what is done to an instance, as the API calls it; `reasons` and `notes`, why it was refused; and `words`, a value that is a word and not a
 * name. {} is a value in the English, {1} the first of them in the Arabic. A refusal is put together from its action
 * and its reason. The title of a job is in i18n/jobs.ts. An action nobody translated (a plugin's own) is shown as it is.
 *
 * i18n/audit-actions.json lists what the server writes (tests/test_audit_names_ar.py keeps it equal to the source);
 * audit-names.test.ts fails for any that has no Arabic.
 */
import { jobTitle } from "@/i18n/jobs";
import { ltr } from "@/i18n/plural";
import teams from "@/i18n/teams";
import names from "./audit-names.json";

type Table = Record<string, string>;
const PERMISSIONS: Table = teams.ar.roles.rights;
const LATIN_OR_DIGIT = /[A-Za-z\d]/;
const own = (table: Table, key: string) => (Object.hasOwn(table, key) ? table[key]! : null);

/** A value inside a name: a word with Arabic, a right, a list of them, else a name kept left to right. */
function value(text: string): string {
  const word = own(names.words, text.toLowerCase()) ?? own(PERMISSIONS, text);
  if (word) return word;
  if (text.includes(", ")) return text.split(", ").map(value).join("، ");
  return LATIN_OR_DIGIT.test(text) ? ltr(text) : text;
}

interface Pattern {
  test: RegExp;
  arabic: string;
  /** How much of the text is fixed: the most precise is tried first. */
  weight: number;
}

function patterns(table: Table): Pattern[] {
  return Object.entries(table)
    .filter(([english]) => english.includes("{"))
    .map(([english, arabic]) => {
      const fixed = english.split(/\{\w*\}/);
      const kinds = english.match(/\{\w*\}/g)!;
      const source = fixed
        .map((part, i) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + (i < kinds.length ? hole(kinds[i]!) : ""))
        .join("");
      return { test: new RegExp(`^${source}$`), arabic, weight: fixed.join("").length };
    })
    .sort((a, b) => b.weight - a.weight);
}
/** A right is written with a full stop in it: "projects.manage". */
const hole = (kind: string) => (kind === "{permission}" ? "([a-z_]+\\.[a-z_]+)" : "(.+?)");

const compiled = new Map<Table, Pattern[]>();
function find(table: Table, text: string, show = value): string | null {
  const exact = own(table, text);
  if (exact) return exact;
  if (!compiled.has(table)) compiled.set(table, patterns(table));
  for (const { test, arabic } of compiled.get(table)!) {
    const found = test.exec(text);
    if (found) return arabic.replace(/\{(\d)\}/g, (_, place: string) => show(found[Number(place)]!));
  }
  return null;
}

const titled = (title: string) => {
  const shown = jobTitle(title);
  return shown === title ? null : shown;
};

/** "… (a note)": the text before it and the note. */
const NOTE = /^(.+?) \(((?:[^()]|\([^()]*\))+)\)$/;

/** The name of something that can be refused, with the notes after it. */
function action(text: string): string | null {
  const found = own(names.actions, text) ?? own(names.slugs, text);
  if (found) return found;
  // "restart of acme-main": the action of an instance as the API calls it
  const [, slug = "", instance] = /^([a-z-]+) (?:of|on) (\S+)$/.exec(text) ?? [];
  if (instance && own(names.slugs, slug)) return `${own(names.slugs, slug)} في ${value(instance)}`;
  const noted = NOTE.exec(text);
  const base = noted && action(noted[1]!);
  if (base && own(names.notes, noted[2]!)) return `${base} (${own(names.notes, noted[2]!)})`;
  return find(names.actions, text) ?? titled(text);
}

function refusal(text: string): string | null {
  const early = /^refused: (.+)$/.exec(text);
  if (early) return `رُفض: ${action(early[1]!) ?? value(early[1]!)}`;
  const late = /^(.+?) refused(?:: (.+)| \((.+)\))?$/.exec(text);
  const what = late && action(late[1]!);
  if (!what) return null;
  const reason = late[2] ? find(names.reasons, late[2]) : late[3] ? find(names.notes, late[3]) : "";
  return reason === null ? null : `رُفض: ${what}${reason && ` (${reason})`}`;
}

function translated(text: string): string | null {
  const exact = own(names.events, text);
  if (exact) return exact;
  const refused = refusal(text);
  if (refused) return refused;
  const instance = /^instance action: (.+)$/.exec(text);
  if (instance) return `إجراء على البيئة: ${titled(instance[1]!) ?? value(instance[1]!)}`;
  const noted = NOTE.exec(text);
  if (noted) {
    const base = own(names.events, noted[1]!) ?? titled(noted[1]!);
    if (base) return titled(text) ?? `${base} (${find(names.notes, noted[2]!)})`;
  }
  return find(names.events, text) ?? titled(text);
}

const cache = new Map<string, string>();

/** An action of the audit log in the panel's language: Arabic where there is some, else as the server wrote it. */
export function auditAction(text: string): string {
  if (!text || globalThis.document?.documentElement.lang !== "ar") return text; // also drawn without a page, in tests
  let shown = cache.get(text);
  if (shown === undefined) {
    shown = translated(text) ?? text;
    if (cache.size > 1000) cache.clear();
    cache.set(text, shown);
  }
  return shown;
}
