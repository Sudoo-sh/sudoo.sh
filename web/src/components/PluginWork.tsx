// Installing, updating and removing plugins from the Plugins page. The work stays where it was started: the button
// becomes a ring that fills as the job goes on, then a tick. The page's cards share what is known about it
// (usePluginWork), also after the page was loaded again or when someone else started it.

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, errorText } from "@/api/client";
import { keys, useJob, usePlugins, usePluginWorkList } from "@/api/queries";
import type { InstalledPlugin, Job } from "@/api/types";
import { JobDrawer } from "@/components/JobDrawer";
import { Button, MarkSpinner } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import dict from "@/i18n/plugins";
import { percent } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { adopted, isData, readyToRestart, underWay, type Verb, type Work, type Works } from "@/lib/plugin-work";
import { waitForBackend } from "@/lib/restart";
import { serverReason } from "@/lib/server-reasons";

/** How long the tick stays before the card shows its new state. */
const DONE_MS = 2200;

export interface Subject {
  id: string;
  name: string;
  type?: string | null;
}
interface PluginWork {
  works: Works;
  /** Start a job for a plugin; false when it was refused, or when one is already under way. */
  start: (plugin: Subject, verb: Verb, request: () => Promise<Job>) => Promise<boolean>;
  /** Turn an installed effect on or off: it needs no job. */
  turn: (plugin: Subject, on: boolean) => Promise<void>;
  details: (job: string) => void;
}

const Context = createContext<PluginWork | null>(null);

export function usePluginWork(): PluginWork {
  const found = useContext(Context);
  if (!found) throw new Error("usePluginWork needs PluginWorkProvider");
  return found;
}

/** Whether a card for this plugin is on the page: it then shows the end of the work itself. */
const hasCard = (id: string) => !!document.querySelector(`[data-plugin-card="${CSS.escape(id)}"]`);

export function PluginWorkProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const toast = useToast();
  const t = useT(dict).work;
  const { data: installed } = usePlugins();
  const { data: reported } = usePluginWorkList();
  const [works, setWorks] = useState<Works>({});
  const [shown, setShown] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const names = useRef(new Map<string, string>());
  const pressed = useRef(new Set<string>()); // a second press in the same moment, before the page is drawn again
  const waiting = useRef(false);
  const over = useRef(new Set<string>()); // jobs whose end was told: a list read a moment too early may still name them
  for (const plugin of installed ?? []) names.current.set(plugin.id, plugin.name);
  const nameOf = (id: string) => names.current.get(id) ?? id;

  const put = useCallback(
    (id: string, change: (work: Work | undefined) => Work | undefined) =>
      setWorks((all) => {
        const { [id]: old, ...rest } = all;
        const next = change(old);
        return next ? { ...rest, [id]: next } : rest;
      }),
    [],
  );

  useEffect(() => {
    const going = reported?.filter(({ job }) => !over.current.has(job.id)) ?? [];
    if (going.length) setWorks((all) => adopted(all, going, installed ?? []));
  }, [reported, installed]);

  const finished = async (id: string, verb: Verb) => {
    await client.invalidateQueries();
    // the panel answers, but has not restarted yet (an instance's job still runs): the card goes on waiting
    const now = client.getQueryData<InstalledPlugin[]>(keys.plugins)?.find((plugin) => plugin.id === id);
    if (now?.restart_pending) return put(id, () => undefined);
    const text = t.done[verb](nameOf(id));
    setSaid(text);
    if (verb === "uninstalled" || !hasCard(id)) toast("success", text);
    if (verb === "uninstalled") return put(id, () => undefined);
    put(id, (work) => work && { ...work, stage: "done" });
    setTimeout(() => put(id, (work) => (work?.stage === "done" ? undefined : work)), DONE_MS);
  };

  const ended = (id: string, job: Job) => {
    const work = works[id];
    if (!work || work.job !== job.id || work.stage !== "running") return;
    over.current.add(job.id);
    if (job.status === "failed") {
      const text = t.notDone[work.verb](nameOf(id));
      setSaid(text);
      toast("error", text, job.error ? serverReason(job.error) : t.openDetails);
      put(id, (current) => current && (work.verb === "uninstalled" ? undefined : { ...current, stage: "failed" }));
    } else if (work.restarts) {
      put(id, (current) => current && { ...current, stage: "restarting" });
    } else void finished(id, work.verb);
  };

  // the panel restarts once, after the last job
  useEffect(() => {
    if (waiting.current || !readyToRestart(works)) return;
    waiting.current = true;
    setSaid(t.restarting);
    void waitForBackend().then(async (back) => {
      waiting.current = false;
      if (!back) toast("error", t.slow, t.slowText);
      await Promise.all(
        Object.entries(works)
          .filter(([, work]) => work.stage === "restarting")
          .map(([id, work]) => (back ? finished(id, work.verb) : put(id, () => undefined))),
      );
    });
  }, [works]);

  const start: PluginWork["start"] = async (plugin, verb, request) => {
    if (pressed.current.has(plugin.id) || underWay(works[plugin.id])) return false;
    pressed.current.add(plugin.id);
    names.current.set(plugin.id, plugin.name);
    const restarts = !isData(plugin.type);
    put(plugin.id, () => ({ verb, job: null, restarts, stage: "running" }));
    setSaid(t.doing[verb](plugin.name));
    try {
      const job = await request();
      put(plugin.id, () => ({ verb, job: job.id, restarts, stage: "running" }));
      return true;
    } catch (error) {
      put(plugin.id, () => undefined);
      setSaid(t.notDone[verb](plugin.name));
      toast("error", t.notDone[verb](plugin.name), errorText(error));
      void client.invalidateQueries({ queryKey: keys.plugins }); // another page may have started it: show that
      return false;
    } finally {
      pressed.current.delete(plugin.id);
    }
  };

  const turn: PluginWork["turn"] = async (plugin, on) => {
    if (pressed.current.has(plugin.id)) return;
    pressed.current.add(plugin.id);
    names.current.set(plugin.id, plugin.name);
    try {
      await api.post(`/plugins/${pathPart(plugin.id)}/${on ? "enable" : "disable"}`);
      if (on) {
        put(plugin.id, () => ({ verb: "turned_on", job: null, restarts: false, stage: "done" }));
        await finished(plugin.id, "turned_on");
      } else {
        await client.invalidateQueries();
        setSaid(t.turnedOff(plugin.name));
      }
    } catch (error) {
      toast("error", t.notChanged(plugin.name), errorText(error));
    } finally {
      pressed.current.delete(plugin.id);
    }
  };

  return (
    <Context.Provider value={{ works, start, turn, details: setShown }}>
      {children}
      {Object.entries(works).map(
        ([id, work]) =>
          work.job && work.stage === "running" && <Follow key={work.job} job={work.job} onEnd={(j) => ended(id, j)} />,
      )}
      <span className="sr-only" role="status">
        {said}
      </span>
      {shown && <JobDrawer id={shown} onClose={() => setShown(null)} />}
    </Context.Provider>
  );
}

