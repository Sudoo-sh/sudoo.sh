// A quantity of memory as people type it ("2GB", "512 MiB", "1.5g"), read the way the backend reads it
// (src/sudoo/config.py memory_text and memory_bytes): any case, 1 GB = 1024 MB as Docker counts.

const UNITS: Record<string, "b" | "k" | "m" | "g"> = {
  b: "b",
  k: "k",
  kb: "k",
  kib: "k",
  m: "m",
  mb: "m",
  mib: "m",
  g: "g",
  gb: "g",
  gib: "g",
};

/** The quantity in Docker units ("2GB" -> "2g", "0" -> "0"), or null when it does not read as one. */
export function memoryText(text: string | number | null | undefined): string | null {
  const found = /^(\d+(?:\.\d+)?)\s*([a-z]*)$/.exec(
    String(text ?? "")
      .trim()
      .toLowerCase(),
  );
  if (!found) return null;
  const [, amount, unit] = found;
  if (!unit) return Number(amount) === 0 ? "0" : null;
  return unit in UNITS ? `${amount}${UNITS[unit]}` : null;
}

/** Bytes of a quantity ("512m", "4GB"); 0 for "0" or anything that does not read. */
export function memoryBytes(text: string | number | null | undefined): number {
  const normal = memoryText(text);
  if (!normal || normal === "0") return 0;
  return Number(normal.slice(0, -1)) * 1024 ** "bkmg".indexOf(normal.slice(-1));
}
