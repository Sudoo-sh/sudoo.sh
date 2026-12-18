// A row of tab links that may be longer than its width (a project's tabs, an instance's tabs). Every tab stays in the
// row, which scrolls sideways (wheel, trackpad, keyboard: lib/tabs-wheel.ts makes a mouse wheel scroll it too). A More
// button after the row lists the tabs out of sight at that moment, at either end: scroll on and the first tabs move
// into More. The open tab is scrolled into view.
//
// More takes room from the row, so the order matters: first whether More is needed at all (the tabs are longer than
// the row and More together), then, with More's room taken, the open tab is brought into sight and the tabs out of
// sight are listed. All of it happens before the row is first drawn (layout effects, and flushSync when the size
// changes), so no tab is drawn cut that More then covers, and More does not move once drawn. A tab More lists is
// not drawn in the row either, so none is ever shown cut at the row's edge. More is drawn as the
// selected tab only while the open tab is one of the tabs it lists.

import { Ellipsis } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { flushSync } from "react-dom";
import { Link } from "react-router";
import { hiddenLinks, moreIsSelected, needsMore } from "@/lib/overflow-links";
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
  const measure = useCallback(() => {
    const nav = row.current;
    if (!nav) return;
    const items = Array.from(nav.querySelectorAll<HTMLElement>("[data-tab-link]"));
    const next = hiddenLinks(
      nav.getBoundingClientRect(),
      items.map((item) => item.getBoundingClientRect()),
    );
    setHidden((current) => (current.join() === next.join() ? current : next));
  }, []);
  const decide = useCallback(() => {
    const nav = row.current;
    const box = control.current;
    if (!nav || !box) return null;
    return needsMore(nav.scrollWidth, box.clientWidth);
  }, []);
  const currentTo = links.find((link) => link.current)?.to;
  useLayoutEffect(() => {
    const nav = row.current;
    if (!nav) return;
    const need = decide();
    // More comes or goes first; this runs again with its room taken, still before the row is drawn
    if (need !== withMore) {
      setWithMore(need);
      return;
    }
    showOpenTab(nav);
    measure();
  }, [links.length, currentTo, withMore, decide, measure]);
  useLayoutEffect(() => {
    const nav = row.current;
    const box = control.current;
    if (!nav || !box) return;
    nav.addEventListener("scroll", measure, { passive: true });
    // the control resized, or a tab did (its font arrived): decided again before the next frame is drawn
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(() =>
            flushSync(() => {
              setWithMore(decide());
              showOpenTab(nav);
              measure();
            }),
          );
    observer?.observe(box);
    nav.querySelectorAll("[data-tab-link]").forEach((item) => observer?.observe(item));
    return () => {
      nav.removeEventListener("scroll", measure);
      observer?.disconnect();
    };
  }, [links.length, decide, measure]);
  useEffect(() => {
    if (withMore === null) return;
    drawn.current = true;
    // from now on a tab fades in and out of the row as it is scrolled (lists it in More or not); never on the first frame
    control.current?.setAttribute("data-drawn", "");
  }, [withMore]);
  const out = hidden.map((index) => links[index]).filter((link): link is OverflowLink => !!link);
  const selected = moreIsSelected(links, hidden);
  return (
    <div ref={control} className="overflow-links" data-measured={withMore === null ? undefined : ""}>
      <nav ref={row} className="tabs overflow-links-row" aria-label={label} data-tour={tour}>
        {links.map(({ to, label, icon, current }, index) => (
          <Link
            key={to}
            to={to}
            viewTransition
            data-tab-link
            // listed in More: not drawn cut at the row's edge (back in sight as it is scrolled fully in)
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
              <button type="button" data-overflow-trigger className={selected ? "active" : undefined}>
                <Ellipsis aria-hidden /> {more}
              </button>
            )}
          >
            {(close) =>
              out.map(({ to, label, icon, current }) => (
                <MenuItem asChild key={to}>
                  <Link
                    to={to}
                    viewTransition
                    onClick={close}
                    data-overflow-link
                    aria-current={current ? "page" : undefined}
                  >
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

/** The open tab in sight in the row, beside More (a tab chosen from More, a page opened on a tab past the edge, the
 *  window made narrower). Only the row scrolls, sideways and by the least amount: never the page. */
function showOpenTab(nav: HTMLElement) {
  const tab = nav.querySelector<HTMLElement>('[aria-current="page"]');
  if (!tab) return;
  const row = nav.getBoundingClientRect();
  const { left, right } = tab.getBoundingClientRect();
  if (left < row.left) nav.scrollLeft -= row.left - left;
  else if (right > row.right) nav.scrollLeft += Math.min(right - row.right, left - row.left);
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
