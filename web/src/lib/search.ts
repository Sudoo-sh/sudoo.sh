// Search that forgives the way people type: any case, Unicode NFKC, accents and Arabic diacritics ignored, the
// tatweel dropped, and the Arabic letters people swap folded together (أ إ آ ٱ -> ا, ى -> ي, ة -> ه, ؤ -> و, ئ -> ي).
// Words match anywhere (partial words), and every word typed must match something. Used by the Projects list (and
// its highlights) and by the command palette (lib/fuzzy.ts).

const MARKS = /\p{M}/gu;
const TATWEEL = /ـ/g;
const ARABIC: Record<string, string> = {
  أ: "ا",
  إ: "ا",
  آ: "ا",
  ٱ: "ا",
  ى: "ي",
  ة: "ه",
  ؤ: "و",
  ئ: "ي",
};

/** One character (a code point) folded: what it is compared as; "" when it does not count (a mark, the tatweel). */
function foldChar(char: string): string {
  return char
    .normalize("NFKC")
    .normalize("NFD")
    .replace(MARKS, "")
    .replace(TATWEEL, "")
    .toLowerCase()
    .replace(/./gu, (c) => ARABIC[c] ?? c);
}

/** A text folded for comparing (see the top of the file). */
export function fold(text: string): string {
  let out = "";
  for (const char of text) out += foldChar(char);
  return out;
}

/** The words of a query, folded; empty words dropped. */
export function queryWords(query: string): string[] {
  return fold(query).split(/\s+/).filter(Boolean);
}

/** Whether every word of `query` appears (as part of a word, anywhere) in one of `fields`. An empty query matches. */
export function matches(query: string, fields: readonly (string | null | undefined)[]): boolean {
  const words = queryWords(query);
  if (!words.length) return true;
  const folded = fields.filter(Boolean).map((f) => fold(f!));
  return words.every((word) => folded.some((f) => f.includes(word)));
}

/** The parts of `text` the words of `query` cover, as [start, end) ranges of `text` itself (merged, in order), for
 *  highlighting. The folding may change lengths (a mark dropped, a ligature opened), so every folded character keeps
 *  the place of the character it came from. */
export function matchRanges(text: string, query: string): [number, number][] {
  const words = queryWords(query);
  if (!words.length || !text) return [];
  let folded = "";
  const from: number[] = []; // folded index -> start of the original character
  const to: number[] = []; // folded index -> end of the original character
  let at = 0;
  for (const char of text) {
    const part = foldChar(char);
    for (let i = 0; i < part.length; i++) {
      from.push(at);
      to.push(at + char.length);
    }
    folded += part;
    at += char.length;
  }
  const ranges: [number, number][] = [];
  for (const word of words) {
    let start = folded.indexOf(word);
    while (start >= 0) {
      ranges.push([from[start]!, to[start + word.length - 1]!]);
      start = folded.indexOf(word, start + word.length);
    }
  }
  ranges.sort((a, b) => a[0] - b[0]);
  const merged: [number, number][] = [];
  for (const range of ranges) {
    const last = merged.at(-1);
    if (last && range[0] <= last[1]) last[1] = Math.max(last[1], range[1]);
    else merged.push([...range]);
  }
  // a mark that follows a matched letter belongs to it (the highlight never cuts a letter from its diacritic)
  for (const range of merged) while (range[1] < text.length && foldChar(text[range[1]]!) === "") range[1]++;
  return merged;
}
