// Going to GitHub and coming back: which repository is being connected is remembered in this browser while the person is
// on GitHub's pages, so the page GitHub sends them back to (pages/GitHub.tsx, GitHubReturnPage) can go on with it.

import { webAddress } from "@/lib/safe-path";

const KEY = "sudoo.connect-repository";
const VALID_MS = 60 * 60 * 1000; // GitHub's own code is valid for an hour too

export interface Away {
  repo: string;
  /** GitHub was opened in another tab: the page the person came from still waits in the first one */
  tab: boolean;
}

export function rememberAway(away: Away): void {
  try {
    localStorage.setItem(KEY, JSON.stringify({ ...away, at: Date.now() }));
  } catch {
    // no storage: the person finds the repository on Code access, with "Finish setup"
  }
}

export function away(): Away | null {
  try {
    const kept = JSON.parse(localStorage.getItem(KEY) ?? "null") as (Away & { at: number }) | null;
    if (!kept || typeof kept.repo !== "string" || Date.now() - kept.at > VALID_MS) return null;
    return { repo: kept.repo, tab: kept.tab === true };
  } catch {
    return null;
  }
}

export function forgetAway(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // nothing was kept
  }
}

/** The browser posts the manifest to GitHub as a form (GitHub's App Manifest flow), leaving the panel, or in `target`. */
export function postToGitHub(action: string, manifest: unknown, target?: string) {
  const form = document.createElement("form");
  form.method = "post";
  form.action = webAddress(action);
  if (target) form.target = target;
  const input = document.createElement("input");
  input.type = "hidden";
  input.name = "manifest";
  input.value = JSON.stringify(manifest);
  form.appendChild(input);
  document.body.appendChild(form);
  form.submit();
  form.remove();
}

/** Something a person may have pasted as a repository: worth asking the server about. */
export const looksLikeRepository = (text: string) =>
  /^(?:\S*github\.com[/:]+[\w-]+\/[\w.-]+\S*|[\w-]+\/[\w.-]+)$/i.test(text.trim());
