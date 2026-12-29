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

/** A value: a name (of an instance, a project, a person) is never translated, whatever it is called. */
const asName = (text: string) =>
  text
    .split(", ")
    .map((one) => (LATIN_OR_DIGIT.test(one) ? ltr(one) : one))
    .join("، ");

/** A value that is one of a few words ("app", the authenticator app), or a list of them. */
const asWord = (text: string): string =>
  text.includes(", ")
    ? text.split(", ").map(asWord).join("، ")
    : (own(names.words, text.toLowerCase()) ?? own(PERMISSIONS, text) ?? asName(text));

/** {word} is one of the words, {permission} a right; {} is a name. */
const shownAs: Record<string, (text: string) => string> = { "{word}": asWord, "{permission}": asWord };

interface Pattern {
  test: RegExp;
  arabic: string;
  holes: string[];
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
      return { test: new RegExp(`^${source}$`), arabic, holes: kinds, weight: fixed.join("").length };
    })
    .sort((a, b) => b.weight - a.weight);
}
/** A right is written with a full stop in it: "projects.manage". */
const hole = (kind: string) => (kind === "{permission}" ? "([a-z_]+\\.[a-z_]+)" : "(.+?)");

const compiled = new Map<Table, Pattern[]>();
function find(table: Table, text: string): string | null {
  const exact = own(table, text);
  if (exact) return exact;
  if (!compiled.has(table)) compiled.set(table, patterns(table));
  for (const { test, arabic, holes } of compiled.get(table)!) {
    const found = test.exec(text);
    if (found)
      return arabic.replace(/\{(\d)\}/g, (_, place: string) => {
        const at = Number(place);
        return (shownAs[holes[at - 1]!] ?? asName)(found[at]!);
      });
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
  if (instance && own(names.slugs, slug)) return `${own(names.slugs, slug)} في ${asName(instance)}`;
  const noted = NOTE.exec(text);
  const base = noted && action(noted[1]!);
  if (base) return `${base} (${find(names.notes, noted[2]!)})`;
  return find(names.actions, text) ?? titled(text);
}

function refusal(text: string): string | null {
  const early = /^refused: (.+)$/.exec(text);
  const [, thing = "", why] = (early && NOTE.exec(early[1]!)) ?? [];
  if (early && why && !action(early[1]!) && own(names.notes, why))
    return `رُفض: ${asWord(thing)} (${own(names.notes, why)})`;
  if (early) return `رُفض: ${action(early[1]!) ?? asWord(early[1]!)}`;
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
  if (instance) return `إجراء على البيئة: ${titled(instance[1]!) ?? asName(instance[1]!)}`;
  const noted = NOTE.exec(text);
  if (noted) {
    const base = own(names.events, noted[1]!) ?? titled(noted[1]!);
    if (base && own(names.notes, noted[2]!)) return `${base} (${own(names.notes, noted[2]!)})`;
    if (base) return titled(text) ?? `${base} (${find(names.notes, noted[2]!)})`;
  }
  return find(names.events, text) ?? titled(text);
}

const cache = new Map<string, string>();

/** An event of a database upgrade's own history; the audit log has it as "database upgrade: <event>". */
export function upgradeEvent(event: string): string {
  const shown = auditAction(`database upgrade: ${event}`);
  return shown.startsWith("database upgrade: ") ? event : shown.replace(/^[^:]+: /, "");
}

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
