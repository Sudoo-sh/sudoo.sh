import { Check, CircleAlert, Copy as CopyIcon, Eye, EyeOff, Info, TriangleAlert } from "lucide-react";
import {
  cloneElement,
  isValidElement,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
  type Ref,
} from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button as UIButton } from "@/components/ui/button";
import { FieldDescription, FieldError, FieldLabel, Field as UIField } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Progress as UIProgress } from "@/components/ui/progress";
import { Skeleton as UISkeleton } from "@/components/ui/skeleton";
import { Switch as UISwitch } from "@/components/ui/switch";
import { TableHead } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";
import { SelectBox } from "@/components/app/select";
import { ApiError } from "@/api/client";
import { onePress } from "@/lib/one-press";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import { statusLabel } from "@/lib/format";
import { useNamedBy } from "./setting-row";
import { MorphIcon } from "./motion";
import { RevealTitle } from "./effects";

type Variant = "primary" | "danger" | "ghost" | "soft" | "default";

// the panel's button names on shadcn's: the plain button is "outline", the plum one "default"
const BUTTON_VARIANT = {
  default: "outline",
  primary: "default",
  ghost: "ghost",
  soft: "secondary",
  danger: "destructive",
} as const;

/** A button (shadcn's Button). `asChild` draws its one child (a link) as the button; `icon` comes before the words,
 *  and a button with an icon and no words is square. */
export function Button({
  variant = "default",
  size,
  icon,
  loading,
  block,
  asChild,
  children,
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: "sm" | "lg";
  icon?: ReactNode;
  loading?: boolean;
  block?: boolean;
  asChild?: boolean;
  ref?: Ref<HTMLButtonElement>;
}) {
  const square = !children;
  const shape = square ? (size ? (`icon-${size}` as const) : "icon") : (size ?? "default");
  // a second click while the first one's work still runs is ignored: one press, one request (lib/one-press.ts)
  const running = useRef(false);
  const click = onePress(running, props.onClick, loading !== undefined);
  const classes = cn(block && "w-full", className);
  if (asChild)
    return (
      <UIButton asChild variant={BUTTON_VARIANT[variant]} size={shape} className={classes} {...props}>
        {/* the icon goes inside the child (a link), before its words */}
        <SlotWithIcon icon={icon}>{children}</SlotWithIcon>
      </UIButton>
    );
  return (
    <UIButton
      type="button"
      variant={BUTTON_VARIANT[variant]}
      size={shape}
      className={classes}
      {...props}
      disabled={loading || props.disabled}
      onClick={click}
    >
      {loading ? <MarkSpinner /> : icon}
      {children}
    </UIButton>
  );
}

/** Renders its one child element with the button's props, the icon put before the child's own content. */
function SlotWithIcon({ icon, children, ...props }: { icon?: ReactNode; children?: ReactNode }) {
  if (!isValidElement<{ children?: ReactNode }>(children)) return null;
  return cloneElement(children, props, icon, children.props.children);
}

/** The Sudoo.sh mark drawing itself, ring, dot and bar (the logo, public/favicon.svg): every loading indicator of the
 *  panel. Decorative inside a button or a row; with `label`, it is the status of a whole page or block. */
export function MarkSpinner({ label }: { label?: string }) {
  const a11y = label ? { role: "status", "aria-label": label } : { "aria-hidden": true as const };
  return (
    <svg className="spinner" viewBox="13.3 15.75 36 36" focusable="false" {...a11y}>
      <circle className="mk-track" cx="27.4" cy="35.6" r="10.6" />
      <circle className="mk-ring" cx="27.4" cy="35.6" r="10.6" pathLength={100} />
      <circle className="mk-dot" cx="38.8" cy="21.3" r="2.65" />
      <rect className="mk-bar-track" x="45.1" y="18.8" width="3.3" height="29.7" rx="0.4" />
      <rect className="mk-bar" x="45.1" y="18.8" width="3.3" height="29.7" rx="0.4" />
    </svg>
  );
}

export const Spinner = () => <MarkSpinner label={useT(common).common.loading} />;

/** A quiet label: versions, roles, counts (shadcn's Badge, outlined). */
export function Tag({
  tone,
  mono,
  children,
  icon,
}: {
  tone?: "accent" | "positive" | "caution" | "negative";
  mono?: boolean;
  children: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <Badge variant="outline" data-tone={tone} className={mono ? "font-mono" : undefined}>
      {icon}
      {children}
    </Badge>
  );
}

/** How something is, as a dot and a word. The dot moves only while something is running. */
export function Status({ status, label }: { status: string; label?: string }) {
  return (
    <span className={`status ${status}`}>
      <span className="dot" />
      {label ?? statusLabel(status)}
    </span>
  );
}

