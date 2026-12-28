import { CircleAlert, Info, TriangleAlert, X } from "lucide-react";
import {
  createContext,
  lazy,
  Suspense,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentProps,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { Dialog as DialogPrimitive } from "radix-ui";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useDirection } from "@/components/ui/direction";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import { PHONE, useMedia } from "@/lib/media";
import { DURATION, glide, measure } from "@/lib/motion";
import { cn } from "@/lib/utils";
import { FieldNamesProvider } from "./setting-row";
import { Button } from "./basics";
import { SuccessCheck } from "./motion";
import { useNoticeRoom, useSwipe } from "./phone-notices";
import { effectsOn } from "@/lib/effects";
import { DEFAULT_NOTIFY, toastShownFor, type ToastTime } from "@/lib/notify";
import { RevealTitle } from "./effects";

const ModalDrawer = lazy(() => import("./modal-drawer").then((module) => ({ default: module.ModalDrawer })));

/** Open until asked to close; then onClose runs once the exit animation has played (the caller removes it). */
function useClosing(onClose: () => void, ms: number): [boolean, (open: boolean) => void] {
  const [open, setOpen] = useState(true);
  // focus goes back to what had it (the button that opened it) when it closes
  const [before] = useState(() => document.activeElement as HTMLElement | null);
  useEffect(() => () => before?.focus?.({ preventScroll: true }), [before]);
  const done = useRef(onClose);
  done.current = onClose;
  const change = useCallback(
    (next: boolean) => {
      if (next) return;
      setOpen(false);
      setTimeout(() => done.current(), matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : ms);
    },
    [ms],
  );
  return [open, change];
}

/** Focus goes to the first field (or the main button) when a dialog opens, not to its close button. */
function focusFirst(event: Event) {
  const content = event.currentTarget as HTMLElement;
  const first = content.querySelector<HTMLElement>(
    '[autofocus], input:not([type="hidden"]):not([aria-hidden="true"]), textarea, [data-slot="select-trigger"], [data-slot="button"][data-variant="default"]',
  );
  event.preventDefault();
  (first ?? content).focus({ preventScroll: true });
}

/** A press on a toast is not a press outside the dialog or drawer under it: the toast shows above it, and closing the
 *  toast or using its button leaves the dialog open. */
function keepOpenForToasts(event: Event) {
  if (event.target instanceof Element && event.target.closest(".toasts")) event.preventDefault();
}

/** Without a description, the dialog says so (Radix otherwise warns that it has none). */
const quiet = (description: ReactNode) => (description ? {} : { "aria-describedby": undefined });

/** A dialog: shadcn's Dialog on a wider screen, its Drawer (from the bottom edge) on a phone. It is open while it is
 *  drawn; Escape, the close button or a click outside ask it to close, and onClose runs after it has gone. A dialog
 *  opened from inside a settings row does not take the row's title as the name of its fields. */
export function Modal(props: ComponentProps<typeof ModalFrame>) {
  return (
    <FieldNamesProvider value={NO_NAMES}>
      <ModalFrame {...props} />
    </FieldNamesProvider>
  );
}
const NO_NAMES = {};

function ModalFrame({
  title,
  description,
  onClose,
  children,
  footer,
  wide,
}: {
  title: ReactNode;
  description?: ReactNode;
  onClose: () => void;
  children?: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const phone = useMedia(PHONE);
  const [open, setOpen] = useClosing(onClose, phone ? 500 : 200);
  const closeLabel = useT(common).common.close;
  // a plain button: DialogClose (asChild) would put its own data-slot on it, in place of the button's
  const close = (
    <Button variant="ghost" size="sm" icon={<X />} aria-label={closeLabel} onClick={() => setOpen(false)} />
  );
  if (phone)
    return (
      <Suspense fallback={null}>
        <ModalDrawer
          open={open}
          onOpenChange={setOpen}
          title={title}
          description={description}
          footer={footer}
          close={close}
          contentProps={{ onOpenAutoFocus: focusFirst, onInteractOutside: keepOpenForToasts, ...quiet(description) }}
        >
          {children}
        </ModalDrawer>
      </Suspense>
    );
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent
        showCloseButton={false}
        data-wide={wide || undefined}
        onOpenAutoFocus={focusFirst}
        onInteractOutside={keepOpenForToasts}
        {...quiet(description)}
      >
        <DialogHeader className="modal-head">
          <div className="spacer">
            <DialogTitle>
              <RevealTitle>{title}</RevealTitle>
            </DialogTitle>
            {description && <DialogDescription>{description}</DialogDescription>}
          </div>
          {close}
        </DialogHeader>
        {children && <div className="modal-body">{children}</div>}
        {footer && <DialogFooter className="modal-foot">{footer}</DialogFooter>}
      </DialogContent>
    </Dialog>
  );
}

