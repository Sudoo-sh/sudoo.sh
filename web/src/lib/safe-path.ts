// Where to go after signing in: only a path on this site. An address that leaves it ("//host", "/\host",
// "https://host", "javascript:") is dropped and the start page is used.

export function safeNext(value: string | null | undefined, fallback = "/"): string {
  if (!value || !value.startsWith("/")) return fallback;
  if (value.startsWith("//") || value.includes("\\")) return fallback;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(value)) return fallback;
  try {
    const base = "http://panel.invalid";
    const parsed = new URL(value, base);
    if (parsed.origin !== base) return fallback;
  } catch {
    return fallback;
  }
  return value;
}

/** The address of a page the server names (GitHub, a payment page, an instance), for this tab or a new one to go to:
 *  a web address, or "about:blank" for anything else. */
export function webAddress(url: string): string {
  try {
    return /^https?:$/.test(new URL(url, window.location.href).protocol) ? url : "about:blank";
  } catch {
    return "about:blank";
  }
}
