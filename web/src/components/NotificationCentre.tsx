// The bell in the top bar and the notification centre it opens: alerts, pushes and builds, each with the person's
// own seen and deleted (GET /api/v1/notifications, api/notifications.ts). The number on the bell counts the unseen
// ones and follows the live events. The centre is a panel from the inline-end edge (the Drawer), so it keeps the
// focus inside while open and works with the keyboard: Tab moves between notifications and their buttons.

import {
  Bell,
  BellOff,
  CircleAlert,
  CircleCheck,
  CircleDot,
  Circle,
  GitCommitHorizontal,
  Hammer,
  Info,
  ListFilter,
  Search,
  Settings2,
  Trash2,
  TriangleAlert,
  Volume2,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { api } from "@/api/client";
import { useCentreActions, useNotifications, NOTIFICATIONS_KEY, type CentreFilters } from "@/api/notifications";
import { useProjects } from "@/api/queries";
import { useQueryClient } from "@tanstack/react-query";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/notifications";
import { ago } from "@/lib/format";
import { notifySettings, type CentreItem } from "@/lib/notify";
import { serverNotice, serverReason } from "@/lib/server-reasons";
import { usePreferences, useSavePreferences } from "@/lib/preferences";
import { Input } from "@/components/ui/input";
import { Button, Empty, Skeleton, Switch } from "./app/basics";
import { Drawer } from "./app/overlay";
import { SelectBox } from "./app/select";
import { BELL_LIMIT } from "./Notifier";
import { useCan, useMe } from "./Session";
import { useClearDissolve } from "@/components/app/effects";

const LEGACY_SEEN = "sudoo.alerts.seen"; // the bell's "seen" before it was kept on the server (this browser only)
const STANDING = new Set(["default_admin_password", "country_database"]);

/** A date input's value ("2026-12-11") as the start of that day, or of the next one, in local time (ISO). */
export const dayStart = (value: string, next = false) => {
  const [y, m, d] = value.split("-").map(Number);
  return y && m && d ? new Date(y, m - 1, d + (next ? 1 : 0)).toISOString() : "";
};

function useDebounced<T>(value: T, delay = 250) {
  const [shown, setShown] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setShown(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return shown;
}

/** The bell's "seen" of the earlier versions, kept in this browser: handed to the server once, then forgotten. */
function useLegacySeen(enabled: boolean) {
  const client = useQueryClient();
  useEffect(() => {
    if (!enabled) return;
    let before = 0;
    try {
      before = Number(localStorage.getItem(LEGACY_SEEN)) || 0;
    } catch {
      return;
    }
    if (!before) return;
    api
      .post("/notifications/seen", { before })
      .then(() => {
        try {
          localStorage.removeItem(LEGACY_SEEN);
        } catch {
          /* tried again next time: the server keeps the later of the two */
        }
        void client.invalidateQueries({ queryKey: NOTIFICATIONS_KEY });
      })
      .catch(() => undefined);
  }, [client, enabled]);
}

export function NotificationBell() {
  const me = useMe();
  const t = useT(words).bell;
  const [open, setOpen] = useState(false);
  const allowed = me.role !== "client";
  const { data } = useNotifications({}, BELL_LIMIT, allowed);
  useLegacySeen(allowed);
  if (!allowed) return null;
  const unseen = data?.unseen ?? 0;
  const label = unseen ? t.labelNew(unseen) : t.label;
  return (
    <>
      <span className="bell">
        <Button
          variant="ghost"
          size="sm"
          icon={<Bell />}
          title={label}
          aria-label={label}
          aria-haspopup="dialog"
          aria-expanded={open}
          onClick={() => setOpen(true)}
        />
        {unseen > 0 && (
          <span className="bell-count" aria-hidden="true">
            {unseen > 99 ? "99+" : unseen}
          </span>
        )}
      </span>
      {open && <NotificationCentre onClose={() => setOpen(false)} />}
    </>
  );
}

function ItemIcon({ item }: { item: CentreItem }) {
  if (item.source === "alert") {
    if (item.severity === "recovered") return <CircleCheck className="positive" />;
    if (item.severity === "info") return <Info />;
    return <CircleAlert className={item.resolved_at ? "" : "negative"} />;
  }
  switch (item.kind) {
    case "push_received":
      return <GitCommitHorizontal />;
    case "build_started":
      return <Hammer />;
    case "build_succeeded":
      return <CircleCheck className="positive" />;
    case "build_failed":
      return <CircleAlert className="negative" />;
    default:
      return <TriangleAlert className="caution" />;
  }
}

/** The title and text of a notification in the person's language (alerts keep the server's words). */
function useWording() {
  const t = useT(words);
  const shell = useT(common).shell;
  const can = useCan();
  return (item: CentreItem): { title: string; text: string } => {
    if (item.source === "alert") {
      if (STANDING.has(item.type))
        return {
          title: item.type === "default_admin_password" ? shell.defaultPasswordTitle : serverNotice(item.title),
          text:
            item.type === "default_admin_password"
              ? can("settings.manage")
                ? shell.defaultPasswordText
                : shell.defaultPasswordTextAdmin
              : serverReason(item.text),
        };
      return { title: serverNotice(item.title), text: serverReason(item.text) };
    }
    const branch = item.branch ?? item.instance ?? ""; // an instance of several apps has no branch
    const title = item.kind !== "alert" ? t.titles[item.kind](branch) : serverNotice(item.title);
    const parts: string[] = [];
    if (item.commit?.sha) parts.push(`${item.commit.sha.slice(0, 7)} ${item.commit.subject}`.trim());
    if (item.kind === "push_received" && item.by) parts.push(t.bell.by(item.by));
    else if (item.text) parts.push(serverReason(item.text));
    return { title, text: parts.join(" · ") };
  };
}

export function NotificationCentre({ onClose }: { onClose: () => void }) {
  const t = useT(words);
  const all = useT(common);
  const [text, setText] = useState("");
  const q = useDebounced(text.trim());
  const [showFilters, setShowFilters] = useState(false);
  const [kind, setKind] = useState("");
  const [project, setProject] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [onlyUnseen, setOnlyUnseen] = useState(false);
  const [limit, setLimit] = useState(BELL_LIMIT);
  const filters: CentreFilters = {
    q,
    kind,
    project,
    since: from ? dayStart(from) : "",
    until: to ? dayStart(to, true) : "",
    seen: onlyUnseen ? "false" : "",
  };
  const filtered = Boolean(q || kind || project || from || to || onlyUnseen);
  const { data, isPending } = useNotifications(filters, limit);
  const { data: projects } = useProjects();
  const actions = useCentreActions();
  const { data: preferences } = usePreferences();
  const save = useSavePreferences();
  const chosen = notifySettings(preferences?.notifications);
  const wording = useWording();
  const search = useRef<HTMLInputElement>(null);
  useClearDissolve(text, search);
  const items = data?.items ?? [];
  const anySeen = items.some((item) => item.seen && !item.standing);
  const clear = () => {
    setText("");
    setKind("");
    setProject("");
    setFrom("");
    setTo("");
    setOnlyUnseen(false);
  };
  const close = () => onClose();
  const open = (item: CentreItem) => {
    if (!item.seen) actions.markSeen(item.id);
  };
  const toggleMute = () =>
    save({ notifications: { ...(preferences?.notifications as object | undefined), muted: !chosen.muted } });
  const kinds = [
    "alert",
    "push_received",
    "build_started",
    "build_succeeded",
    "build_failed",
    "build_warning",
    "deploy_waiting",
    "deploy_forced",
    "deploy_succeeded",
    "deploy_failed",
  ] as const;
  return (
    <Drawer
      title={<h2 className="centre-title">{t.bell.title}</h2>}
      label={t.bell.title}
      onClose={close}
      className="centre"
      actions={
        <>
          <Button
            variant="ghost"
            size="sm"
            icon={chosen.muted ? <BellOff /> : <Volume2 />}
            aria-pressed={chosen.muted}
            aria-label={t.bell.muteSounds}
            title={chosen.muted ? t.bell.soundsMuted : t.bell.muteSounds}
            onClick={toggleMute}
          />
          <Button asChild variant="ghost" size="sm">
            <Link to="/account#notifications" viewTransition aria-label={t.bell.settings} title={t.bell.settings}>
              <Settings2 />
            </Link>
          </Button>
        </>
      }
    >
      <div className="centre-tools" role="search">
        <div className="input-group centre-search">
          <Search />
          <Input
            ref={search}
            type="search"
            placeholder={t.bell.search}
            aria-label={t.bell.search}
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
        <Button
          variant="ghost"
          size="sm"
          icon={<ListFilter />}
          aria-expanded={showFilters}
          aria-controls="centre-filters"
          onClick={() => setShowFilters((shown) => !shown)}
        >
          {t.bell.filters}
        </Button>
      </div>
      {showFilters && (
        <div className="centre-filters" id="centre-filters">
          <SelectBox aria-label={t.bell.kind} value={kind} onValueChange={setKind}>
            <option value="">{t.bell.allKinds}</option>
            {kinds.map((value) => (
              <option key={value} value={value}>
                {t.bell.kinds[value]}
              </option>
            ))}
          </SelectBox>
          <SelectBox aria-label={t.bell.project} value={project} onValueChange={setProject}>
            <option value="">{t.bell.allProjects}</option>
            {(projects?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectBox>
          <label className="centre-date">
            <span>{t.bell.from}</span>
            <Input type="date" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="centre-date">
            <span>{t.bell.to}</span>
            <Input type="date" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
          </label>
          <Switch checked={onlyUnseen} onChange={setOnlyUnseen} label={t.bell.onlyUnseen} />
          {filtered && (
            <Button variant="ghost" size="sm" icon={<X />} onClick={clear}>
              {t.bell.clear}
            </Button>
          )}
        </div>
      )}
      <div className="centre-bar">
        <Button
          size="sm"
          variant="ghost"
          icon={<CircleCheck />}
          disabled={!data?.unseen}
          onClick={() => actions.markAllSeen()}
        >
          {t.bell.markAllSeen}
        </Button>
        <Button size="sm" variant="ghost" icon={<Trash2 />} disabled={!anySeen} onClick={() => actions.removeSeen()}>
          {t.bell.deleteSeen}
        </Button>
      </div>
      {isPending ? (
        <div className="stack centre-loading">
          <Skeleton height={56} />
          <Skeleton height={56} />
          <Skeleton height={56} />
        </div>
      ) : items.length === 0 ? (
        <Empty icon={<Bell />} title={filtered ? t.bell.nothingFound : t.bell.empty}>
          {filtered ? null : t.bell.emptyText}
        </Empty>
      ) : (
        <ul className="centre-list" aria-label={t.bell.title}>
          {items.map((item) => {
            const { title, text: body } = wording(item);
            const where = [item.project_name, item.branch ?? item.instance].filter(Boolean).join(" · ");
            const when =
              ago(item.last_at) +
              (item.count > 1 ? all.shell.times(item.count) : "") +
              (item.severity === "problem" && item.resolved_at ? all.shell.resolved : "");
            const content = (
              <>
                <span className="centre-text">
                  <span className="centre-item-title">{title}</span>
                  {body && <span className="centre-item-text">{body}</span>}
                  <span className="centre-when">
                    {where && <bdi>{where}</bdi>}
                    {where && " · "}
                    {item.standing ? null : when}
                  </span>
                </span>
              </>
            );
            return (
              <li key={item.id} className={`centre-item${item.seen ? "" : " unseen"}`} data-kind={item.kind}>
                <ItemIcon item={item} />
                {item.link ? (
                  <Link
                    to={item.link}
                    viewTransition
                    className="centre-open"
                    onClick={() => {
                      open(item);
                      close();
                    }}
                  >
                    {content}
                  </Link>
                ) : (
                  <span className="centre-open">{content}</span>
                )}
                {!item.standing && (
                  <span className="centre-item-actions">
                    <Button
                      variant="ghost"
                      size="sm"
                      icon={item.seen ? <Circle /> : <CircleDot className="centre-dot" />}
                      aria-label={item.seen ? t.bell.markUnseen : t.bell.markSeen}
                      title={item.seen ? t.bell.markUnseen : t.bell.markSeen}
                      aria-pressed={!item.seen}
                      onClick={() => (item.seen ? actions.markUnseen(item.id) : actions.markSeen(item.id))}
                    />
                    <Button
                      variant="ghost"
                      size="sm"
                      icon={<X />}
                      aria-label={t.bell.remove}
                      title={t.bell.remove}
                      onClick={() => actions.remove(item.id)}
                    />
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {data && data.total > items.length && (
        <div className="centre-more">
          <Button size="sm" onClick={() => setLimit((n) => Math.min(200, n + BELL_LIMIT))} disabled={limit >= 200}>
            {t.bell.more}
          </Button>
        </div>
      )}
      <span className="sr-only" aria-live="polite">
        {data?.unseen ? t.bell.labelNew(data.unseen) : ""}
      </span>
    </Drawer>
  );
}
