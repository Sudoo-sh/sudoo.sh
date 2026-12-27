// Which tabs of a row (components/app/OverflowLinks.tsx) do not fit and are listed in its More menu. The row does not
// scroll: the tabs fill it from its start, and the open tab is always in it, in the last place when it is one of
// those that do not fit.

const ROUNDING = 1; // pixels: drawn widths are fractional

/** The indexes of the tabs that do not fit into `room`, in their order. `widths`: how wide each tab is drawn; `gap`:
 *  the space between two; `open`: the index of the open tab (-1: none). */
export function hiddenLinks(widths: number[], gap: number, room: number, open: number): number[] {
  const width = (indexes: number[]) =>
    indexes.reduce((sum, index) => sum + (widths[index] ?? 0), 0) + gap * Math.max(0, indexes.length - 1);
  const all = widths.map((_, index) => index);
  for (let count = all.length; count >= 0; count--) {
    const shown = all.filter((index) => index < count || index === open);
    if (width(shown) <= room + ROUNDING) return all.filter((index) => !shown.includes(index));
  }
  return all.filter((index) => index !== open); // not even the open tab fits: it stays all the same
}