/** An on/off switch (shadcn's Switch) with its words; clicking the words switches it too. */
export function Switch({
  checked,
  onChange,
  label,
  hint,
  disabled,
  "aria-labelledby": ariaLabelledBy,
  "aria-describedby": ariaDescribedBy,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label?: ReactNode;
  /** One plain sentence under the words: what the switch does, and what changes on or off. */
  hint?: ReactNode;
  disabled?: boolean;
  /** the id of the words that name the switch, when they are not its label (a settings row names it by itself) */
  "aria-labelledby"?: string;
  /** the ids of the words that describe the switch, besides its hint */
  "aria-describedby"?: string;
}) {
  const hintId = useId();
  // its own words name it; without them, the settings row it sits in does (components/app/setting-row.tsx)
  const named = useNamedBy({
    "aria-label": label ? "own" : undefined,
    "aria-labelledby": ariaLabelledBy,
    "aria-describedby": [ariaDescribedBy, hint ? hintId : undefined].filter(Boolean).join(" ") || undefined,
  });
  return (
    <label className="switch-field" data-disabled={disabled || undefined}>
      <UISwitch checked={checked} disabled={disabled} onCheckedChange={onChange} {...named} />
      {(label || hint) && (
        <span className="switch-text">
          {label && <span>{label}</span>}
          {hint && (
            <span id={hintId} className="switch-hint">
              {hint}
            </span>
          )}
        </span>
      )}
    </label>
  );
}

// Radix reads the empty value as nothing chosen: an option whose value is "" stands for it here
const EMPTY = "__empty__";

/** A segmented control (shadcn's ToggleGroup, one choice) whose thumb slides to the chosen option, as on Apple
 *  platforms. The arrow keys move between the options. */