/** A panel that slides in from the inline-end edge (the right; the left in Arabic): shadcn's Sheet. */
export function Drawer({
  title,
  onClose,
  children,
  actions,
  className,
  label,
}: {
  title: ReactNode;
  onClose: () => void;
  children: ReactNode;
  actions?: ReactNode;
  className?: string;
  /** the dialog's name for screen readers, when the title is not plain text */
  label?: string;
}) {
  const [open, setOpen] = useClosing(onClose, 280);
  const closeLabel = useT(common).common.close;
  const end = useDirection() === "rtl" ? "left" : "right";
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent
        side={end}
        showCloseButton={false}
        className={cn("drawer", className)}
        aria-label={label}
        aria-describedby={undefined}
        onInteractOutside={keepOpenForToasts}
        onOpenAutoFocus={(event) => {
          // focus goes to the panel itself, not its first button
          event.preventDefault();
          (event.currentTarget as HTMLElement).focus({ preventScroll: true });
        }}
      >
        <div className="drawer-head">
          {/* the title is the visible heading; label (when given) is what a screen reader announces */}
          <DialogPrimitive.Title asChild>
            <div className="spacer">{title}</div>
          </DialogPrimitive.Title>
          {actions}
          <Button variant="ghost" size="sm" icon={<X />} aria-label={closeLabel} onClick={() => setOpen(false)} />
        </div>
        <div className="drawer-body">{children}</div>
      </SheetContent>
    </Sheet>
  );
}

/** A button that opens a small menu next to it (shadcn's DropdownMenu): it grows from the button, flips above it when
 *  there is no room below, and the arrow keys move through its items. `trigger` draws the button (call `open` from
 *  its onClick); `children` the items (MenuItem, MenuSeparator, MenuLabel), told how to close the menu. */
export function Menu({
  trigger,
  children,
  align = "right",
}: {
  trigger: (open: () => void) => ReactNode;
  children: (close: () => void) => ReactNode;
  align?: "left" | "right";
}) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const anchor = useRef<HTMLSpanElement>(null);
  // The menu's state belongs on the button `trigger` draws, which is what assistive technology reaches: the anchor
  // around it is only where the menu is placed, and a <span> may not carry aria-expanded (Radix would put it there).
  useEffect(() => {
    const button = anchor.current?.querySelector<HTMLElement>("button, a");
    if (!button) return;
    button.setAttribute("aria-haspopup", "menu");
    button.setAttribute("aria-expanded", String(open));
  }, [open]);
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      {/* the menu opens on a press or a key on what `trigger` draws (its `open` has nothing left to do) */}
      <DropdownMenuTrigger
        asChild
        type={undefined}
        aria-haspopup={undefined}
        aria-expanded={undefined}
        aria-controls={undefined}
      >
        <span className="menu-anchor" ref={anchor}>
          {trigger(noop)}
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        // "left" and "right" are for left-to-right pages; in Arabic the menu lines up with the mirrored side
        align={align === "right" ? "end" : "start"}
        sideOffset={6}
        collisionPadding={8}
        className="menu"
        onKeyDown={legacyArrows}
        // back to the button that opened it
        onCloseAutoFocus={(event) => focusBack(event, anchor.current?.querySelector<HTMLElement>("button, a"))}
      >
        {children(close)}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
const noop = () => {};

/** As a menu closes: the focus goes back to what opened it. Unless an item opened a dialog (one the menu is not
 *  inside): the dialog has the focus then, and keeps it. */
export function focusBack(event: Event, opener: HTMLElement | null | undefined) {
  event.preventDefault();
  const dialogs = [...document.querySelectorAll('[role="dialog"], [role="alertdialog"]')];
  if (dialogs.some((dialog) => !dialog.contains(opener ?? null))) return;
  opener?.focus({ preventScroll: true });
}

/** The arrow keys in a menu of plain buttons and links (premium packages built before MenuItem): Radix moves only
 *  between its own items, so here they move between those. */
function legacyArrows(event: KeyboardEvent<HTMLDivElement>) {
  const content = event.currentTarget;
  if (content.querySelector('[role="menuitem"]')) return;
  const items = [...content.querySelectorAll<HTMLElement>("button:not(:disabled), a[href]")];
  if (!items.length) return;
  const at = items.indexOf(document.activeElement as HTMLElement);
  const next = { ArrowDown: at + 1, ArrowUp: at < 0 ? items.length - 1 : at - 1, Home: 0, End: items.length - 1 }[
    event.key
  ];
  if (next == null) return;
  event.preventDefault();
  items[(next + items.length) % items.length]?.focus();
}

