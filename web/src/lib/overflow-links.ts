// Which tabs of a scrolling row (components/app/OverflowLinks.tsx) are out of sight right now: cut by either edge of
// the row or past it. The row's More menu lists exactly these, so a tab scrolled away at either end stays reachable.

export interface Edges {
  left: number;
  right: number;
}

const ROUNDING = 1; // pixels: drawn positions are fractional, a tab touching an edge is still in sight

/** The indexes of the links not fully inside `row`, in their order. */
export function hiddenLinks(row: Edges, links: Edges[]): number[] {
  return links.flatMap((link, index) =>
    link.left < row.left - ROUNDING || link.right > row.right + ROUNDING ? [index] : [],
  );
}
