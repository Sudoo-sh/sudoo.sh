// The browser tab's title: the page's own name first (as the breadcrumb shows it, in the language shown), then the
// panel's name, so tabs, the history and screen readers tell the pages apart ("Instances · Sudoo.sh").
// Pages inside the panel's frame get it from the top bar (components/Shell.tsx); pages outside it (sign-in, the
// public status page, the licence, the client portal) call useDocumentTitle themselves.

import { useEffect } from "react";

/** The panel's name after every page's name. */
export const BRAND = "Sudoo.sh";

/** The title of a page from its names, the most specific first ("E-mail", "Settings"); empty ones are left out. */
export function pageTitle(names: readonly (string | null | undefined)[], brand: string = BRAND): string {
  return [...names.map((name) => name?.trim()).filter(Boolean), brand].join(" · ");
}

/** The browser tab's title while the component is shown: `names`, then the panel's name. Nothing changes while no
 *  name is known yet (a page still loading); the title the page had comes back when it closes. */
export function useDocumentTitle(names: readonly (string | null | undefined)[]) {
  const title = names.some((name) => name?.trim()) ? pageTitle(names) : null;
  useEffect(() => {
    if (!title) return;
    const before = document.title;
    document.title = title;
    return () => {
      document.title = before;
    };
  }, [title]);
}
