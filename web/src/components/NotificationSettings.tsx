// My account > Notifications (sounds, toasts and desktop notifications per event, volume, which projects, quiet
// hours, mute) and Preferences (resetting every saved choice). Kept in the person's preferences, so they follow them to
// every browser; only the browser's own permission for desktop notifications stays with the browser.

import { BellRing, Play, RotateCcw, SlidersHorizontal } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { useT } from "@/i18n";
import words from "@/i18n/notifications";
import {
  NOTIFY_KINDS,
  notifySettings,
  TOAST_TIMES,
  type NotifyKind,
  type NotifySettings,
  type ToastTime,
} from "@/lib/notify";
import { usePreferences, useResetPreferences, useSavePreferences } from "@/lib/preferences";
import { previewSound } from "@/lib/sounds";
import { Input } from "@/components/ui/input";
import { Switch as UISwitch } from "@/components/ui/switch";
import { Button, Callout, Segmented, Skeleton, Switch } from "./app/basics";
import { useConfirm } from "./app/confirm";
import { SelectBox } from "./app/select";
import { useToast } from "./app/overlay";
import { desktopPermission } from "./Notifier";

export function NotificationsCard() {
  const t = useT(words).account;
  const { data, isPending } = usePreferences();
  const save = useSavePreferences();
  const toast = useToast();
  const settings = notifySettings(data?.notifications);
  const [permission, setPermission] = useState(desktopPermission);
  const [volume, setVolume] = useState(settings.volume);
  const volumeId = useId();
  const toastTimeId = useId();
  const latest = useRef(settings);
  latest.current = settings;
  // the slider moves at once; the choice is saved when it stops moving
  useEffect(() => setVolume(settings.volume), [settings.volume]);
  useEffect(() => {
    if (volume === latest.current.volume) return;
    const timer = window.setTimeout(() => change({ volume }), 400);
    return () => window.clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [volume]);
  const card = useRef<HTMLElement>(null);
  useEffect(() => {
    // the bell's settings button opens /account#notifications
    if (!isPending && window.location.hash === "#notifications") card.current?.scrollIntoView({ block: "start" });
  }, [isPending]);

  function change(update: Partial<NotifySettings>) {
    save({ notifications: { ...latest.current, ...update } });
  }
  const choose = (kind: NotifyKind, what: "sound" | "toast" | "desktop", on: boolean) =>
    change({ events: { ...latest.current.events, [kind]: { ...latest.current.events[kind], [what]: on } } });

  async function allowDesktop(on: boolean) {
    if (!on) return change({ desktop: false });
    if (permission === "unsupported") return;
    let granted = permission;
    if (granted === "default") {
      try {
        granted = await Notification.requestPermission();
      } catch {
        granted = "denied";
      }
      setPermission(granted);
    }
    if (granted === "granted") change({ desktop: true });
  }

  async function play(kind: NotifyKind) {
    if (!(await previewSound(kind, volume))) toast("info", t.soundNotPlayed);
  }

  if (isPending) return <Skeleton height={320} />;
  return (
    <section className="card" id="notifications" ref={card}>
      <div className="card-head">
        <BellRing size={18} />
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        <div className="notify-table" role="table" aria-label={t.title}>
          <div className="notify-row notify-head" role="row">
            <span role="columnheader">{t.event}</span>
            <span role="columnheader">{t.sound}</span>
            <span role="columnheader">{t.toast}</span>
            <span role="columnheader">{t.desktop}</span>
          </div>
          {NOTIFY_KINDS.map((kind) => {
            const choice = settings.events[kind];
            const name = t.events[kind];
            return (
              <div className="notify-row" role="row" key={kind}>
                <span role="rowheader" className="notify-event">
                  <Button
                    variant="ghost"
                    size="sm"
                    icon={<Play />}
                    aria-label={t.play(name)}
                    title={t.play(name)}
                    onClick={() => void play(kind)}
                  />
                  {name}
                </span>
                <span role="cell">
                  <UISwitch
                    checked={choice.sound}
                    aria-label={`${name}: ${t.sound}`}
                    onCheckedChange={(on) => choose(kind, "sound", on)}
                  />
                </span>
                <span role="cell">
                  <UISwitch
                    checked={choice.toast}
                    aria-label={`${name}: ${t.toast}`}
                    onCheckedChange={(on) => choose(kind, "toast", on)}
                  />
                </span>
                <span role="cell">
                  <UISwitch
                    checked={choice.desktop}
                    disabled={!settings.desktop}
                    aria-label={`${name}: ${t.desktop}`}
                    onCheckedChange={(on) => choose(kind, "desktop", on)}
                  />
                </span>
              </div>
            );
          })}
        </div>

        <div className="notify-volume">
          <label htmlFor={volumeId}>{t.volume}</label>
          <input
            id={volumeId}
            type="range"
            min={0}
            max={100}
            step={5}
            value={volume}
            disabled={settings.muted}
            onChange={(event) => setVolume(Number(event.target.value))}
          />
          <output htmlFor={volumeId} className="mono small">
            {volume}%
          </output>
        </div>

        <Switch
          checked={settings.muted}
          onChange={(on) => change({ muted: on })}
          label={t.muteAll}
          hint={t.muteAllText}
        />

        <div className="stack" style={{ gap: 8 }}>
          <span className="t" style={{ fontWeight: 500 }} id={`${toastTimeId}-name`}>
            {t.toastTime}
          </span>
          <SelectBox
            value={settings.toastTime}
            style={{ maxWidth: 320 }}
            aria-labelledby={`${toastTimeId}-name`}
            aria-describedby={`${toastTimeId}-desc`}
            onValueChange={(toastTime) => change({ toastTime: toastTime as ToastTime })}
          >
            {TOAST_TIMES.map((time) => (
              <option key={time} value={time}>
                {t.toastTimes[time]}
              </option>
            ))}
          </SelectBox>
          <span className="small muted" id={`${toastTimeId}-desc`}>
            {t.toastTimeText}
          </span>
        </div>

        <div className="stack" style={{ gap: 8 }}>
          <span className="t" style={{ fontWeight: 500 }}>
            {t.scope}
          </span>
          <Segmented<"mine" | "all">
            value={settings.scope}
            onChange={(scope) => change({ scope })}
            options={[
              { value: "mine", label: t.scopeMine },
              { value: "all", label: t.scopeAll },
            ]}
          />
          <span className="small muted">{t.scopeText}</span>
        </div>

        <div className="stack" style={{ gap: 8 }}>
          <Switch
            checked={settings.quiet.on}
            onChange={(on) => change({ quiet: { ...settings.quiet, on } })}
            label={t.quiet}
            hint={t.quietText}
          />
          <div className="row-wrap notify-quiet">
            <label>
              <span className="small muted">{t.from}</span>
              <Input
                type="time"
                value={settings.quiet.from}
                disabled={!settings.quiet.on}
                onChange={(e) =>
                  /^\d\d:\d\d$/.test(e.target.value) && change({ quiet: { ...settings.quiet, from: e.target.value } })
                }
              />
            </label>
            <label>
              <span className="small muted">{t.to}</span>
              <Input
                type="time"
                value={settings.quiet.to}
                disabled={!settings.quiet.on}
                onChange={(e) =>
                  /^\d\d:\d\d$/.test(e.target.value) && change({ quiet: { ...settings.quiet, to: e.target.value } })
                }
              />
            </label>
          </div>
        </div>

        <div className="stack" style={{ gap: 8 }}>
          <Switch
            checked={settings.desktop && permission === "granted"}
            disabled={permission === "unsupported" || permission === "denied"}
            onChange={(on) => void allowDesktop(on)}
            label={t.desktopTitle}
            hint={t.desktopText}
          />
          {permission === "default" && !settings.desktop && (
            <div>
              <Button size="sm" onClick={() => void allowDesktop(true)}>
                {t.allow}
              </Button>
            </div>
          )}
          {permission === "granted" && <span className="small muted">{t.allowed}</span>}
          {permission === "denied" && <Callout tone="warning">{t.blocked}</Callout>}
          {permission === "unsupported" && <span className="small muted">{t.unsupported}</span>}
        </div>
      </div>
    </section>
  );
}

export function PreferencesCard() {
  const t = useT(words).preferences;
  const reset = useResetPreferences();
  const toast = useToast();
  const [confirm, dialog] = useConfirm();
  const [busy, setBusy] = useState(false);
  const run = async () => {
    if (!(await confirm({ title: t.resetQuestion, text: t.resetText, action: t.reset, danger: true }))) return;
    setBusy(true);
    try {
      await reset();
      toast("success", t.resetDone);
    } catch {
      toast("error", t.notReset);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="card">
      <div className="card-head">
        <SlidersHorizontal size={18} />
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body">
        <Button size="sm" icon={<RotateCcw />} loading={busy} onClick={() => void run()}>
          {t.reset}
        </Button>
      </div>
      {dialog}
    </section>
  );
}