/** An item of a Menu: a button, or a link with `asChild`. `danger` draws it red. */
export function MenuItem({ danger, ...props }: ComponentProps<typeof DropdownMenuItem> & { danger?: boolean }) {
  return <DropdownMenuItem variant={danger ? "destructive" : "default"} {...props} />;
}
export { DropdownMenuLabel as MenuLabel, DropdownMenuSeparator as MenuSeparator };

// ---------------------------------------------------------------- toasts

type Tone = "success" | "error" | "info" | "warning";
/** More for a toast: a button that does something (opens a build's log); a toast with one stays until it is closed. */
export interface ToastOptions {
  action?: { label: string; run: () => void };
  /** stays until the person closes it (a failure they must see) */
  sticky?: boolean;
  /** what the toast is about, for screen readers and tests (a notification's id) */
  id?: string;
}
interface Toast {
  id: number;
  tone: Tone;
  title: string;
  text?: string;
  options?: ToastOptions;
  closing?: boolean;
  /** stays until it is closed (sticky, with a button, or the person's choice): it has a close button */
  stays?: boolean;
}
type Push = (tone: Tone, title: string, text?: string, options?: ToastOptions) => void;
const ToastContext = createContext<Push>(() => {});
const ToastTimeContext = createContext<(time: ToastTime) => void>(() => {});

/** Sets how long toasts that close by themselves stay (the person's choice on My account > Notifications). */
export const useSetToastTime = () => useContext(ToastTimeContext);

