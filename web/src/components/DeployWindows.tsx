// Deploy windows (web/v1/deploy_windows.py): the card of a project's Settings tab (the project's and each stage's
// windows and freezes, what waits on its branches, who forced what), the card of a branch's settings (its own windows,
// what waits, Apply now and Apply at) and the short notice above a branch's history while something waits.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Lock, Plus, Snowflake, Trash2, Zap } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { api, errorText } from "@/api/client";
import type {
  DeployFreeze,
  DeployLevel,
  DeployLogEntry,
  DeployPolicy,
  DeployState,
  DeployWaiting,
  DeployWindow,
  DeployWindowsBranch,
  DeployWindowsProject,
  ProjectBranch,
  ProjectDetail,
  Stage,
} from "@/api/types";
import { Button, Callout, Skeleton, Switch, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { CommitHash } from "@/components/CommitHash";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useLocale, useT } from "@/i18n";
import words from "@/i18n/deploy-windows";
import { ago } from "@/lib/format";
import {
  EMPTY_POLICY,
  localToIso,
  NEW_WINDOW,
  openingParts,
  policyProblem,
  windowCrossesMidnight,
  withDay,
} from "@/lib/deploy-windows";

const STAGES: Stage[] = ["production", "staging", "development"];
const projectPath = (project: string) => `/projects/${encodeURIComponent(project)}/deploy-windows`;
const branchPath = (project: string, branch: string) =>
  `/projects/${encodeURIComponent(project)}/branches/${branch.split("/").map(encodeURIComponent).join("/")}/deploy-windows`;
export const deployKey = (project: string, branch?: string) =>
  ["project", project, "deploy-windows", branch ?? ""] as const;

// ---------------------------------------------------------------- the state in words

function useOpening() {
  const locale = useLocale();
  return (iso: string, timezone: string) => openingParts(iso, timezone, locale);
}

function StatusLine({ state }: { state: DeployState }) {
  const t = useT(words);
  const parts = useOpening();
  const at = state.next_opening ? parts(state.next_opening, state.timezone) : null;
  let text: string;
  let tone: "positive" | "caution" | "negative" | undefined;
  if (!state.restricted || !state.enabled) {
    text = t.status.unrestricted;
  } else if (state.status === "open") {
    text = t.status.open;
    tone = "positive";
  } else if (state.status === "frozen" && state.freeze) {
    text = t.status.frozen(state.freeze.reason);
    tone = "negative";
  } else if (state.status === "waiting" && at) {
    text = t.status.waiting(at.day, at.time);
    tone = "caution";
  } else {
    text = t.status.no_opening;
    tone = "negative";
  }
  return (
    <div className="dw-status row-wrap">
      <Tag tone={tone} icon={state.status === "frozen" ? <Snowflake size={12} /> : <CalendarClock size={12} />}>
        {text}
      </Tag>
      {state.status === "frozen" && at && <span className="xsmall muted">{t.opensAfterFreeze(at.day, at.time)}</span>}
      {state.restricted && <span className="xsmall faint">{t.zone(state.timezone, state.utc_offset)}</span>}
    </div>
  );
}

// ---------------------------------------------------------------- the policy editor

