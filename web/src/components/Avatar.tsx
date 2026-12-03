// A person's avatar, the one place the panel draws one: their picture (the address the server sends as picture_url,
// src/sudoo/account_pictures.py) or, without one (or while it does not load, or the panel has pictures off), their
// initials. The box has its size from the start, so nothing moves when a picture arrives. The picture is decoration
// next to the person's name, so it is hidden from screen readers; where the avatar stands alone, give it a `label`.

import { useState, type CSSProperties } from "react";
import { initials } from "@/lib/initials";

/** The letters on an avatar from a display name (or an account name): the first character of its first and last
 *  word, in capitals. */
export function initialsOfName(name: string): string {
  const words = name.split(/[\s._-]+/).filter(Boolean);
  if (words.length === 0) return "?";
  return initials(words[0], words.length > 1 ? words.at(-1) : "").toLocaleUpperCase();
}

/** A hue from the name: the same name, the same colour. */
export function hueOf(name: string): number {
  let hash = 0;
  for (const char of name) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
  return hash % 360;
}

export function Avatar({
  name,
  picture,
  size,
  className = "avatar",
  hued = false,
  label,
}: {
  /** the person's display name (or account name) */
  name: string;
  /** picture_url of the person: null or missing shows the initials */
  picture?: string | null;
  /** the width and height in pixels; without it the class decides */
  size?: number;
  /** the class that gives the avatar its look where it stands (".avatar" by default) */
  className?: string;
  /** the initials on a colour of their own (build history) */
  hued?: boolean;
  /** names the avatar for screen readers where no name stands next to it */
  label?: string;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const shown = picture && failed !== picture ? picture : null;
  const style = {
    ...(size ? { width: size, height: size } : {}),
    ...(hued ? { "--hue": hueOf(name) } : {}),
  } as CSSProperties;
  return (
    <span
      className={`${className} avatar-box`}
      data-picture={shown ? "yes" : "no"}
      style={style}
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    >
      {shown ? (
        <img src={shown} alt="" loading="lazy" draggable={false} onError={() => setFailed(picture ?? null)} />
      ) : (
        <bdi>{initialsOfName(name)}</bdi>
      )}
    </span>
  );
}
