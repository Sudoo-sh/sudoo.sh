// The "Backup schedule" card of a project's and a branch's Settings tab (GET/PUT /projects/<id>/backup-schedule and
// /projects/<id>/branches/<branch>/backup-schedule, web/v1/backup_schedule.py): daily or every N hours, more often
// only than the level above. Also the one sentence an instance's Backups tab shows about its automatic backups.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { api, errorText } from "@/api/client";
import type {
  BackupSchedule,
  BackupScheduleSettings,
  BackupScheduleValue,
  ProjectBranch,
  ProjectDetail,
} from "@/api/types";
import { Button, Callout, Skeleton } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { useT } from "@/i18n";
import words from "@/i18n/backup-schedule";
import { scheduleParts, schedulePermitted, SCHEDULES } from "@/lib/backup-schedule";
import { ago } from "@/lib/format";
import { pathParts } from "@/lib/path-part";

const INHERIT = "inherit";
const pathOf = (project: string, branch?: string) =>
  `/projects/${encodeURIComponent(project)}` + (branch ? `/branches/${pathParts(branch)}` : "") + "/backup-schedule";
const keyOf = (project: string, branch?: string) => ["project", project, "backup-schedule", branch ?? ""] as const;

export function ProjectBackupSchedule({ project }: { project: ProjectDetail }) {
  return <ScheduleCard project={project.id} alone={!project.repository} />;
}

export function BranchBackupSchedule({ project, branch }: { project: ProjectDetail; branch: ProjectBranch }) {
  return <ScheduleCard project={project.id} branch={branch.name} />;
}

/** `alone`: a project without a repository, so without branches. */
function ScheduleCard({ project, branch, alone }: { project: string; branch?: string; alone?: boolean }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const key = keyOf(project, branch);
  const { data, isPending, error } = useQuery({
    queryKey: key,
    queryFn: () => api.get<BackupScheduleSettings>(pathOf(project, branch)),
    staleTime: 30_000,
  });
  const [choice, setChoice] = useState<string>(INHERIT);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (data) setChoice(data.own ?? INHERIT);
  }, [data]);
  const save = useMutation({
    mutationFn: (schedule: BackupScheduleValue | null) =>
      api.put<BackupScheduleSettings>(pathOf(project, branch), { schedule }),
    onSuccess: (answer) => {
      client.setQueryData(key, answer);
      if (!branch) void client.invalidateQueries({ queryKey: ["project", project, "backup-schedule"] });
      setSaved(true);
      setTimeout(() => setSaved(false), 1600);
    },
    onError: (failure) => toast("error", t.notSaved, errorText(failure)),
  });
  if (isPending) return <Skeleton height={180} />;
  if (error || !data) return <Callout tone="danger">{errorText(error)}</Callout>;

  const label = (value: string) => t.values[value] ?? value;
  const level = branch ? "branch" : "project";
  const effective = branch ? (data.effective as { value: BackupScheduleValue; source: string }) : null;
  const source = effective
    ? effective.source === level
      ? t.sources.branch
      : effective.source === "project"
        ? t.sources.fromProject
        : t.sources.fromServer
    : data.own
      ? t.sources.project
      : t.sources.fromServer;
  const inherited = effective && effective.source !== level ? effective.value : data.floor;
  const changed = choice !== (data.own ?? INHERIT);

  return (
    <section className="card bo" aria-labelledby={`${id}-title`}>
      <div className="card-head">
        <h2 id={`${id}-title`}>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{branch ? t.branchText : alone ? t.aloneText : t.projectText}</p>
        {!data.can_change && <Callout tone="info">{t.readOnly}</Callout>}
        <div className="bo-field">
          <div className="bo-field-head">
            <h4>
              <label htmlFor={`${id}-schedule`}>{t.title}</label>
            </h4>
            <span
              className="bo-origin"
              data-origin={source === t.sources.branch || source === t.sources.project ? level : undefined}
            >
              {source}
            </span>
          </div>
          <SelectBox id={`${id}-schedule`} value={choice} onValueChange={setChoice} disabled={!data.can_change}>
            <option value={INHERIT}>{t.inherit(label(inherited))}</option>
            {SCHEDULES.map((value) => (
              <option key={value} value={value} disabled={!schedulePermitted(value, data.floor)}>
                {schedulePermitted(value, data.floor) ? label(value) : `${label(value)} (${t.lessOften})`}
              </option>
            ))}
          </SelectBox>
          <p className="xsmall faint">
            {t.server(label(data.server.production), label(data.server.staging), label(data.server.development))}{" "}
            {t.dailyStays}
          </p>
          {data.ignored?.includes(level) && <Callout tone="warning">{t.ignored}</Callout>}
        </div>
        <div className="row-wrap" style={{ gap: 12 }}>
          {data.changed_by && data.changed_at && (
            <span className="xsmall faint">{t.changed(data.changed_by, ago(data.changed_at))}</span>
          )}
          <span className="spacer" />
          <span className="bo-saved" data-shown={saved || undefined} aria-live="polite">
            {saved ? t.saved : ""}
          </span>
          <Button
            variant="primary"
            disabled={!data.can_change || !changed}
            loading={save.isPending}
            onClick={() => save.mutate(choice === INHERIT ? null : (choice as BackupScheduleValue))}
          >
            {t.save}
          </Button>
        </div>
      </div>
    </section>
  );
}

/** The one sentence about an instance's automatic backups (its Backups tab). */
export function ScheduleSentence({ schedule }: { schedule: BackupSchedule }) {
  const t = useT(words);
  const parts = scheduleParts(schedule);
  const text =
    parts.kind === "off"
      ? t.sentenceOff
      : parts.kind === "daily"
        ? t.sentenceDaily(parts.time, parts.zone, parts.always)
        : t.sentenceHours(parts.hours, parts.time, parts.zone, parts.keep);
  const from = parts.kind === "off" || !parts.from ? "" : ` ${t.sentenceFrom[parts.from] ?? ""}`;
  return (
    <p className="small muted row" style={{ gap: 6 }} data-testid="backup-schedule">
      <CalendarClock size={14} aria-hidden="true" />
      <span>
        {text}
        {from}
      </span>
    </p>
  );
}
