// The apps chosen on the New instance page for a framework whose code is a set of apps, as POST /instances takes them.

import type { OfferedApp } from "@/api/types";

/** An app added by the address of its repository. */
export interface ExtraApp {
  key: number;
  url: string;
  name: string;
  ref: string;
}

const NAME = /^[a-z][a-z0-9_]*$/;

/** The name an app most likely has, from its address: the repository's, as a Python package is written. */
export const appNameOf = (url: string): string =>
  (url.replace(/\/+$/, "").split("/").pop() ?? "")
    .replace(/\.git$/, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^[^a-z]+|_+$/g, "");

/** What is sent, in the order it is installed; null while something is missing: a release, an address, a name or a
 *  branch, or while two apps have the same name. */
export function wantedApps(
  offered: OfferedApp[],
  without: string[],
  releases: Record<string, string>,
  extra: ExtraApp[],
): { name: string; url: string; ref: string }[] | null {
  const chosen = offered
    .filter((app) => app.required || !without.includes(app.name))
    .map((app) => ({ name: app.name, url: app.url, ref: releases[app.name] ?? app.releases[0] ?? "" }));
  const added = extra.map(({ name, url, ref }) => ({ name: name.trim(), url: url.trim(), ref }));
  const all = [...chosen, ...added];
  const complete = all.every((app) => NAME.test(app.name) && app.url && app.ref);
  const twice = new Set(all.map((app) => app.name)).size !== all.length;
  return chosen.length && complete && !twice ? all : null;
}
