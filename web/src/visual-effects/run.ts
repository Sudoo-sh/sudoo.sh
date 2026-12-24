// What the page's effect and its small pictures share: the pictures of a package loaded, and the theme followed.

import type { Theme } from "./types";

export function pageTheme(): Theme {
  const chosen = document.documentElement.dataset.theme;
  if (chosen === "light" || chosen === "dark") return chosen;
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** The panel's brand colour in the theme that shows (an administrator may have chosen it). */
export const brandColour = () => getComputedStyle(document.documentElement).getPropertyValue("--brand").trim();

const SNOWED = "sudoo.snowed";
/** How long it has snowed in this visit: kept in the tab, so a reload goes on where it was. */
export const snowedHere = {
  get(): number {
    try {
      return Math.max(0, Number(sessionStorage.getItem(SNOWED)) || 0);
    } catch {
      return 0;
    }
  },
  set(seconds: number) {
    try {
      sessionStorage.setItem(SNOWED, String(Math.round(seconds)));
    } catch {
      /* it begins thin again */
    }
  },
};

/** Calls `change` when the page turns light or dark; gives back how to stop. */
export function followTheme(change: () => void): () => void {
  let theme = pageTheme();
  const look = () => {
    if (pageTheme() === theme) return;
    theme = pageTheme();
    change();
  };
  const root = new MutationObserver(look);
  root.observe(document.documentElement, { attributeFilter: ["data-theme"] });
  const system = window.matchMedia?.("(prefers-color-scheme: dark)");
  system?.addEventListener("change", look);
  return () => {
    root.disconnect();
    system?.removeEventListener("change", look);
  };
}

/** The package's pictures; one that cannot be loaded is left out. */
export async function loadImages(addresses: Record<string, string>): Promise<Map<string, HTMLImageElement>> {
  const found = new Map<string, HTMLImageElement>();
  await Promise.all(
    Object.entries(addresses).map(async ([name, address]) => {
      const image = new Image();
      image.src = address;
      try {
        await image.decode();
        found.set(name, image);
      } catch {
        /* the rest of the effect shows without it */
      }
    }),
  );
  return found;
}

/** Where the page's canvas goes, in the window: beside the sidebar and under the top bar, which is see-through. */
export function pageArea(root: Element) {
  const { left, width } = root.getBoundingClientRect();
  const top = Math.max(0, root.querySelector(".topbar")?.getBoundingClientRect().bottom ?? 0);
  return { left, top, width, height: Math.max(0, window.innerHeight - top) };
}
