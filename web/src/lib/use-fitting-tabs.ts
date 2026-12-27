// Which tabs of a row fit, and whether a More button is needed for the others (components/app/OverflowLinks.tsx, the
// tabs of a project and of an instance; components/BranchCommands.tsx, a branch's commands). The row does not scroll.
//
// More takes room from the row, so the order matters: first whether More is needed at all (the tabs are longer than
// the row and More together), then, with More's room taken, which tabs do not fit. All of it happens before the row is
// first drawn (layout effects, and flushSync when the size changes), so no tab is ever shown cut at the row's edge, and
// More does not move once drawn. A tab that More lists stays in the page, out of sight, so that it can be measured.

import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { hiddenLinks } from "./overflow-links";

/** `tabs`: the names of the tabs, in their order (each is an element with data-tab-link inside the row); `open`: the
 *  index of the open one; `edges`: pixels of the control that neither the row nor More can use (its padding).
 *
 *  Put `control` on the element as wide as the row may become, and `row` on the element around the tabs, which takes the
 *  whole width beside More once More is there. `withMore` is null until it is measured: draw the row out of sight then. */
export function useFittingTabs<Control extends HTMLElement, Row extends HTMLElement>(
  tabs: string[],
  open: number,
  edges = 0,
) {
  const control = useRef<Control>(null);
  const row = useRef<Row>(null);
  const [withMore, setWithMore] = useState<boolean | null>(null);
  const [hidden, setHidden] = useState<number[]>([]);
  const names = tabs.join("\n");
  const fit = useCallback(() => {
    if (!row.current || !control.current) return;
    const widths = Array.from(
      row.current.querySelectorAll<HTMLElement>("[data-tab-link]"),
      (item) => item.getBoundingClientRect().width,
    );
    const gap = parseFloat(getComputedStyle(row.current).columnGap) || 0;
    // More's own room is not counted against the tabs while it is asked whether they need it
    const need = hiddenLinks(widths, gap, control.current.clientWidth - edges, open).length > 0;
    setWithMore(need);
    const next = need ? hiddenLinks(widths, gap, row.current.clientWidth, open) : [];
    setHidden((current) => (current.join() === next.join() ? current : next));
  }, [open, edges]);
  // More comes or goes first; this runs again with its room taken, still before the row is drawn
  useLayoutEffect(fit, [fit, names, withMore]);
  useLayoutEffect(() => {
    if (!row.current || !control.current || typeof ResizeObserver === "undefined") return;
    // the control resized, or a tab did (its font arrived): decided again before the next frame is drawn
    const observer = new ResizeObserver(() => flushSync(fit));
    observer.observe(control.current);
    row.current.querySelectorAll("[data-tab-link]").forEach((item) => observer.observe(item));
    return () => observer.disconnect();
  }, [names, fit]);
  return { control, row, withMore, hidden };
}
