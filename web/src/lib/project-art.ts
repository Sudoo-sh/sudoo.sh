// A project without an uploaded picture is drawn: its icon is the initials of its name on a colour chosen from the
// name, its banner a soft gradient of the same colour. The same name always gives the same colours (so a card, the
// project's page and the palette agree), and nothing is fetched.

/** The first letters of the first two words of a name ("Daet Kall" -> "DK", "مشروع جديد" -> "مج"); "?" for none. */
export function initialsOf(name: string): string {
  const words = name
    .normalize("NFKC")
    .split(/[\s\-_./]+/u)
    .filter(Boolean);
  const letters = words.map((w) => Array.from(w.replace(/^[^\p{L}\p{N}]+/u, ""))[0] ?? "").filter(Boolean);
  const two = letters.slice(0, 2).join("");
  return two ? two.toLocaleUpperCase() : "?";
}

/** A number from 0 to 359 chosen by the name (FNV-1a over its normalised, lower-cased letters). */
export function hueOf(name: string): number {
  let hash = 0x811c9dc5;
  for (const char of name.normalize("NFKC").toLocaleLowerCase().replace(/\s+/g, " ").trim()) {
    hash ^= char.codePointAt(0)!;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash % 360;
}

/** The colours of a project's drawn icon and banner: a deep colour for the icon (white initials on it keep a
 *  contrast of at least 4.5 : 1) and a soft gradient, light and dark themes alike (it is a tint over the surface). */
export function artOf(name: string): { icon: string; banner: string } {
  const hue = hueOf(name);
  const other = (hue + 38) % 360;
  return {
    icon: `hsl(${hue} 52% 36%)`,
    banner: `linear-gradient(120deg, hsl(${hue} 70% 62% / 0.34), hsl(${other} 70% 58% / 0.22))`,
  };
}

export type PictureKind = "icon" | "banner";
export const PICTURE_LIMIT: Record<PictureKind, number> = { icon: 256 * 1024, banner: 1024 * 1024 };
const TYPES = ["image/png", "image/jpeg", "image/svg+xml", "image/webp"];

/** What is wrong with a chosen file before it is sent, or null (the server decides by the file's own bytes). */
export function pictureProblem(kind: PictureKind, file: { size: number; type: string }): "wrongType" | "tooBig" | null {
  if (!TYPES.includes(file.type)) return "wrongType";
  return file.size > PICTURE_LIMIT[kind] ? "tooBig" : null;
}