export function Segmented<T extends string>({
  value,
  options,
  onChange,
  brand,
}: {
  value: T;
  options: { value: T; label: ReactNode; disabled?: boolean; icon?: ReactNode }[];
  onChange: (value: T) => void;
  /** the chosen option in the brand colour with white text */
  brand?: boolean;
}) {
  const group = useRef<HTMLDivElement>(null);
  const [thumb, setThumb] = useState<{ x: number; width: number } | null>(null);
  // the labels' text, so a label that changes (a count that arrives later) measures the thumb again
  const labels = options.map((option) => (typeof option.label === "string" ? option.label : option.value)).join("\n");
  useLayoutEffect(() => {
    const box = group.current;
    if (!box) return;
    const measure = () => {
      const chosen = box.querySelector<HTMLElement>('[data-slot="toggle-group-item"][data-state="on"]');
      // no option chosen (a value that is none of them): no thumb
      const next = chosen ? { x: chosen.offsetLeft, width: chosen.offsetWidth } : null;
      setThumb((old) => (old && next && old.x === next.x && old.width === next.width ? old : next));
    };
    measure();
    // the options change size after the first paint: the web font arrives (a reload without the cache), a label's
    // count is filled in, the window narrows. Measured once, the thumb stayed where the chosen option had been.
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    observer?.observe(box);
    box.querySelectorAll('[data-slot="toggle-group-item"]').forEach((item) => observer?.observe(item));
    let live = true;
    void document.fonts?.ready.then(() => live && measure());
    return () => {
      live = false;
      observer?.disconnect();
    };
  }, [value, labels]);
  return (
    <ToggleGroup
      type="single"
      spacing={0}
      className={brand ? "segmented brand" : "segmented"}
      ref={group}
      value={value === "" ? EMPTY : value}
      // a click on the chosen option would clear the choice: it stays
      onValueChange={(next) => next && onChange((next === EMPTY ? "" : next) as T)}
    >
      {thumb && <span className="thumb" style={{ width: thumb.width, transform: `translateX(${thumb.x}px)` }} />}
      {options.map((option) => (
        <ToggleGroupItem
          key={option.value}
          value={option.value === "" ? EMPTY : option.value}
          disabled={option.disabled}
        >
          {option.icon}
          {option.label}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  );
}

/** A form field (shadcn's Field): the label, the control, and a hint or an error under it. */
const LABELLED = new Set<unknown>([Input, Textarea, SelectBox]);

export function Field({
  label,
  hint,
  error,
  children,
  className,
  htmlFor,
}: {
  label?: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  children: ReactNode;
  className?: string;
  htmlFor?: string;
}) {
  // the label names its control: `htmlFor`, else the one Input, Textarea or SelectBox inside (given an id if it has none)
  const auto = useId();
  const control =
    !htmlFor && label && isValidElement<{ id?: string }>(children) && LABELLED.has(children.type) ? children : null;
  const id = htmlFor ?? (control ? (control.props.id ?? auto) : undefined);
  return (
    <UIField className={className} data-invalid={error ? true : undefined}>
      {label && <FieldLabel htmlFor={id}>{label}</FieldLabel>}
      {control && !control.props.id ? cloneElement(control, { id }) : children}
      {error ? <FieldError>{error}</FieldError> : hint && <FieldDescription>{hint}</FieldDescription>}
    </UIField>
  );
}

/** Progress of a job (shadcn's Progress): sweeping while the share is not known, red when it failed, green when done.
 *  `label` names what is progressing (a job's title) for screen readers; without it the bar is read as "Progress". */
export function Progress({
  value,
  status,
  label,
}: {
  value: number | null | undefined;
  status?: string;
  label?: string;
}) {
  const t = useT(common).common;
  const unknown = value == null && status !== "success" && status !== "failed";
  const share = status === "success" ? 100 : status === "failed" ? Math.max(value ?? 100, 8) : (value ?? 0);
  const tone = status === "failed" ? "failed" : status === "success" ? "success" : undefined;
  return (
    <UIProgress value={unknown ? null : share} data-tone={tone} aria-label={label ? t.progressOf(label) : t.progress} />
  );
}

/** The header of a table's last column, where each row has its buttons: no visible title, "Actions" for screen readers. */
export function ActionsHead() {
  const t = useT(common).common;
  return (
    <TableHead>
      <span className="sr-only">{t.actions}</span>
    </TableHead>
  );
}

export const Skeleton = ({ height = 16, width = "100%" }: { height?: number; width?: number | string }) => (
  <UISkeleton style={{ height, width }} />
);

/** A region still loading: one Sudoo.sh mark centred in the space the content will fill, so nothing jumps when it
 *  arrives. `height` is about the height of what is coming; `label` is read out (the default: "Loading"). */
export function Loading({ height = 120, label }: { height?: number | string; label?: string }) {
  const t = useT(common).common;
  return (
    <div className="loading-block" style={{ minHeight: height }}>
      <MarkSpinner label={label ?? t.loading} />
    </div>
  );
}

/** Lines of text still loading, in the shape they will have: the last one shorter, as a paragraph ends. */
export function SkeletonText({ lines = 3, height = 14 }: { lines?: number; height?: number }) {
  return (
    <div className="skeleton-text">
      {Array.from({ length: lines }, (_, i) => (
        <Skeleton key={i} height={height} width={i === lines - 1 && lines > 1 ? "62%" : "100%"} />
      ))}
    </div>
  );
}

export function Empty({
  icon,
  title,
  children,
  action,
  level = 3,
}: {
  icon: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  /** the heading level of the title: 1 when the empty state is the whole page (Not found) */
  level?: 1 | 2 | 3;
}) {
  const Heading = `h${level}` as const;
  return (
    <div className="empty">
      {icon}
      <Heading>
        <RevealTitle>{title}</RevealTitle>
      </Heading>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

/** In place of a list or page whose data could not be loaded: says so (never "nothing here") and offers a retry. */
export function LoadFailed({ error, onRetry }: { error: unknown; onRetry: () => unknown }) {
  const c = useT(common).common;
  return (
    <Empty
      icon={<CircleAlert />}
      title={c.loadFailed}
      action={<Button onClick={() => void onRetry()}>{c.retry}</Button>}
    >
      {error instanceof ApiError && error.status !== 0 ? error.detail || c.error : c.unreachable}
    </Empty>
  );
}

const CALLOUT_ICON = { info: <Info />, warning: <TriangleAlert />, danger: <CircleAlert />, success: <Check /> };
/** A note in a grey box (shadcn's Alert); only the icon carries the tone. */
export function Callout({ tone = "info", children }: { tone?: keyof typeof CALLOUT_ICON; children: ReactNode }) {
  return (
    <Alert data-tone={tone}>
      {CALLOUT_ICON[tone]}
      <AlertDescription>{children}</AlertDescription>
    </Alert>
  );
}

/** A value to copy. A secret is dots until the eye button shows it, and again for each new value; Copy works all along. */
export function CopyField({ value, block, secret }: { value: string; block?: boolean; secret?: boolean }) {
  const t = useT(common).common;
  const [copied, setCopied] = useState(false);
  const [revealed, setRevealed] = useState<string | null>(null); // the value that was shown, so another starts hidden
  const shown = !secret || revealed === value;
  const timer = useRef<number>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
    } catch (error) {
      setRevealed(value); // the browser does not allow it here: the person can select it
      if (!secret) throw error;
      return;
    }
    setCopied(true);
    // a second press while the check shows keeps it a little longer instead of queueing another change
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), 1400);
  };
  return (
    <span className={`copy ${block ? "block" : ""}`}>
      <span className="value" dir="ltr">
        {shown ? (
          value
        ) : (
          <>
            <span aria-hidden="true">••••••••••••</span>
            <span className="sr-only">{t.hiddenValue}</span>
          </>
        )}
      </span>
      {secret && (
        <Button
          size="sm"
          variant="ghost"
          icon={shown ? <EyeOff /> : <Eye />}
          onClick={() => setRevealed(shown ? null : value)}
          aria-label={shown ? t.hideValue : t.showValue}
          title={shown ? t.hideValue : t.showValue}
        />
      )}
      {/* the copy icon turns into a check for a moment */}
      <Button
        size="sm"
        variant="ghost"
        icon={<MorphIcon icons={{ copy: <CopyIcon />, done: <Check /> }} active={copied ? "done" : "copy"} />}
        onClick={copy}
        aria-label={t.copy}
        title={t.copy}
      />
    </span>
  );
}

// the number that glides to its new value lives with the rest of the motion system; it stays importable from here
export { AnimatedNumber } from "./motion";
