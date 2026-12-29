// Pushes and builds as they happen (the live events "inbox" and "alert", api/live.ts): a sound, a toast and, while
// the tab is in the background, a desktop notification, as the person chose on My account > Notifications
// (lib/notify.ts decides, lib/sounds.ts plays). Only what the stream already sends this person reaches here: the
// server leaves out the branches they may not see.

import { useEffect, useMemo, useRef } from "react";
import { useNavigate } from "react-router";
import { onLiveEvent } from "@/api/live";
import type { Alert } from "@/api/types";
import { useNotifications } from "@/api/notifications";
import { useT } from "@/i18n";
import words from "@/i18n/notifications";
import {
  DEFAULT_NOTIFY,
  decide,
  eventFromAlert,
  eventFromItem,
  notifySettings,
  SoundGate,
  type CentreItem,
  type NotifyEvent,
} from "@/lib/notify";
import { serverNotice } from "@/lib/server-reasons";
import { usePreferences } from "@/lib/preferences";
import { installAudioUnlock, playSound } from "@/lib/sounds";
import { useSetToastTime, useToast } from "./app/overlay";
import { useMe } from "./Session";

/** Events older than this when they arrive (a replay after the connection came back) only go to the bell. */
const FRESH_SECONDS = 120;
export const BELL_LIMIT = 30;

export const desktopPermission = (): NotificationPermission | "unsupported" =>
  typeof window !== "undefined" && "Notification" in window ? Notification.permission : "unsupported";

export function Notifier() {
  const { data: preferences } = usePreferences();
  const client = useMe().role === "client"; // the client portal has no bell
  const { data: bell } = useNotifications({}, BELL_LIMIT, !client);
  const settings = notifySettings(preferences?.notifications);
  const current = useRef({ settings, mine: bell?.myProjects ?? [] });
  current.current = { settings, mine: bell?.myProjects ?? [] };
  const toast = useToast();
  const navigate = useNavigate();
  const t = useT(words);
  const say = useRef({ toast, navigate, t });
  say.current = { toast, navigate, t };
  const gate = useMemo(() => new SoundGate((kind) => void playSound(kind, current.current.settings.volume)), []);
  const heard = useRef(new Set<string>());

  // how long toasts stay is the person's choice too (My account > Notifications)
  const setToastTime = useSetToastTime();
  useEffect(() => {
    setToastTime(settings.toastTime);
    return () => setToastTime(DEFAULT_NOTIFY.toastTime);
  }, [settings.toastTime, setToastTime]);

  useEffect(() => {
    installAudioUnlock();
    return () => gate.dispose();
  }, [gate]);

  useEffect(
    () =>
      onLiveEvent((topic, _key, data) => {
        if (client || !data || typeof data !== "object") return;
        let event: NotifyEvent | null = null;
        let at = 0;
        if (topic === "inbox") {
          const item = data as Partial<CentreItem> & { removed?: boolean };
          event = eventFromItem(item);
          at = Number(item.at ?? 0);
        } else if (topic === "alert") {
          const alert = data as Alert;
          event = eventFromAlert(alert);
          at = Number(alert.last_at ?? 0);
        }
        if (!event || heard.current.has(event.id)) return;
        heard.current.add(event.id);
        if (heard.current.size > 500) heard.current = new Set([...heard.current].slice(-250));
        if (at && Date.now() / 1000 - at > FRESH_SECONDS) return;
        const { settings: chosen, mine } = current.current;
        const decision = decide(event, chosen, {
          hidden: document.visibilityState === "hidden",
          now: new Date(),
          mine,
          permission: desktopPermission(),
        });
        const { title, text } = describe(event, say.current.t);
        if (decision.toast) showToast(event, title, text);
        if (decision.desktop) showDesktop(event, title, text);
        if (decision.sound) gate.offer(event.kind);
      }),
    [gate, client],
  );

  function showToast(event: NotifyEvent, title: string, text: string) {
    const { toast: push, navigate: go, t: w } = say.current;
    const tone =
      event.kind === "build_failed"
        ? "error"
        : event.kind === "build_succeeded"
          ? "success"
          : event.kind === "warning"
            ? "warning"
            : "info";
    const link = event.link;
    push(tone, title, text || undefined, {
      id: event.id,
      sticky: event.kind === "build_failed",
      action: link
        ? {
            label: link.includes("/activity?job=") ? w.toast.openLog : w.toast.open,
            run: () => void go(link, { viewTransition: true }),
          }
        : undefined,
    });
  }

  function showDesktop(event: NotifyEvent, title: string, text: string) {
    try {
      const shown = new Notification(title, { body: text, tag: event.id });
      shown.onclick = () => {
        window.focus();
        if (event.link) void say.current.navigate(event.link);
        shown.close();
      };
    } catch {
      /* the browser refused: the toast is there */
    }
  }

  return null;
}

/** The words of an event, in the person's language: its title by kind and branch, then the commit and the result. */
export function describe(event: NotifyEvent, t: (typeof words)["en"]): { title: string; text: string } {
  const branch = event.branch ?? "";
  const title =
    event.kind === "warning"
      ? event.branch
        ? t.titles.build_warning(branch)
        : t.titles.warning
      : t.titles[event.kind](branch);
  const lines: string[] = [];
  if (event.projectName) lines.push(event.projectName);
  if (event.commit?.sha) lines.push(`${event.commit.sha.slice(0, 7)} ${event.commit.subject}`.trim());
  if (event.text && event.kind !== "push_received") lines.push(serverNotice(event.text));
  if (event.by && event.kind === "push_received") lines.push(t.bell.by(event.by));
  return { title, text: lines.join(" · ") };
}
