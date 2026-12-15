// Applying the interface layout (lib/ui-layout.ts) and Customise mode. LayoutProvider reads the rules of the person's
// role once (GET /ui-layout) and every customisable part asks it whether it is hidden, renamed or where it goes.
// Customise mode (those with ui.customise): a draft of the whole layout, edited in place with eye buttons, drag
// handles (the arrow keys move too) and Rename, previewed at once for everyone or for one role; Save, Discard and
// Reset to default in the bar at the bottom. Presentation only: the server checks every request whatever is hidden.

import { useQueryClient } from "@tanstack/react-query";
import { Columns3, Eye, EyeOff, GripVertical, Pencil, SlidersHorizontal } from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type DragEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { Link } from "react-router";
import { ApiError, call, errorText } from "@/api/client";
import { layoutCalls, layoutKeys, useMyLayout, type LayoutDocument } from "@/api/ui-layout";
import { useLocale, useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/ui-layout";
import { usePreference } from "@/lib/preferences";
import {
  arrange,
  columnsShown,
  effective,
  EVERYONE,
  isHidden,
  mayHide,
  mayRename,
  moveBefore,
  moved,
  renamed,
  setHidden,
  setNames,
  setOrder,
  type Names,
  type OwnColumns,
  type Rule,
} from "@/lib/ui-layout";
import type { Area } from "@/lib/ui-layout-registry";
import { useConfirm } from "./app/confirm";
import { Button, Field } from "./app/basics";
import { Menu, Modal, useToast } from "./app/overlay";
import { Input } from "./ui/input";
import { useDirection } from "./ui/direction";

export const ROLE_CHOICES = ["admin", "maintainer", "developer", "viewer", "member", "client"] as const;

interface LayoutState {
  /** the rules drawn now: the role's, or the draft's for the scope being edited */
  rules: Rule[];
  enabled: boolean;
  /** may enter Customise mode */
  canEdit: boolean;
  editing: boolean;
  /** "everyone" or the role the changes apply to */
  scope: string;
  /** the whole draft while editing */
  draft: Rule[] | null;
  changes: number;
  start: () => Promise<void>;
  setScope: (scope: string) => void;
  setHidden: (id: string, hide: boolean) => void;
  rename: (id: string, names: Names | null) => void;
  reorder: (area: Area, ids: string[]) => void;
  replace: (rules: Rule[]) => void;
  save: () => Promise<void>;
  discard: () => void;
  reset: () => Promise<void>;
}

const NONE: LayoutState = {
  rules: [],
  enabled: false,
  canEdit: false,
  editing: false,
  scope: EVERYONE,
  draft: null,
  changes: 0,
  start: async () => undefined,
  setScope: () => undefined,
  setHidden: () => undefined,
  rename: () => undefined,
  reorder: () => undefined,
  replace: () => undefined,
  save: async () => undefined,
  discard: () => undefined,
  reset: async () => undefined,
};

const LayoutContext = createContext<LayoutState>(NONE);

/** The layout around the pages: no rules outside a provider (tests, the sign-in pages). */
export const useLayout = () => useContext(LayoutContext);

export function LayoutProvider({ canEdit, children }: { canEdit: boolean; children: ReactNode }) {
  const { data } = useMyLayout();
  const client = useQueryClient();
  const toast = useToast();
  const t = useT(words).mode;
  const [base, setBase] = useState<LayoutDocument | null>(null);
  const [draft, setDraft] = useState<Rule[] | null>(null);
  const [scope, setScope] = useState<string>(EVERYONE);
  const enabled = data?.enabled ?? false;
  const editing = draft !== null;
  const rules = useMemo(
    () => (draft ? effective(draft, scope === EVERYONE ? "" : scope) : (data?.rules ?? [])),
    [draft, scope, data?.rules],
  );
  const changes = useMemo(() => (draft && base ? changeCount(base.rules, draft) : 0), [draft, base]);
  const finish = useCallback(
    async (saved: LayoutDocument | undefined, dropped?: number) => {
      setDraft(null);
      setBase(null);
      if (saved) client.setQueryData(layoutKeys.document, { data: saved });
      await client.invalidateQueries({ queryKey: layoutKeys.mine });
      void client.invalidateQueries({ queryKey: layoutKeys.versions });
      if (dropped) toast("warning", t.dropped(dropped));
    },
    [client, toast, t],
  );
  const state: LayoutState = {
    rules,
    enabled,
    canEdit: canEdit && enabled,
    editing,
    scope,
    draft,
    changes,
    start: async () => {
      const answer = await client.fetchQuery({
        queryKey: layoutKeys.document,
        queryFn: () => call<LayoutDocument>("GET", "/ui-layout/document"),
        staleTime: 0,
      });
      setBase(answer.data);
      setDraft(answer.data.rules);
    },
    setScope,
    setHidden: (id, hide) => setDraft((now) => (now ? setHidden(now, id, hide, scope) : now)),
    rename: (id, names) => setDraft((now) => (now ? setNames(now, id, names, scope) : now)),
    reorder: (area, ids) => setDraft((now) => (now ? setOrder(now, area.id, ids, area.parts, scope) : now)),
    replace: (next) => setDraft(next),
    save: async () => {
      if (!draft || !base) return;
      try {
        const answer = await layoutCalls.save(base.version, draft);
        toast("success", t.saved);
        await finish(answer.data, (answer.meta?.dropped as unknown[] | undefined)?.length);
      } catch (error) {
        toast("error", t.notSaved, errorText(error));
        if (error instanceof ApiError && error.status === 409)
          void client.invalidateQueries({ queryKey: layoutKeys.document });
      }
    },
    discard: () => {
      setDraft(null);
      setBase(null);
    },
    reset: async () => {
      try {
        const saved = await layoutCalls.reset();
        toast("success", t.resetDone);
        await finish(saved);
      } catch (error) {
        toast("error", t.notSaved, errorText(error));
      }
    },
  };
  return (
    <LayoutContext.Provider value={state}>
      {children}
      {editing && <CustomiseBar />}
    </LayoutContext.Provider>
  );
}

/** How many rules differ between two layouts (for "2 changes not saved"). */
function changeCount(before: readonly Rule[], after: readonly Rule[]): number {
  const key = (rule: Rule) => JSON.stringify(rule);
  const a = new Set(before.map(key));
  const b = new Set(after.map(key));
  return [...a].filter((k) => !b.has(k)).length + [...b].filter((k) => !a.has(k)).length;
}

/** A part's name as the layout shows it: renamed in the language shown, else `original`. */
export function useRenamed(id: string, original: string): string {
  const { rules } = useLayout();
  return renamed(rules, id, useLocale()) ?? original;
}

/** Whether a part is drawn: shown, or hidden but drawn faded in Customise mode. */
export function usePartVisible(id: string): { drawn: boolean; hidden: boolean } {
  const { rules, editing } = useLayout();
  const hidden = isHidden(rules, id);
  return { drawn: editing || !hidden, hidden };
}

// ---------------------------------------------------------------- the bar of Customise mode

function CustomiseBar() {
  const layout = useLayout();
  const t = useT(words);
  const roleNames = useT(common).roles;
  const [confirm, dialog] = useConfirm();
  const [busy, setBusy] = useState(false);
  const run = async (what: () => Promise<void>) => {
    setBusy(true);
    try {
      await what();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="customise-bar" role="region" aria-label={t.mode.title}>
      <div className="customise-bar-row">
        <SlidersHorizontal aria-hidden="true" />
        <b>{t.mode.title}</b>
        <label className="customise-scope">
          <span className="small muted">{t.mode.for}</span>
          <select value={layout.scope} onChange={(e) => layout.setScope(e.target.value)}>
            <option value={EVERYONE}>{t.mode.everyone}</option>
            {ROLE_CHOICES.map((role) => (
              <option key={role} value={role}>
                {roleNames[role] ?? role}
              </option>
            ))}
          </select>
        </label>
        <span className="small muted customise-count" aria-live="polite">
          {layout.changes ? t.mode.unsaved(layout.changes) : t.mode.noChanges}
        </span>
        <span className="spacer" />
        <Link to="/customise" viewTransition className="small">
          {t.mode.more}
        </Link>
        <Button
          variant="ghost"
          disabled={busy}
          onClick={async () => {
            if (await confirm({ title: t.mode.resetTitle, text: t.mode.resetText, action: t.mode.reset, danger: true }))
              await run(layout.reset);
          }}
        >
          {t.mode.reset}
        </Button>
        <Button disabled={busy} onClick={layout.discard}>
          {t.mode.discard}
        </Button>
        <Button variant="primary" loading={busy} disabled={!layout.changes} onClick={() => run(layout.save)}>
          {t.mode.save}
        </Button>
      </div>
      <p className="xsmall muted">
        {t.mode.presentation} {layout.scope !== EVERYONE && t.mode.roleNote}
      </p>
      {dialog}
    </div>
  );
}

/** The top bar's button that opens Customise mode (only for those who may, while the layout is on). */
export function CustomiseButton() {
  const layout = useLayout();
  const t = useT(words).mode;
  if (!layout.canEdit || layout.editing) return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      icon={<SlidersHorizontal />}
      aria-label={t.start}
      title={t.start}
      onClick={() => void layout.start()}
    />
  );
}

// ---------------------------------------------------------------- one part's controls

const dragged = { id: "", area: "" };

/** Where a part sits in its area now (all of the area's parts, hidden ones too). */
export function useAreaOrder(area: Area): string[] {
  const { rules } = useLayout();
  return useMemo(() => arrange(area.parts, area.id, rules), [area, rules]);
}

/** Drop handlers for a part that others can be dropped on (Customise mode). */
export function useDropTarget(area: Area, id: string) {
  return dropHandlers(useLayout(), area, id);
}

/** The eye, the handle and Rename of one part, shown in Customise mode only. */
export function PartControls({
  area,
  id,
  name,
  horizontal,
}: {
  area: Area;
  id: string;
  name: string;
  /** the parts sit in a row (tabs): left and right move them, mirrored in Arabic */
  horizontal?: boolean;
}) {
  const layout = useLayout();
  const t = useT(words).part;
  const order = useAreaOrder(area);
  const rtl = useDirection() === "rtl";
  const [renaming, setRenaming] = useState(false);
  if (!layout.editing) return null;
  const hidden = isHidden(layout.rules, id);
  const keys: Record<string, number> = horizontal
    ? { ArrowLeft: rtl ? 1 : -1, ArrowRight: rtl ? -1 : 1, Home: -999, End: 999 }
    : { ArrowUp: -1, ArrowDown: 1, Home: -999, End: 999 };
  const onKey = (event: KeyboardEvent) => {
    const delta = keys[event.key];
    if (delta === undefined) return;
    event.preventDefault();
    const steps = Math.max(-order.indexOf(id), Math.min(order.length - 1 - order.indexOf(id), delta));
    layout.reorder(area, moved(order, id, steps));
    const handle = event.currentTarget as HTMLElement;
    requestAnimationFrame(() => handle.focus()); // the part moved: keep the focus on its handle
  };
  return (
    <span className="part-controls" data-hidden={hidden || undefined}>
      {area.order && (
        <button
          type="button"
          className="part-handle"
          draggable
          aria-label={t.move(name)}
          title={`${t.move(name)}. ${t.moveHint}`}
          aria-keyshortcuts={horizontal ? "ArrowLeft ArrowRight Home End" : "ArrowUp ArrowDown Home End"}
          onDragStart={(event) => {
            dragged.id = id;
            dragged.area = area.id;
            event.dataTransfer.effectAllowed = "move";
            event.dataTransfer.setData("text/plain", id);
          }}
          onDragEnd={() => {
            dragged.id = "";
            dragged.area = "";
          }}
          onKeyDown={onKey}
          onClick={(event) => event.preventDefault()}
        >
          <GripVertical aria-hidden="true" />
        </button>
      )}
      {mayHide(id) ? (
        <button
          type="button"
          className="part-eye"
          aria-pressed={!hidden}
          aria-label={hidden ? t.show(name) : t.hide(name)}
          title={hidden ? t.show(name) : t.hide(name)}
          onClick={(event) => {
            event.preventDefault();
            event.stopPropagation();
            layout.setHidden(id, !hidden);
          }}
        >
          {hidden ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
        </button>
      ) : (
        <span className="part-fixed xsmall faint" title={t.protected}>
          {t.protected}
        </span>
      )}
      {area.rename && mayRename(id) && (
        <button
          type="button"
          className="part-rename"
          aria-label={t.rename(name)}
          title={t.rename(name)}
          onClick={(event) => {
            event.preventDefault();
            event.stopPropagation();
            setRenaming(true);
          }}
        >
          <Pencil aria-hidden="true" />
        </button>
      )}
      {renaming && <RenameDialog id={id} name={name} onClose={() => setRenaming(false)} />}
    </span>
  );
}

function RenameDialog({ id, name, onClose }: { id: string; name: string; onClose: () => void }) {
  const layout = useLayout();
  const t = useT(words).part;
  const current = (layout.rules.find((r) => r.target === id && r.action === "rename")?.value ?? {}) as Names;
  const [en, setEn] = useState(current.en ?? "");
  const [ar, setAr] = useState(current.ar ?? "");
  return (
    <Modal
      title={t.renameTitle(name)}
      description={t.renameText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t.cancel}</Button>
          <Button
            variant="primary"
            onClick={() => {
              layout.rename(id, { en, ar });
              onClose();
            }}
          >
            {t.apply}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.english}>
          <Input value={en} maxLength={200} dir="ltr" onChange={(e) => setEn(e.target.value)} />
        </Field>
        <Field label={t.arabic}>
          <Input value={ar} maxLength={200} dir="rtl" onChange={(e) => setAr(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- sections of a page

/** The sections of a page in the layout's order, without the hidden ones; in Customise mode each one carries its
 *  controls and the hidden ones show faded. `parts` maps each id to its content (null: not on this page now). Nothing
 *  is wrapped outside Customise mode, so the page is drawn as before. */
export function Parts({
  area,
  parts,
  keep = [],
}: {
  area: Area;
  parts: Partial<Record<string, ReactNode>>;
  keep?: string[];
}) {
  const layout = useLayout();
  const order = useAreaOrder(area);
  const names = useT(words).parts;
  return (
    <>
      {order.map((id) => {
        const content = parts[id];
        if (content === undefined || content === null || content === false) return null;
        const hidden = isHidden(layout.rules, id) && !keep.includes(id);
        if (!layout.editing) return hidden ? null : <PartSlot key={id}>{content}</PartSlot>;
        return (
          <EditablePart key={id} area={area} id={id} name={names[id] ?? id} hidden={hidden}>
            {content}
          </EditablePart>
        );
      })}
    </>
  );
}

const PartSlot = ({ children }: { children: ReactNode }) => <>{children}</>;

function EditablePart({
  area,
  id,
  name,
  hidden,
  children,
}: {
  area: Area;
  id: string;
  name: string;
  hidden: boolean;
  children: ReactNode;
}) {
  const drop = useDropTarget(area, id);
  return (
    <div className="ui-part" data-part={id} data-hidden={hidden || undefined} {...drop}>
      <div className="ui-part-bar">
        <span className="xsmall">{name}</span>
        <PartControls area={area} id={id} name={name} />
      </div>
      <div className="ui-part-body" inert={hidden || undefined}>
        {children}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- list columns

/** The columns of a list shown now: the layout's default, then the person's own choice (the "columns" preference). */
export function useColumns(list: string, ids: readonly string[]) {
  const { rules, editing } = useLayout();
  const [own, setOwn] = usePreference<Record<string, OwnColumns>>("columns", {}, isColumns);
  const mine = editing ? {} : (own[list] ?? {});
  const shownIds = useMemo(() => columnsShown(list, ids, rules, mine), [list, ids, rules, mine]);
  const setMine = (next: OwnColumns | null) => {
    const rest = { ...own };
    if (next && (next.hidden?.length || next.shown?.length)) rest[list] = next;
    else delete rest[list];
    setOwn(rest);
  };
  return { shown: shownIds, own: mine, setMine };
}

const isColumns = (value: unknown): value is Record<string, OwnColumns> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** "Columns": each person picks the columns of a list for themselves; in Customise mode it sets the default instead
 *  (for the role chosen), with the order. */
export function ColumnsMenu({
  list,
  area,
  ids,
  labels,
}: {
  list: string;
  area: Area;
  ids: readonly string[];
  labels: Record<string, string>;
}) {
  const layout = useLayout();
  const t = useT(words).columns;
  const { shown: visible, own, setMine } = useColumns(list, ids);
  const order = useAreaOrder(area);
  const full = (id: string) => `column:${list}.${id}`;
  const toggleMine = (id: string, on: boolean) => {
    const hidden = (own.hidden ?? []).filter((c) => c !== id);
    const shownList = (own.shown ?? []).filter((c) => c !== id);
    const byLayout = !isHidden(layout.rules, full(id));
    if (on !== byLayout) (on ? shownList : hidden).push(id);
    setMine({ ...(hidden.length ? { hidden } : {}), ...(shownList.length ? { shown: shownList } : {}) });
  };
  return (
    <Menu
      align="right"
      trigger={(toggle) => (
        <Button variant="ghost" size="sm" icon={<Columns3 />} onClick={toggle} aria-haspopup="menu">
          {t.button}
        </Button>
      )}
    >
      {() => (
        <div className="columns-menu" role="group" aria-label={t.title}>
          <div className="xsmall muted">{layout.editing ? t.layout : t.mine}</div>
          {(layout.editing ? order.map((id) => id.slice(full("").length)) : ids).map((id) =>
            layout.editing ? (
              <div key={id} className="columns-menu-row" {...dropHandlers(layout, area, full(id))}>
                <span className="spacer">{labels[id] ?? id}</span>
                <PartControls area={area} id={full(id)} name={labels[id] ?? id} />
              </div>
            ) : (
              <label key={id} className="columns-menu-row">
                <input
                  type="checkbox"
                  checked={visible.includes(id)}
                  onChange={(e) => toggleMine(id, e.target.checked)}
                />
                <span>{labels[id] ?? id}</span>
              </label>
            ),
          )}
          {!layout.editing && (own.hidden?.length || own.shown?.length) ? (
            <Button size="sm" variant="ghost" onClick={() => setMine(null)}>
              {t.reset}
            </Button>
          ) : null}
        </div>
      )}
    </Menu>
  );
}

function dropHandlers(layout: LayoutState, area: Area, id: string) {
  if (!layout.editing || !area.order) return {};
  const order = arrange(area.parts, area.id, layout.rules);
  return {
    onDragOver: (event: DragEvent) => {
      if (dragged.area === area.id) event.preventDefault();
    },
    onDrop: (event: DragEvent) => {
      if (dragged.area !== area.id) return;
      event.preventDefault();
      layout.reorder(area, moveBefore(order, dragged.id, id));
    },
  };
}