interface Timer {
  /** milliseconds left before the toast closes */
  left: number;
  /** when the timer last started */
  since: number;
  handle: ReturnType<typeof setTimeout> | null;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const words = useT(common).common;
  const phone = useMedia(PHONE);
  const stack = useRef<HTMLDivElement>(null);
  const time = useRef<ToastTime>(DEFAULT_NOTIFY.toastTime);
  const setTime = useCallback((next: ToastTime) => {
    time.current = next;
  }, []);
  // the toasts that close by themselves: their time stops while the pointer is over the toasts or the keyboard focus
  // is in them, and goes on from where it stopped afterwards
  const timers = useRef(new Map<number, Timer>());
  const held = useRef({ pointer: false, focus: false });
  // on a phone, the one toast that is shown: the time of those waiting behind it does not run (null: all of them run)
  const only = useRef<number | null>(null);
  // FLIP: where the toasts are just before a change, so the ones that stay glide to their new place (a new toast
  // pushes the others up smoothly instead of making them jump)
  const before = useRef<Map<string, DOMRect>>(new Map());
  const change = useCallback((update: (list: Toast[]) => Toast[]) => {
    before.current = stack.current ? measure(toastNodes(stack.current), toastKey) : new Map();
    setToasts(update);
  }, []);
  useLayoutEffect(() => {
    // with the extra effects on, the toasts pile up behind the newest one (styles/_effects.scss) and move by their
    // own transitions; otherwise they stand in a column and glide (FLIP)
    // (on a phone neither: one is shown and the others wait behind it)
    const piled = stack.current ? pile(stack.current, effectsOn() && !phone) : false;
    if (!piled && !phone && stack.current && before.current.size)
      glide(toastNodes(stack.current), before.current, toastKey);
    before.current = new Map();
    // nothing left to point at or focus: the next toast's time runs
    if (toasts.length === 0) held.current = { pointer: false, focus: false };
  }, [toasts, phone]);
  const close = useCallback(
    (id: number) => {
      const timer = timers.current.get(id);
      if (timer?.handle) clearTimeout(timer.handle);
      timers.current.delete(id);
      // it leaves the way it came (quicker than it arrived), then the space it took closes
      setToasts((list) => list.map((t) => (t.id === id ? { ...t, closing: true } : t)));
      setTimeout(() => change((list) => list.filter((t) => t.id !== id)), DURATION.ui);
    },
    [change],
  );
  const start = useCallback(
    (id: number) => {
      const timer = timers.current.get(id);
      if (!timer || timer.handle || (only.current !== null && only.current !== id)) return;
      timer.since = Date.now();
      timer.handle = setTimeout(() => close(id), timer.left);
    },
    [close],
  );
  const hold = useCallback(() => {
    const now = Date.now();
    for (const timer of timers.current.values()) {
      if (!timer.handle) continue;
      clearTimeout(timer.handle);
      timer.handle = null;
      timer.left = Math.max(0, timer.left - (now - timer.since));
    }
  }, []);
  const release = useCallback(() => {
    if (held.current.pointer || held.current.focus) return;
    for (const id of timers.current.keys()) start(id);
  }, [start]);
  const push = useCallback<Push>(
    (tone, title, text, options) => {
      const id = Date.now() + Math.random();
      // a toast with a button stays until it is closed: its button may be the only way to what it is about
      const shown = options?.sticky || options?.action ? null : toastShownFor(tone, time.current);
      const stays = shown === null;
      // the oldest toast that closes by itself makes room first; those that stay until closed are kept
      change((list) => {
        const next = [...list, { id, tone, title, text, options, stays }];
        while (next.length > 4) {
          const index = next.findIndex((t) => !t.stays);
          next.splice(index === -1 ? 0 : index, 1);
        }
        return next;
      });
      if (shown === null) return;
      timers.current.set(id, { left: shown, since: 0, handle: null });
      if (!held.current.pointer && !held.current.focus) start(id);
    },
    [change, start],
  );
  // on a phone the newest is shown in full, the others are counted behind it (components/app/phone-notices.ts)
  const waiting = phone ? toasts.filter((toast) => !toast.closing) : [];
  const front = waiting.at(-1);
  const more = waiting.length - 1;
  useNoticeRoom(stack, front ? { id: front.id, stays: !!front.stays, more } : null);
  const frontId = front?.id ?? null;
  useLayoutEffect(() => {
    only.current = frontId;
    // the focus was in a toast that now waits behind (or has gone): it holds no time any more
    const active = document.activeElement;
    if (frontId !== null && (!stack.current?.contains(active) || active?.closest("[inert]")))
      held.current.focus = false;
    hold();
    release();
  }, [frontId, hold, release]);
  const swiping = useSwipe((id) => {
    // the finger that swiped it away was over it: the time of the others goes on
    held.current.pointer = false;
    close(id);
    release();
  });
  const icon = { success: <SuccessCheck />, error: <CircleAlert />, info: <Info />, warning: <TriangleAlert /> };
  return (
    <ToastContext.Provider value={push}>
      <ToastTimeContext.Provider value={setTime}>{children}</ToastTimeContext.Provider>
      {createPortal(
        <div
          className="toasts"
          aria-live="polite"
          ref={stack}
          onPointerEnter={() => {
            held.current.pointer = true;
            hold();
          }}
          onPointerLeave={() => {
            held.current.pointer = false;
            release();
          }}
          onFocus={() => {
            held.current.focus = true;
            hold();
          }}
          onBlur={(event) => {
            if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
            held.current.focus = false;
            release();
          }}
        >
          {toasts.map((toast) => (
            <div
              key={toast.id}
              data-id={toast.id}
              data-notification={toast.options?.id}
              className={`toast ${toast.tone}`}
              role={toast.tone === "error" ? "alert" : undefined}
              data-closing={toast.closing || undefined}
              data-more={toast === front && more > 0 ? words.moreNotices(more) : undefined}
              inert={(phone && !toast.closing && toast !== front) || undefined}
              {...(phone ? swiping(toast.id) : undefined)}
            >
              {icon[toast.tone]}
              <div className="toast-body">
                <div className="title">{toast.title}</div>
                {toast.text && <div className="text">{toast.text}</div>}
                {toast.options?.action && (
                  <button
                    type="button"
                    className="toast-action"
                    onClick={() => {
                      toast.options?.action?.run();
                      close(toast.id);
                    }}
                  >
                    {toast.options.action.label}
                  </button>
                )}
              </div>
              {(toast.stays || phone) && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="toast-close"
                  icon={<X />}
                  aria-label={words.close}
                  onClick={() => close(toast.id)}
                />
              )}
            </div>
          ))}
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  );
}
const toastNodes = (stack: HTMLElement) => [...stack.children] as HTMLElement[];

const PILE_GAP = 8;
const PILE_SHOWN = 3;

/** Marks the toasts for the pile (or takes the marks away): each one's place behind the newest (--depth, the fourth
 *  and older hidden) and how far it moves up when the pile spreads into a column (--offset: the heights of the newer
 *  ones). Written on the elements themselves, so nothing renders again. Returns whether the toasts are piled. */
function pile(stack: HTMLElement, on: boolean): boolean {
  const nodes = toastNodes(stack);
  if (!on) {
    delete stack.dataset.pile;
    for (const node of nodes) {
      node.style.removeProperty("--depth");
      node.style.removeProperty("--offset");
      delete node.dataset.depth;
      delete node.dataset.depthHidden;
    }
    return false;
  }
  stack.dataset.pile = "";
  let offset = 0;
  nodes.reverse().forEach((node, depth) => {
    node.style.setProperty("--depth", String(depth));
    node.style.setProperty("--offset", String(offset));
    node.dataset.depth = String(depth);
    if (depth >= PILE_SHOWN) node.dataset.depthHidden = "";
    else delete node.dataset.depthHidden;
    offset += node.offsetHeight + PILE_GAP;
  });
  stack.style.setProperty("--pile-height", String(Math.max(0, offset - PILE_GAP)));
  return true;
}
const toastKey = (element: HTMLElement) => element.dataset.id;

export const useToast = () => useContext(ToastContext);
