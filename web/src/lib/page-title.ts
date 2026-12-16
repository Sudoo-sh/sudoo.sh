// The browser tab's title: the page's own name first (as the breadcrumb shows it, in the language shown), then the
// panel's name, so tabs, the history and screen readers tell the pages apart ("Instances · Sudoo.sh").

/** The panel's name after every page's name. */
export const BRAND = "Sudoo.sh";

/** The title of a page from its names, the most specific first ("E-mail", "Settings"); empty ones are left out. */
export function pageTitle(names: readonly (string | null | undefined)[], brand: string = BRAND): string {
  return [...names.map((name) => name?.trim()).filter(Boolean), brand].join(" · ");
}
