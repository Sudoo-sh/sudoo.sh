// The demo's profile pictures (src/sudoo/account_pictures.py): an original illustrated avatar for every sample person
// (art/people/<name>.svg, drawn for the demo; none is a photo or a face of a real person), or the picture the visitor
// chose themselves in this tab (kept in memory, gone at reload). The real panel sends `picture_url` in every answer that
// lists people; here decorate() adds it to the demo's answers in one place, the way the server does.

import { session, setting } from "./state";

const files = import.meta.glob("../art/people/*.svg", { eager: true, query: "?url", import: "default" }) as Record<
  string,
  string
>;

const art = new Map<string, string>();
for (const [path, url] of Object.entries(files)) art.set(/([^/]+)\.svg$/.exec(path)![1]!, url);

/** The pictures people chose in this visit: account name to a data: address, with what the picture window shows. */
const own = new Map<string, { url: string; bytes: number; type: string }>();

const key = (name: string) => name.replace(/\./g, "-");

/** The address of a person's picture, or null: none, or ACCOUNT_PICTURES is off. */
export function pictureOf(name: string): string | null {
  if (setting("account_pictures") === false) return null;
  return own.get(name)?.url ?? art.get(key(name)) ?? null;
}

export const hasOwnPicture = (name: string) => own.has(name);

export function chosePicture(name: string, url: string, bytes: number, type: string) {
  own.set(name, { url, bytes, type });
}

export const droppedPicture = (name: string) => own.delete(name);

export function detailsOf(name: string) {
  const mine = own.get(name);
  if (mine) return { width: 0, height: 0, bytes: mine.bytes, media_type: mine.type };
  return art.has(key(name)) ? { width: 0, height: 0, bytes: 2400, media_type: "image/svg+xml" } : null;
}

const isPerson = (name: string) => art.has(key(name)) || own.has(name);

/**
 * The picture of a commit's author in the demo: the sample person with that first name ("Ines Haddad" is Ines), the
 * housekeeping bot's own, or the visitor's picture for "you". The real panel sends none for a git author (it is not an
 * account), so the build history shows the initials there.
 */
export function authorPictureOf(author: string): string | null {
  if (setting("account_pictures") === false) return null;
  if (author === "you") return pictureOf(session.user);
  const first = author.trim().split(/\s+/)[0]?.toLowerCase() ?? "";
  return art.get(first) ?? null;
}

/** Adds `picture_url` (and `by_picture_url`) to every person in a demo answer; call it on a copy. */
export function decorate<T>(value: T): T {
  if (Array.isArray(value)) {
    for (const item of value) decorate(item);
  } else if (value && typeof value === "object") {
    const item = value as Record<string, unknown>;
    const account =
      typeof item.user === "string" && (typeof item.display_name === "string" || typeof item.event === "string")
        ? item.user
        : typeof item.name === "string" && typeof item.display_name === "string"
          ? item.name
          : null;
    if (account && isPerson(account)) item.picture_url = pictureOf(account);
    if (typeof item.by === "string" && isPerson(item.by)) item.by_picture_url = pictureOf(item.by);
    if (typeof item.author === "string" && typeof item.subject === "string")
      item.author_picture_url = authorPictureOf(item.author);
    for (const child of Object.values(item)) if (child && typeof child === "object") decorate(child);
  }
  return value;
}
