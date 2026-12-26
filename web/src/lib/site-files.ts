// The files of `bench backup --with-files`, by their names as bench gives them (the server decides again:
// frameworks/frappe/incoming.py). The uploads are named after these parts there.

export type SitePart = "database.sql.gz" | "files.tar" | "private-files.tar" | "site_config.json";

/** In the order people see them; the first is needed. */
export const SITE_PARTS: SitePart[] = ["database.sql.gz", "files.tar", "private-files.tar", "site_config.json"];

export function sitePart(name: string): SitePart | null {
  if (/private-files(-enc)?\.(tar|tgz|tar\.gz)$/i.test(name)) return "private-files.tar";
  if (/files(-enc)?\.(tar|tgz|tar\.gz)$/i.test(name)) return "files.tar";
  if (/\.sql\.gz$/i.test(name)) return "database.sql.gz";
  if (/site_config.*\.json$/i.test(name)) return "site_config.json";
  return null;
}

export type SiteFiles = Partial<Record<SitePart, File>>;

/** `chosen` added to what was chosen before (a part chosen again replaces the earlier one), and the names of files that
 *  are no part of a backup. */
export function addSiteFiles(before: SiteFiles, chosen: Iterable<File>): { files: SiteFiles; unknown: string[] } {
  const files = { ...before };
  const unknown: string[] = [];
  for (const file of chosen) {
    const part = sitePart(file.name);
    if (part) files[part] = file;
    else unknown.push(file.name);
  }
  return { files, unknown };
}
