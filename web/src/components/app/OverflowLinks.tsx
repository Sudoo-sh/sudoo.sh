// A row of tab links that may be longer than its width (a project's tabs, an instance's tabs). Every tab stays in the
// row, which scrolls sideways (wheel, trackpad, keyboard: lib/tabs-wheel.ts makes a mouse wheel scroll it too). A More
// button after the row lists the tabs out of sight at that moment, at either end: scroll on and the first tabs move
// into More. The open tab is scrolled into view.

import { Ellipsis } from "lucide-react";
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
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
  const row = useRef<HTMLElement>(null);
  const [hidden, setHidden] = useState<number[]>([]);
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
  const currentTo = links.find((link) => link.current)?.to;
  useLayoutEffect(() => {
    const nav = row.current;
    if (!nav) return;
    // the open tab in sight (a tab chosen from More, or a page opened on a tab past the edge)
    nav.querySelector<HTMLElement>('[aria-current="page"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
    measure();
    nav.addEventListener("scroll", measure, { passive: true });
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(nav);
    return () => {
      nav.removeEventListener("scroll", measure);
      observer?.disconnect();
    };
  }, [links.length, currentTo, measure]);
  const out = hidden.map((index) => links[index]).filter((link): link is OverflowLink => !!link);
  const hasCurrent = out.some((link) => link.current);
  return (
    <div className="overflow-links">
      <nav ref={row} className="tabs overflow-links-row" aria-label={label} data-tour={tour}>
        {links.map(({ to, label, icon, current }) => (
          <Link
            key={to}
            to={to}
            viewTransition
            data-tab-link
            className={`tab ${current ? "active" : ""}`}
            aria-current={current ? "page" : undefined}
          >
            {icon} {label}
          </Link>
        ))}
        <TabInk />
      </nav>
      {out.length > 0 && (
        <div className="tabs overflow-links-more">
          <Menu
            trigger={() => (
              <button type="button" data-overflow-trigger className={hasCurrent ? "active" : undefined}>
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
        </div>
      )}
    </div>
  );
}
