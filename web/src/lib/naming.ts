// Names (and Odoo series) worked out the way the server works them out, so a field can show the name the server
// would give when it is left empty.
// Instance names are not here: they must be unique on the server, so GET /instance-plan gives them (usePlan).

const REPO_ID = /^[a-z0-9_.-]+\/[a-z0-9_.-]+$/;

/** "Owner/Repo" as written in a GitHub address or "owner/repo" text, else null (src/sudoo/repos/github.py
 *  repo_name). */
export function repositoryName(address: string): string | null {
  const text = address.trim();
  const match =
    /^(?:https:\/\/github\.com\/|git@github\.com:)(.+?)(?:\.git)?\/?$/.exec(text) ??
    /^([A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+)$/.exec(text);
  const name = match?.[1] ?? "";
  return REPO_ID.test(name.toLowerCase()) && !name.includes("..") ? name : null;
}

/** The Odoo series of a version: "17.0" for "17.0", "17.0+e" or "17.0-20240101", "17.1" for "saas~17.1"; null when
 *  it is not a version (src/sudoo/instances/backups.py series). Data only moves between instances of one series. */
export function odooSeries(version: string): string | null {
  const match = /^(?:saas~)?(\d{1,3})\.(\d{1,2})/.exec(version.trim());
  return match ? `${Number(match[1])}.${Number(match[2])}` : null;
}

/** The repository's own name ("Repo" of "Owner/Repo"), "" when the address is not one: what a new project is called
 *  (projects.create) and the folder of a new submodule (web/v1/instances.py add-submodule) when left empty. */
export function repositoryShortName(address: string): string {
  return repositoryName(address)?.split("/").at(-1) ?? "";
}

/** Control and format characters (Unicode Cc and Cf) and the line and paragraph separators: invisible, or turning
 *  the text around (U+202E, direction marks, zero-width characters). Names may not carry them; Arabic letters and
 *  every other visible character stay allowed (src/sudoo/core/hidden_text.py). */
const HIDDEN = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u;
const HIDDEN_ALL = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/gu;

/** Whether `text` has a character that is invisible or changes the direction of the text (the server refuses it). */
export function hasHiddenCharacters(text: string): boolean {
  return HIDDEN.test(text);
}

/** A name as the server keeps it: Unicode NFKC, without invisible or direction-changing characters, spaces trimmed
 *  and collapsed to one (src/sudoo/projects clean_name). */
export function cleanName(text: string): string {
  return text.normalize("NFKC").replace(HIDDEN_ALL, "").replace(/\s+/g, " ").trim();
}

/** What two project names are compared by, as the server compares them (projects normal_name): cleanName in any
 *  case, so "Daet  Kall", "daet kall" and the full-width "Ｄａｅｔ Ｋａｌｌ" are one name. */
export function normalName(text: string): string {
  // Python's casefold() also folds ß to ss and the final ς to σ
  return cleanName(text).toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ");
}

/** The name a project gets when none is given (projects friendly_name): the repository's own name in words, each
 *  starting with a capital ("daet-kall" -> "Daet Kall"); "" when the address is not a repository. */
export function friendlyName(address: string): string {
  const repo = repositoryShortName(address);
  const words = repo.split(/[\s_.-]+/).filter(Boolean);
  return words.length ? words.map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ") : repo;
}
