import { Ellipsis } from "lucide-react";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { linksThatFit } from "@/lib/overflow-links";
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
  const meter = useRef<HTMLDivElement>(null);
  const pendingFocus = useRef<string | null>(null);
  const [limit, setLimit] = useState(links.length);
  const overflow = links.slice(limit);
  const hasCurrent = overflow.some((link) => link.current);
  useLayoutEffect(() => {
    const nav = row.current;
    const sizes = meter.current;
    if (!nav || !sizes) return;
    const fit = () => {
      const elements = Array.from(sizes.children);
      const moreWidth = elements.pop()?.getBoundingClientRect().width ?? 0;
      const next = linksThatFit(
        nav.clientWidth,
        parseFloat(getComputedStyle(nav).columnGap) || 0,
        elements.map((item) => item.getBoundingClientRect().width),
        moreWidth,
      );
      const focused = document.activeElement;
      if (focused instanceof HTMLElement && nav.contains(focused)) {
        const index = links.findIndex((link) => link.to === focused.getAttribute("href"));
        if (index >= next) pendingFocus.current = "more";
        if (focused.hasAttribute("data-overflow-trigger") && next === links.length)
          pendingFocus.current = links.find((link) => link.current)?.to ?? links[0]?.to ?? null;
      }
      // A menu lives in a portal. Move focus to its link if a wider row now shows it inline.
      if (focused instanceof HTMLElement && focused.hasAttribute("data-overflow-link")) {
        const index = links.findIndex((link) => link.to === focused.getAttribute("href"));
        if (index >= 0 && index < next) pendingFocus.current = links[index]!.to;
      }
      setLimit(next);
    };
    fit();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(fit);
    observer.observe(nav);
    for (const element of sizes.children) observer.observe(element);
    return () => observer.disconnect();
  }, [links]);
  useLayoutEffect(() => {
    if (!pendingFocus.current) return;
    const target = pendingFocus.current;
    pendingFocus.current = null;
    const element = Array.from(row.current?.querySelectorAll<HTMLElement>("a, button") ?? []).find((item) =>
      target === "more" ? item.hasAttribute("data-overflow-trigger") : item.getAttribute("href") === target,
    );
    element?.focus({ preventScroll: true });
  }, [limit]);
  return (
    <div className="overflow-links">
      <div className="tabs overflow-links-meter" aria-hidden="true" inert ref={meter}>
        {links.map(({ to, icon, label }) => (
          <a key={to}>
            {icon} {label}
          </a>
        ))}
        <button type="button">
          <Ellipsis /> {more}
        </button>
      </div>
      <nav ref={row} className="tabs overflow-links-row" aria-label={label} data-tour={tour}>
        {links.slice(0, limit).map(({ to, label, icon, current }) => (
          <Link
            key={to}
            to={to}
            viewTransition
            className={`tab ${current ? "active" : ""}`}
            aria-current={current ? "page" : undefined}
          >
            {icon} {label}
          </Link>
        ))}
        {overflow.length > 0 && (
          <Menu
            trigger={() => (
              <button type="button" data-overflow-trigger className={hasCurrent ? "active" : undefined}>
                <Ellipsis aria-hidden /> {more}
              </button>
            )}
          >
            {(close) =>
              overflow.map(({ to, label, icon, current }) => (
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
        )}
        {!hasCurrent && <TabInk />}
      </nav>
    </div>
  );
}
