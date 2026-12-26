// The parts of an address that come from a name: a branch, an instance, a project, a file. Every value put into the
// path of an address goes through one of these two, so the name stays one name whatever characters it has
// ("fix#12", "50%", "a?b") and the address always means the page or API call it was written for.
// src/path-parts.test.ts checks the whole web app for it.

/** One part of a path: "fix#12" is "fix%2312", and "a/b" is "a%2Fb". */
export function pathPart(value: string | number): string {
  const encoded = encodeURIComponent(value);
  // a browser resolves "." and ".." however they are written: written twice over, they stay a name (an unknown one)
  return /^\.{1,2}$/.test(encoded) ? encoded.replaceAll(".", "%252E") : encoded;
}

/** A name whose slashes are part of the path, as the API reads branch names: "feature/x" stays "feature/x". */
export const pathParts = (value: string): string => value.split("/").map(pathPart).join("/");

/** A part taken from the address the browser is at (location.pathname): it is encoded already, and stays as it is. */
export const partOfAddress = (part: string | undefined): string => part ?? "";

/** Whether a browser would send `path` to another address than the one it says: one with "." or ".." parts. */
export const resolvesElsewhere = (path: string): boolean =>
  /[/\\](\.|%2e){1,2}([/\\]|$)/i.test(path.replace(/[?#].*$/s, ""));
