// The menu a right click opens on a row, a card or a branch: the same actions as its "..." menu or its buttons, from
// the one definition the page has for them, so what a role may do, what is disabled and what asks first cannot differ.
// The rules for when the browser's own menu stays are in lib/row-menu.ts (PANEL_CONTEXT_MENU switches ours off).
//
// It is the panel's usual menu (shadcn's DropdownMenu) opened at a point, not Radix's ContextMenu: that one always
// opens to the right, also in Arabic, and takes a finger's long press, which scrolls and moves branches here.

import { Copy, ExternalLink, Link2 } from "lucide-react";
import { Slot } from "radix-ui";
import { useCallback, useRef, useState, type MouseEvent, type ReactElement, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useHref } from "react-router";
import { useDirection } from "@/components/ui/direction";
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import { fromKeyboard, leaveToBrowser } from "@/lib/row-menu";
import { focusBack, MenuItem, MenuSeparator, useToast } from "./overlay";

/** The actions of a row, told how to close the menu they are in: what `Menu` takes as its children. */
export type RowItems = (close: () => void) => ReactNode;

interface Links {
  /** the row's own page in the panel: Open in new tab, Copy link */
  to?: string;
  /** the address of what the row stands for (an Odoo): Copy address */
  address?: string | null;
}

export function RowMenu({
  label,
  items,
  to,
  address,
  children,
}: Links & {
  /** what the menu is called by a screen reader: the same as its "..." button */
  label: string;
  /** none: the person has no action on this row */
  items?: RowItems;
  /** the row itself: one element. The link in it that opens it carries data-row-link */
  children: ReactElement;
}) {
  const [open, setOpen] = useState(false);
  // where it opened; null until the first time, so that a long list draws nothing more than its rows
  const [at, setAt] = useState<{ x: number; y: number } | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const close = useCallback(() => setOpen(false), []);
  const rtl = useDirection() === "rtl";
  const show = (event: MouseEvent<HTMLElement>) => {
    if (!items && !to && !address) return;
    if (leaveToBrowser(event.nativeEvent, event.currentTarget)) return;
    event.preventDefault();
    const focused = document.activeElement;
    opener.current = focused instanceof HTMLElement && focused !== document.body ? focused : null;
    if (fromKeyboard(event.nativeEvent)) {
      const box = (event.target as Element).getBoundingClientRect();
      setAt({ x: rtl ? box.right : box.left, y: box.bottom });
    } else setAt({ x: event.clientX, y: event.clientY });
    setOpen(true);
  };
  return (
    <>
      <Slot.Root onContextMenu={show}>{children}</Slot.Root>
      {at && (
        <DropdownMenu open={open} onOpenChange={setOpen}>
          {/* a point of the window: in the body, because a card that moves or blurs would be what it is placed in */}
          {createPortal(
            <DropdownMenuTrigger asChild aria-haspopup={undefined} aria-expanded={undefined} aria-controls={undefined}>
              <span className="row-menu-point" aria-hidden style={{ left: at.x, top: at.y }} />
            </DropdownMenuTrigger>,
            document.body,
          )}
          <DropdownMenuContent
            // another place, another menu: Radix places it again only when it is a new one
            key={`${at.x},${at.y}`}
            align="start"
            sideOffset={2}
            collisionPadding={8}
            className="menu"
            aria-labelledby={undefined}
            aria-label={label}
            // letting the right button go over an item does not choose it (Linux and macOS open the menu on the press)
            onPointerUpCapture={(event) => event.button === 2 && event.stopPropagation()}
            onCloseAutoFocus={(event) => focusBack(event, opener.current)}
          >
            <OwnLinks to={to} address={address} />
            {items && (to || address) && <MenuSeparator />}
            {items?.(close)}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </>
  );
}

function OwnLinks({ to, address }: Links) {
  const t = useT(common).common;
  const toast = useToast();
  const href = useHref(to ?? "");
  const copy = (value: string) => async () => {
    try {
      await navigator.clipboard.writeText(value);
      toast("success", t.copied);
    } catch {
      toast("error", t.notCopied, value); // no clipboard (an old browser, a page without permission)
    }
  };
  return (
    <>
      {to && (
        <>
          <MenuItem asChild>
            <a href={href} target="_blank" rel="noreferrer">
              <ExternalLink className="flip-rtl" aria-hidden /> {t.openInNewTab}
            </a>
          </MenuItem>
          <MenuItem onSelect={copy(new URL(href, window.location.origin).href)}>
            <Link2 aria-hidden /> {t.copyLink}
          </MenuItem>
        </>
      )}
      {address && (
        <MenuItem onSelect={copy(address)}>
          <Copy aria-hidden /> {t.copyAddress}
        </MenuItem>
      )}
    </>
  );
}