/** Reads one job until it ends (it is kept up to date by the live events). */
function Follow({ job: id, onEnd }: { job: string; onEnd: (job: Job) => void }) {
  const { data: job } = useJob(id);
  const told = useRef(false);
  useEffect(() => {
    if (told.current || (job?.status !== "success" && job?.status !== "failed")) return;
    told.current = true;
    onEnd(job);
  }, [job, onEnd]);
  return null;
}

/** A ring that fills with `value` percent; when the work is done it closes and a tick draws itself. */
export function Ring({ value, done }: { value: number; done?: boolean }) {
  return (
    <svg className="work-ring" viewBox="0 0 24 24" aria-hidden focusable="false" data-done={done || undefined}>
      <circle className="track" cx="12" cy="12" r="9.5" />
      {(done || value > 0) && ( // nothing yet: no dot of the line's round end
        <circle
          className="fill"
          cx="12"
          cy="12"
          r="9.5"
          pathLength={100}
          strokeDasharray={100}
          strokeDashoffset={100 - (done ? 100 : value)}
        />
      )}
      {done && <path className="tick" d="M7.8 12.4l2.9 2.9 5.6-6.1" pathLength={100} />}
    </svg>
  );
}

/** The button of a plugin while work is under way on it, just done, or refused by it; `children` otherwise. One
 *  element all the way, so the keyboard's focus stays on it. Pressed while it works, it shows the job's steps. */
export function WorkButton({
  plugin,
  label,
  icon,
  variant,
  accent,
  disabled,
  onPress,
}: {
  plugin: Subject;
  label: string;
  icon?: ReactNode;
  variant?: "primary" | "ghost" | "soft";
  /** the card's main action: the panel's colour, softly */
  accent?: boolean;
  disabled?: boolean;
  onPress: () => void;
}) {
  const { works, details } = usePluginWork();
  const t = useT(dict);
  const work = works[plugin.id];
  const { data: job } = useJob(work?.job ?? null);
  const button = useRef<HTMLButtonElement>(null);
  // the button leaves the card (an installed plugin has none): the focus goes to the card's own link
  useLayoutEffect(() => {
    const element = button.current;
    return () => {
      if (!element || document.activeElement !== element) return;
      const next = element.closest("[data-plugin-card]")?.querySelector<HTMLElement>(".pc-open");
      queueMicrotask(() => next?.focus({ preventScroll: true }));
    };
  }, []);

  if (work?.stage === "done")
    return (
      <Button ref={button} size="sm" variant="ghost" className="work-button" aria-disabled data-stage="done">
        <Ring value={100} done />{" "}
        {work.verb === "updated" ? t.card.updated : work.restarts ? t.card.installed : t.card.on}
      </Button>
    );
  if (underWay(work)) {
    const value = work!.stage === "running" && job?.status !== "queued" ? (job?.progress_percent ?? null) : null;
    const words =
      work!.stage === "restarting"
        ? t.card.restarting
        : job?.status === "queued"
          ? t.card.waiting
          : value === null
            ? t.card.starting
            : percent(value);
    return (
      <Button
        ref={button}
        size="sm"
        variant="ghost"
        className="work-button"
        data-stage={work!.stage}
        aria-label={`${t.work.doing[work!.verb](plugin.name)}: ${words}. ${t.card.details}`}
        aria-disabled={!work!.job || undefined}
        onClick={() => work!.job && details(work!.job)}
      >
        {value === null && job?.status !== "queued" ? <MarkSpinner /> : <Ring value={value ?? 0} />}{" "}
        <span className="tabular">{words}</span>
      </Button>
    );
  }
  return (
    <Button
      ref={button}
      size="sm"
      variant={variant}
      icon={icon}
      className={accent ? "work-button accent" : "work-button"}
      disabled={disabled}
      aria-label={`${label}: ${plugin.name}`}
      onClick={onPress}
    >
      {label}
    </Button>
  );
}
