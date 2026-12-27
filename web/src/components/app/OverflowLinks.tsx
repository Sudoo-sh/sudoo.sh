// A row of tab links that may be longer than its width (a project's tabs, an instance's tabs). The row does not scroll:
// the tabs fill it from its start, and a More button after it lists those that do not fit. The open tab is always in
// the row; one chosen from More takes the last place in it (lib/overflow-links.ts).
//
// More takes room from the row, so the order matters: first whether More is needed at all (the tabs are longer than
// the row and More together), then, with More's room taken, which tabs do not fit. All of it happens before the row is
// first drawn (layout effects, and flushSync when the size changes), so no tab is ever shown cut at the row's edge, and
// More does not move once drawn. A tab that More lists stays in the page, out of sight, so that it can be measured.

import { Ellipsis } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { flushSync } from "react-dom";
import { Link } from "react-router";
import { hiddenLinks } from "@/lib/overflow-links";
import { TabInk } from "./motion";
import { Menu, MenuItem } from "./overlay";

export interface OverflowLink {
  to: string;
  label: string;
  icon: ReactNode;
  current: boolean;
}

export function OverflowLinks({
  label,
  more,
  links,
  tour,
}: {
  label: string;
  more: string;
  links: OverflowLink[];
  /** the guided tour's anchor on the row (lib/tour.ts) */
  tour?: string;
}) {
  const control = useRef<HTMLDivElement>(null);
  const row = useRef<HTMLElement>(null);
  // null until measured: the row is then kept out of sight (with its height), never drawn cut
  const [withMore, setWithMore] = useState<boolean | null>(null);
  const [hidden, setHidden] = useState<number[]>([]);
  // once the row has been drawn, a More that appears later (the window made narrower) fades in
  const drawn = useRef(false);
  const open = links.findIndex((link) => link.current);
  const fit = useCallback(() => {
    const nav = row.current;
    const box = control.current;
    if (!nav || !box) return;
    const widths = Array.from(
      nav.querySelectorAll<HTMLElement>("[data-tab-link]"),
      (item) => item.getBoundingClientRect().width,
    );
    const gap = parseFloat(getComputedStyle(nav).columnGap) || 0;
    // More's own room is not counted against the tabs while it is asked whether they need it
    const need = hiddenLinks(widths, gap, box.clientWidth, open).length > 0;
    setWithMore(need);
    const next = need ? hiddenLinks(widths, gap, nav.clientWidth, open) : [];
    setHidden((current) => (current.join() === next.join() ? current : next));
  }, [open]);
  // More comes or goes first; this runs again with its room taken, still before the row is drawn
  useLayoutEffect(fit, [fit, links.length, withMore]);
  useLayoutEffect(() => {
    const nav = row.current;
    const box = control.current;
    if (!nav || !box || typeof ResizeObserver === "undefined") return;
    // the control resized, or a tab did (its font arrived): decided again before the next frame is drawn
    const observer = new ResizeObserver(() => flushSync(fit));
    observer.observe(box);
    nav.querySelectorAll("[data-tab-link]").forEach((item) => observer.observe(item));
    return () => observer.disconnect();
  }, [links.length, fit]);
  useEffect(() => {
    if (withMore !== null) drawn.current = true;
  }, [withMore]);
  const out = hidden.map((index) => links[index]).filter((link): link is OverflowLink => !!link);
  return (
    <div ref={control} className="overflow-links" data-measured={withMore === null ? undefined : ""}>
      <nav ref={row} className="tabs overflow-links-row" aria-label={label} data-tour={tour}>
        {links.map(({ to, label, icon, current }, index) => (
          <Link
            key={to}
            to={to}
            viewTransition
            data-tab-link
            data-out={hidden.includes(index) ? "" : undefined}
            className={`tab ${current ? "active" : ""}`}
            aria-current={current ? "page" : undefined}
          >
            {icon} {label}
          </Link>
        ))}
        <TabInk />
      </nav>
      {withMore && (
        <MoreSlot fade={drawn}>
          <Menu
            trigger={() => (
              <button type="button" data-overflow-trigger>
                <Ellipsis aria-hidden /> {more}
              </button>
            )}
          >
            {(close) =>
              out.map(({ to, label, icon }) => (
                <MenuItem asChild key={to}>
                  <Link to={to} viewTransition onClick={close} data-overflow-link>
                    {icon} {label}
                  </Link>
                </MenuItem>
              ))
            }
          </Menu>
        </MoreSlot>
      )}
    </div>
  );
}

/** More's place after the row. It fades in only when it appears after the row was first drawn (the window made
 *  narrower), never on the first frame. */
function MoreSlot({ fade, children }: { fade: RefObject<boolean>; children: ReactNode }) {
  const [enter] = useState(() => fade.current);
  return (
    <div className="overflow-links-more" data-enter={enter ? "" : undefined}>
      {children}
    </div>
  );
}