function WindowRow({
  value,
  disabled,
  onChange,
  onRemove,
}: {
  value: DeployWindow;
  disabled: boolean;
  onChange: (value: DeployWindow) => void;
  onRemove: () => void;
}) {
  const t = useT(words);
  return (
    <div className="dw-row">
      <div className="dw-days" role="group" aria-label={t.windows}>
        {t.days.map((label, day) => (
          <button
            key={day}
            type="button"
            className="dw-day"
            aria-pressed={value.days.includes(day)}
            aria-label={t.dayNames[day]}
            disabled={disabled}
            onClick={() => onChange({ ...value, days: withDay(value.days, day) })}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="dw-times row-wrap">
        <label className="dw-time">
          <span className="xsmall muted">{t.from}</span>
          <Input
            dir="ltr"
            inputMode="numeric"
            maxLength={5}
            value={value.start}
            disabled={disabled}
            onChange={(e) => onChange({ ...value, start: e.target.value.trim() })}
          />
        </label>
        <label className="dw-time">
          <span className="xsmall muted">{t.to}</span>
          <Input
            dir="ltr"
            inputMode="numeric"
            maxLength={5}
            value={value.end}
            disabled={disabled}
            onChange={(e) => onChange({ ...value, end: e.target.value.trim() })}
          />
        </label>
        {windowCrossesMidnight(value) && <span className="xsmall faint">{t.crossesMidnight}</span>}
        <span className="spacer" />
        <Button
          size="sm"
          variant="ghost"
          icon={<Trash2 />}
          aria-label={t.remove}
          disabled={disabled}
          onClick={onRemove}
        />
      </div>
    </div>
  );
}

function FreezeRow({
  value,
  disabled,
  onChange,
  onRemove,
}: {
  value: DeployFreeze;
  disabled: boolean;
  onChange: (value: DeployFreeze) => void;
  onRemove: () => void;
}) {
  const t = useT(words);
  return (
    <div className="dw-row">
      <div className="dw-times row-wrap">
        <label className="dw-time">
          <span className="xsmall muted">{t.freezeStart}</span>
          <Input
            type="date"
            dir="ltr"
            value={value.start}
            disabled={disabled}
            onChange={(e) => onChange({ ...value, start: e.target.value })}
          />
        </label>
        <label className="dw-time">
          <span className="xsmall muted">{t.freezeEnd}</span>
          <Input
            type="date"
            dir="ltr"
            value={value.end}
            disabled={disabled}
            onChange={(e) => onChange({ ...value, end: e.target.value })}
          />
        </label>
        <span className="spacer" />
        <Button
          size="sm"
          variant="ghost"
          icon={<Trash2 />}
          aria-label={t.remove}
          disabled={disabled}
          onClick={onRemove}
        />
      </div>
      <label className="dw-reason">
        <span className="xsmall muted">{t.freezeReason}</span>
        <Input
          maxLength={300}
          value={value.reason}
          placeholder={t.freezeReasonPlaceholder}
          disabled={disabled}
          onChange={(e) => onChange({ ...value, reason: e.target.value })}
        />
      </label>
    </div>
  );
}

function PolicyFields({
  value,
  serverZone,
  disabled,
  onChange,
}: {
  value: DeployPolicy;
  serverZone: string;
  disabled: boolean;
  onChange: (value: DeployPolicy) => void;
}) {
  const t = useT(words);
  const id = useId();
  const setWindow = (index: number, next: DeployWindow | null) =>
    onChange({
      ...value,
      windows: next
        ? value.windows.map((w, i) => (i === index ? next : w))
        : value.windows.filter((_, i) => i !== index),
    });
  const setFreeze = (index: number, next: DeployFreeze | null) =>
    onChange({
      ...value,
      freezes: next
        ? value.freezes.map((f, i) => (i === index ? next : f))
        : value.freezes.filter((_, i) => i !== index),
    });
  return (
    <div className="stack">
      <div className="bo-field">
        <div className="bo-field-head">
          <h4>{t.windows}</h4>
        </div>
        <p className="xsmall faint">{t.windowsHint}</p>
        {value.windows.length === 0 && <p className="small muted">{t.noWindows}</p>}
        {value.windows.map((w, index) => (
          <WindowRow
            key={index}
            value={w}
            disabled={disabled}
            onChange={(next) => setWindow(index, next)}
            onRemove={() => setWindow(index, null)}
          />
        ))}
        <div>
          <Button
            size="sm"
            icon={<Plus />}
            disabled={disabled || value.windows.length >= 20}
            onClick={() => onChange({ ...value, windows: [...value.windows, { ...NEW_WINDOW }] })}
          >
            {t.addWindow}
          </Button>
        </div>
      </div>
      <div className="bo-field">
        <div className="bo-field-head">
          <h4>{t.freezes}</h4>
        </div>
        <p className="xsmall faint">{t.freezesHint}</p>
        {value.freezes.length === 0 && <p className="small muted">{t.noFreezes}</p>}
        {value.freezes.map((f, index) => (
          <FreezeRow
            key={index}
            value={f}
            disabled={disabled}
            onChange={(next) => setFreeze(index, next)}
            onRemove={() => setFreeze(index, null)}
          />
        ))}
        <div>
          <Button
            size="sm"
            icon={<Plus />}
            disabled={disabled || value.freezes.length >= 50}
            onClick={() => onChange({ ...value, freezes: [...value.freezes, { start: "", end: "", reason: "" }] })}
          >
            {t.addFreeze}
          </Button>
        </div>
      </div>
      <div className="bo-field">
        <div className="bo-field-head">
          <h4>
            <label htmlFor={`${id}-zone`}>{t.timezone}</label>
          </h4>
        </div>
        <Input
          id={`${id}-zone`}
          dir="ltr"
          maxLength={64}
          value={value.timezone ?? ""}
          placeholder={t.timezonePlaceholder(serverZone)}
          disabled={disabled}
          onChange={(e) => onChange({ ...value, timezone: e.target.value.trim() || null })}
        />
        <p className="xsmall faint">{t.timezoneHint}</p>
      </div>
    </div>
  );
}

/** One level's own policy: follow the level above, or its own windows (with a lock for the levels below). */
function LevelEditor({
  title,
  own,
  locked,
  lockLabel,
  parent,
  boundBy,
  serverZone,
  editable,
  saving,
  onSave,
}: {
  title?: string;
  own: DeployPolicy | null;
  locked?: boolean;
  lockLabel?: string;
  parent: DeployLevel;
  boundBy: DeployLevel | null;
  serverZone: string;
  editable: boolean;
  saving: boolean;
  onSave: (body: { policy: DeployPolicy | null; locked?: boolean }) => void;
}) {
  const t = useT(words);
  const [mine, setMine] = useState(own !== null);
  const [policy, setPolicy] = useState<DeployPolicy>(own ?? EMPTY_POLICY);
  const [lock, setLock] = useState(Boolean(locked));
  useEffect(() => {
    setMine(own !== null);
    setPolicy(own ?? EMPTY_POLICY);
    setLock(Boolean(locked));
  }, [own, locked]);
  const disabled = !editable || boundBy !== null;
  const problem = mine ? policyProblem(policy) : null;
  const changed =
    mine !== (own !== null) ||
    (mine && JSON.stringify(policy) !== JSON.stringify(own)) ||
    (lockLabel !== undefined && lock !== Boolean(locked));
  return (
    <div className="stack">
      {title && <h3 className="section-title">{title}</h3>}
      {boundBy && (
        <p className="xsmall faint row" style={{ gap: 6 }}>
          <Lock size={12} aria-hidden="true" /> {t.lockedAbove(t.levels[boundBy] ?? boundBy)}
        </p>
      )}
      <Switch
        checked={mine}
        disabled={disabled}
        onChange={setMine}
        label={t.ownPolicy}
        hint={mine ? undefined : t.inherit(t.levels[parent] ?? parent)}
      />
      {mine && <PolicyFields value={policy} serverZone={serverZone} disabled={disabled} onChange={setPolicy} />}
      {lockLabel !== undefined && <Switch checked={lock} disabled={disabled} onChange={setLock} label={lockLabel} />}
      {problem && <Callout tone="warning">{t.problems[problem]}</Callout>}
      <div className="row-wrap">
        <span className="spacer" />
        <Button
          variant="primary"
          disabled={disabled || !changed || problem !== null}
          loading={saving}
          onClick={() => onSave({ policy: mine ? policy : null, ...(lockLabel !== undefined ? { locked: lock } : {}) })}
        >
          {t.save}
        </Button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- what waits, what was applied

function WaitingBlock({ waiting, repository }: { waiting: DeployWaiting; repository: string | null | undefined }) {
  const t = useT(words);
  const parts = useOpening();
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const scheduled = waiting.scheduled ? parts(waiting.scheduled.at, zone) : null;
  return (
    <div className="stack-sm">
      {waiting.count > 0 && (
        <p className="small row-wrap" style={{ gap: 6 }}>
          <strong>{t.waiting(waiting.count)}</strong>
          {waiting.since && <span className="xsmall faint">{t.waitingSince(ago(waiting.since))}</span>}
        </p>
      )}
      {waiting.commits.length > 0 && (
        <ul className="dw-commits">
          {waiting.commits.map((c) => (
            <li key={c.full_sha} className="row" style={{ gap: 8 }}>
              <CommitHash sha={c.full_sha} repository={repository} />
              <span className="small dw-subject">{c.subject}</span>
              {c.author && <span className="xsmall faint">{c.author}</span>}
            </li>
          ))}
        </ul>
      )}
      {waiting.count > 1 && <p className="xsmall faint">{t.newestApplied}</p>}
      {scheduled && waiting.scheduled && (
        <p className="small row-wrap" style={{ gap: 6 }}>
          <CalendarClock size={14} aria-hidden="true" />
          {t.scheduled(scheduled.day, scheduled.time, waiting.scheduled.by)}
          {waiting.scheduled.forced && <Tag tone="caution">{t.scheduledForced}</Tag>}
        </p>
      )}
    </div>
  );
}

function LogList({ entries, withBranch }: { entries: DeployLogEntry[]; withBranch: boolean }) {
  const t = useT(words);
  if (entries.length === 0) return <p className="small muted">{t.noLog}</p>;
  return (
    <ul className="dw-log">
      {entries.map((entry, index) => (
        <li key={`${entry.at}-${index}`} className="row-wrap" style={{ gap: 8 }}>
          <DeployMark kind={entry.kind} />
          <span className="small">{withBranch ? t.logLine(entry.branch, entry.by) : entry.by}</span>
          {entry.reason && <span className="small muted">{entry.reason}</span>}
          {entry.at && <span className="xsmall faint">{ago(entry.at)}</span>}
        </li>
      ))}
    </ul>
  );
}

/** How a build was applied (the Builds page and the history): in the window, scheduled, forced. */
export function DeployMark({ kind }: { kind: string }) {
  const t = useT(words);
  const tone =
    kind === "forced" ? "negative" : kind === "scheduled" ? "accent" : kind === "window" ? "positive" : undefined;
  return (
    <Tag tone={tone} icon={kind === "forced" ? <Zap size={12} /> : <CalendarClock size={12} />}>
      {t.kinds[kind] ?? kind}
    </Tag>
  );
}

// ---------------------------------------------------------------- the project's card

export function ProjectDeployWindows({ project }: { project: ProjectDetail }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const key = deployKey(project.id);
  const { data, isPending, error } = useQuery({
    queryKey: key,
    queryFn: () => api.get<DeployWindowsProject>(projectPath(project.id)),
    staleTime: 30_000,
  });
  const save = useMutation({
    mutationFn: (body: { stage?: Stage; policy: DeployPolicy | null; locked?: boolean }) =>
      api.put<DeployWindowsProject>(projectPath(project.id), body),
    onSuccess: (answer) => {
      client.setQueryData(key, answer);
      void client.invalidateQueries({ queryKey: ["project", project.id, "deploy-windows"] });
      toast("success", t.saved);
    },
    onError: (failure) => toast("error", t.notSaved, errorText(failure)),
  });
  if (isPending) return <Skeleton height={220} />;
  if (error || !data) return <Callout tone="danger">{errorText(error)}</Callout>;
  return (
    <section className="card" aria-labelledby={`${id}-title`}>
      <div className="card-head">
        <h2 id={`${id}-title`}>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.projectText}</p>
        {!data.server.enabled && <Callout tone="info">{t.disabled}</Callout>}
        {!data.can_change && <Callout tone="info">{t.readOnly}</Callout>}
        <StatusLine state={data} />
        <LevelEditor
          own={data.own.policy}
          locked={data.own.locked}
          lockLabel={t.lock}
          parent="server"
          boundBy={null}
          serverZone={data.server.timezone}
          editable={data.can_change}
          saving={save.isPending && save.variables?.stage === undefined}
          onSave={(body) => save.mutate(body)}
        />
        {data.changed_by && data.changed_at && (
          <span className="xsmall faint">{t.changed(data.changed_by, ago(data.changed_at))}</span>
        )}
        <div className="dw-stages stack">
          <h3 className="section-title">{t.stagesTitle}</h3>
          {STAGES.map((stage) => {
            const found = data.stages[stage];
            return (
              <details key={stage} className="dw-stage">
                <summary className="row-wrap" style={{ gap: 8 }}>
                  <strong>{t.stages[stage]}</strong>
                  <span className="xsmall faint">{t.source(t.levels[found.source] ?? found.source)}</span>
                  <StatusLine state={found} />
                </summary>
                <LevelEditor
                  own={found.policy}
                  locked={found.locked}
                  lockLabel={t.lockStage}
                  parent="project"
                  boundBy={found.bound}
                  serverZone={data.server.timezone}
                  editable={data.can_change}
                  saving={save.isPending && save.variables?.stage === stage}
                  onSave={(body) => save.mutate({ ...body, stage })}
                />
              </details>
            );
          })}
        </div>
        <div className="stack-sm">
          <h3 className="section-title">{t.projectWaiting}</h3>
          {data.waiting.length === 0 && <p className="small muted">{t.nothingWaiting}</p>}
          {data.waiting.map((w) => (
            <div key={w.instance} className="dw-waiting">
              <p className="small">
                <bdi dir="ltr">{w.branch}</bdi>
              </p>
              <WaitingBlock waiting={w} repository={project.repository?.url} />
            </div>
          ))}
        </div>
        <div className="stack-sm">
          <h3 className="section-title">{t.logTitle}</h3>
          <LogList entries={data.log} withBranch />
        </div>
      </div>
    </section>
  );
}

// ---------------------------------------------------------------- the branch's card

function useBranchWindows(project: string, branch: string) {
  return useQuery({
    queryKey: deployKey(project, branch),
    queryFn: () => api.get<DeployWindowsBranch>(branchPath(project, branch)),
    staleTime: 30_000,
  });
}

export function BranchDeployWindows({ project, branch }: { project: ProjectDetail; branch: ProjectBranch }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const key = deployKey(project.id, branch.name);
  const { data, isPending, error } = useBranchWindows(project.id, branch.name);
  const [dialog, setDialog] = useState<"now" | "at" | null>(null);
  const done = (answer: DeployWindowsBranch) => {
    client.setQueryData(key, answer);
    void client.invalidateQueries({ queryKey: ["project", project.id, "deploy-windows", ""] });
  };
  const save = useMutation({
    mutationFn: (body: { policy: DeployPolicy | null }) =>
      api.put<DeployWindowsBranch>(branchPath(project.id, branch.name), body),
    onSuccess: (answer) => {
      done(answer);
      toast("success", t.saved);
    },
    onError: (failure) => toast("error", t.notSaved, errorText(failure)),
  });
  const cancel = useMutation({
    mutationFn: () => api.del<DeployWindowsBranch>(`${branchPath(project.id, branch.name)}/schedule`),
    onSuccess: (answer) => {
      done(answer);
      toast("success", t.scheduleCancelled);
    },
    onError: (failure) => toast("error", t.notApplied, errorText(failure)),
  });
  if (isPending) return <Skeleton height={220} />;
  if (error || !data) return <Callout tone="danger">{errorText(error)}</Callout>;
  const closed = data.restricted && data.enabled && !data.open;
  const mayNow = data.can_apply && (!closed || data.can_force) && data.instances.length > 0;
  return (
    <section className="card" aria-labelledby={`${id}-title`}>
      <div className="card-head">
        <h2 id={`${id}-title`}>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.branchText}</p>
        {!data.enabled && <Callout tone="info">{t.disabled}</Callout>}
        <div className="row-wrap" style={{ gap: 8 }}>
          <StatusLine state={data} />
          <span className="xsmall faint">{t.source(t.levels[data.source] ?? data.source)}</span>
        </div>
        <div className="stack-sm">
          <h3 className="section-title">{t.waitingTitle}</h3>
          {data.waiting ? (
            <WaitingBlock waiting={data.waiting} repository={project.repository?.url} />
          ) : (
            <p className="small muted">{t.nothingWaiting}</p>
          )}
          {data.can_apply && data.instances.length > 0 && (
            <div className="row-wrap" style={{ gap: 8 }}>
              <Button
                variant={closed ? "default" : "primary"}
                icon={<Zap />}
                disabled={!mayNow}
                onClick={() => setDialog("now")}
              >
                {t.applyNow}
              </Button>
              <Button icon={<CalendarClock />} onClick={() => setDialog("at")}>
                {t.applyAt}
              </Button>
              {data.waiting?.scheduled && (
                <Button variant="ghost" loading={cancel.isPending} onClick={() => cancel.mutate()}>
                  {t.cancelSchedule}
                </Button>
              )}
            </div>
          )}
          {closed && data.can_apply && !data.can_force && <p className="xsmall faint">{t.forceNeedsRight}</p>}
        </div>
        {!data.can_change && <Callout tone="info">{t.readOnly}</Callout>}
        {data.ignored.includes("branch") && <Callout tone="warning">{t.ignored}</Callout>}
        <LevelEditor
          own={data.own.policy}
          parent="stage"
          boundBy={data.bound}
          serverZone={data.timezone}
          editable={data.can_change}
          saving={save.isPending}
          onSave={(body) => save.mutate({ policy: body.policy })}
        />
        <div className="stack-sm">
          <h3 className="section-title">{t.logTitle}</h3>
          <LogList entries={data.log} withBranch={false} />
        </div>
      </div>
      {dialog === "now" && (
        <ApplyNowDialog
          project={project.id}
          branch={branch.name}
          state={data}
          onDone={done}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === "at" && (
        <ApplyAtDialog project={project.id} branch={branch.name} onDone={done} onClose={() => setDialog(null)} />
      )}
    </section>
  );
}

function ApplyNowDialog({
  project,
  branch,
  state,
  onDone,
  onClose,
}: {
  project: string;
  branch: string;
  state: DeployWindowsBranch;
  onDone: (answer: DeployWindowsBranch) => void;
  onClose: () => void;
}) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const forced = state.restricted && state.enabled && !state.open;
  const [reason, setReason] = useState("");
  const apply = useMutation({
    mutationFn: () => api.post(`${branchPath(project, branch)}/apply`, reason.trim() ? { reason: reason.trim() } : {}),
    onSuccess: async () => {
      toast("success", t.applied);
      onDone(
        await client.fetchQuery({
          queryKey: deployKey(project, branch),
          queryFn: () => api.get<DeployWindowsBranch>(branchPath(project, branch)),
        }),
      );
      onClose();
    },
    onError: (failure) => toast("error", t.notApplied, errorText(failure)),
  });
  const needsReason = forced && state.requires_reason && !reason.trim();
  return (
    <Modal
      title={forced ? t.forceTitle : t.applyNowTitle}
      description={forced ? t.forceText : t.applyNowText}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button variant="primary" disabled={needsReason} loading={apply.isPending} onClick={() => apply.mutate()}>
            {t.confirm}
          </Button>
        </>
      }
    >
      {forced && (
        <label className="stack-sm" htmlFor={`${id}-reason`}>
          <span className="small">{t.reason}</span>
          <Textarea
            id={`${id}-reason`}
            maxLength={300}
            rows={3}
            value={reason}
            placeholder={t.reasonPlaceholder}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      )}
    </Modal>
  );
}

function ApplyAtDialog({
  project,
  branch,
  onDone,
  onClose,
}: {
  project: string;
  branch: string;
  onDone: (answer: DeployWindowsBranch) => void;
  onClose: () => void;
}) {
  const t = useT(words);
  const toast = useToast();
  const id = useId();
  const [when, setWhen] = useState("");
  const [reason, setReason] = useState("");
  const at = localToIso(when);
  const schedule = useMutation({
    mutationFn: () =>
      api.post<DeployWindowsBranch>(`${branchPath(project, branch)}/schedule`, {
        at,
        ...(reason.trim() ? { reason: reason.trim() } : {}),
      }),
    onSuccess: (answer) => {
      toast("success", t.scheduleSaved);
      onDone(answer);
      onClose();
    },
    onError: (failure) => toast("error", t.notApplied, errorText(failure)),
  });
  return (
    <Modal
      title={t.applyAtTitle}
      description={t.applyAtText}
      onClose={onClose}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t.cancel}
          </Button>
          <Button variant="primary" disabled={!at} loading={schedule.isPending} onClick={() => schedule.mutate()}>
            {t.schedule}
          </Button>
        </>
      }
    >
      <div className="stack">
        <label className="stack-sm" htmlFor={`${id}-when`}>
          <span className="small">{t.when}</span>
          <Input
            id={`${id}-when`}
            type="datetime-local"
            dir="ltr"
            value={when}
            onChange={(e) => setWhen(e.target.value)}
          />
        </label>
        <label className="stack-sm" htmlFor={`${id}-reason`}>
          <span className="small">{t.reasonOptional}</span>
          <Textarea
            id={`${id}-reason`}
            maxLength={300}
            rows={2}
            value={reason}
            placeholder={t.reasonPlaceholder}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- the notice above a branch's history

export function BranchDeployNotice({ project, branch }: { project: string; branch: string }) {
  const t = useT(words);
  const parts = useOpening();
  const { data } = useBranchWindows(project, branch);
  const waiting = data?.waiting;
  if (!data || !waiting) return null;
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (waiting.scheduled) {
    const at = parts(waiting.scheduled.at, zone);
    return <Callout tone="info">{t.noticeScheduled(at.day, at.time)}</Callout>;
  }
  if (data.status === "frozen" && data.freeze)
    return <Callout tone="warning">{t.noticeFrozen(waiting.count, data.freeze.reason)}</Callout>;
  if (data.next_opening && !data.open) {
    const at = parts(data.next_opening, data.timezone);
    return <Callout tone="warning">{t.noticeWaiting(waiting.count, at.day, at.time)}</Callout>;
  }
  if (!data.open) return <Callout tone="warning">{t.noticeNoOpening(waiting.count)}</Callout>;
  return null;
}
