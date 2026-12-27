// A row of tab links that may be longer than its width (a project's tabs, an instance's tabs). The row does not scroll:
// the tabs fill it from its start, and a More button after it lists those that do not fit. The open tab is always in
// the row; one chosen from More takes the last place in it (lib/overflow-links.ts,
// lib/use-fitting-tabs.ts).

import { Ellipsis } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Link } from "react-router";
import { useFittingTabs } from "@/lib/use-fitting-tabs";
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
  const { control, row, withMore, hidden } = useFittingTabs<HTMLDivElement, HTMLElement>(
    links.map((link) => link.to),
    links.findIndex((link) => link.current),
  );
  // once the row has been drawn, a More that appears later (the window made narrower) fades in
  const drawn = useRef(false);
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
