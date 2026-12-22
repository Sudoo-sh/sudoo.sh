// Code checks (checks/, web/v1/checks.py): the badge of a branch and of a build (CodeChecksBadge, CodeChecksMark),
// the results of a build's checks on its card (CodeChecksLine: each check with its result, time, summary and output),
// and the Checks card of a project's Settings tab (ProjectCodeChecks: each check on or off for the whole project and
// for each stage, with the server's lock, and the project's own custom checks). They only report: no warning here
// ever stops a build, a promotion or a deployment.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, CircleDashed, Lock, LoaderCircle, Plus, ScanSearch, Trash2 } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { AskAi } from "./AskAi";
import { api, errorText } from "@/api/client";
import type {
  Build,
  BuildCodeChecks,
  CheckSwitch,
  CodeCheckResult,
  CodeChecksSummary,
  ProjectCodeChecks,
  ProjectCodeChecksChange,
  ProjectDetail,
  Stage,
} from "@/api/types";
import { Button, Callout, Skeleton, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/checks";
import { ago } from "@/lib/format";

const STAGES: Stage[] = ["development", "staging", "production"];
const INHERIT = "inherit";
const TONE = {
  pass: "positive",
  warning: "caution",
  unavailable: "negative",
  running: undefined,
  replaced: undefined,
} as const;

const projectPath = (project: string) => `/projects/${encodeURIComponent(project)}/checks`;
export const codeChecksKey = (project: string) => ["project", project, "code-checks"] as const;

function SummaryIcon({ status }: { status: CodeChecksSummary["status"] }) {
  if (status === "running") return <LoaderCircle className="spin" aria-hidden />;
  if (status === "pass") return <CircleCheck aria-hidden />;
  if (status === "warning") return <CircleAlert aria-hidden />;
  return <CircleDashed aria-hidden />;
}

function useLabel() {
  const t = useT(words).badge;
  return (summary: CodeChecksSummary) =>
    summary.status === "warning" ? t.warning(summary.warnings) : t[summary.status];
}

/** The badge of the code checks of a build or of a branch's newest build; nothing when none ran. */
export function CodeChecksBadge({ summary }: { summary: CodeChecksSummary | null | undefined }) {
  const label = useLabel();
  if (!summary) return null;
  return (
    <Tag tone={TONE[summary.status]} icon={<SummaryIcon status={summary.status} />}>
      {label(summary)}
    </Tag>
  );
}

/** A small mark for the branch list's rows: an icon, its words for the hover and screen readers. */
export function CodeChecksMark({ summary }: { summary: CodeChecksSummary | null | undefined }) {
  const label = useLabel();
  if (!summary) return null;
  return (
    <span
      className={`cc-mark ${summary.status}`}
      tabIndex={0}
      role="note"
      title={label(summary)}
      aria-label={label(summary)}
    >
      <SummaryIcon status={summary.status} />
    </span>
  );
}

/** The code checks on a build's card: a line with the counts, and the results of each check when opened. */
export function CodeChecksLine({ project, build }: { project: string; build: Build }) {
  const t = useT(words);
  const [open, setOpen] = useState(false);
  const summary = build.checks;
  const query = useQuery({
    queryKey: ["project", project, "builds", build.id, "checks", summary?.status],
    queryFn: () =>
      api.get<BuildCodeChecks>(
        `/projects/${encodeURIComponent(project)}/builds/${encodeURIComponent(build.id)}/checks`,
      ),
    enabled: open,
    staleTime: 30_000,
  });
  if (!summary) return null;
  return (
    <div className={`cc-line ${summary.status}`}>
      <p className="cc-line-head">
        <ScanSearch aria-hidden />
        <span>{t.line.title}</span>
        <CodeChecksBadge summary={summary} />
        {summary.total > 0 && <span className="faint xsmall">{t.line.counts(summary.passed, summary.total)}</span>}
        <span className="spacer" />
        <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? t.line.hide : t.line.show}
        </Button>
      </p>
      {open &&
        (query.isPending ? (
          <p className="xsmall faint">{t.line.loading}</p>
        ) : query.error || !query.data ? (
          <Callout tone="danger">{errorText(query.error)}</Callout>
        ) : query.data.results.length === 0 ? (
          <p className="xsmall faint">{t.line.none}</p>
        ) : (
          <ul className="cc-results">
            {query.data.results.map((result) => (
              <CheckResult key={result.id} result={result} project={project} build={build.id} />
            ))}
          </ul>
        ))}
    </div>
  );
}

const FAILED_CHECK = ["warning", "timed_out", "unavailable"];

function CheckResult({ result, project, build }: { result: CodeCheckResult; project: string; build: string }) {
  const t = useT(words);
  const name = result.kind === "builtin" ? (t.names[result.id] ?? result.name) : result.name;
  return (
    <li className={`cc-result ${result.status}`}>
      <div className="cc-result-head">
        <span className="cc-result-name">
          <bdi>{name}</bdi>
        </span>
        <span className={`cc-status ${result.status}`}>{t.status[result.status] ?? result.status}</span>
        {result.seconds != null && <span className="faint xsmall">{t.line.seconds(result.seconds)}</span>}
      </div>
      {result.summary && result.status !== "replaced" && (
        <p className="xsmall cc-summary" dir="auto">
          {result.summary}
        </p>
      )}
      {result.output ? (
        <details className="cc-output">
          <summary className="xsmall">{t.line.output}</summary>
          <pre dir="ltr">{result.output}</pre>
          {result.cut && <p className="xsmall faint">{t.line.cut}</p>}
        </details>
      ) : (
        result.status !== "queued" &&
        result.status !== "running" &&
        result.status !== "not_run" &&
        result.summary === "" && <p className="xsmall faint">{t.line.noOutput}</p>
      )}
      {FAILED_CHECK.includes(result.status) && (
        <AskAi project={project} kind="check" target={`${build}.${result.id}`} />
      )}
    </li>
  );
}

// ---------------------------------------------------------------- the project's Checks card

type Draft = { own: Record<string, string>; stages: Record<Stage, Record<string, string>> };

function draftOf(data: ProjectCodeChecks): Draft {
  const own: Record<string, string> = {};
  const stages = { development: {}, staging: {}, production: {} } as Draft["stages"];
  for (const check of data.checks) {
    own[check.id] = check.own ?? INHERIT;
    for (const stage of STAGES) stages[stage][check.id] = check.stages[stage].own ?? INHERIT;
  }
  return { own, stages };
}

const asSwitch = (value: string | undefined): CheckSwitch | null => (value === "on" || value === "off" ? value : null);

export function ProjectCodeChecks({ project }: { project: ProjectDetail }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const key = codeChecksKey(project.id);
  const { data, isPending, error } = useQuery({
    queryKey: key,
    queryFn: () => api.get<ProjectCodeChecks>(projectPath(project.id)),
    staleTime: 30_000,
  });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [custom, setCustom] = useState<{ name: string; command: string; minutes: string }[]>([]);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!data) return;
    setDraft(draftOf(data));
    setCustom(data.custom.map((c) => ({ name: c.name, command: c.command, minutes: String(c.minutes) })));
  }, [data]);
  const save = useMutation({
    mutationFn: (body: ProjectCodeChecksChange) => api.put<ProjectCodeChecks>(projectPath(project.id), body),
    onSuccess: (answer) => {
      client.setQueryData(key, answer);
      setSaved(true);
      setTimeout(() => setSaved(false), 1600);
    },
    onError: (failure) => toast("error", t.card.notSaved, errorText(failure)),
  });
  if (isPending || (data && !draft)) return <Skeleton height={260} />;
  if (error || !data || !draft) return <Callout tone="danger">{errorText(error)}</Callout>;

  const before = draftOf(data);
  const body: ProjectCodeChecksChange = {};
  const own = Object.fromEntries(
    Object.entries(draft.own)
      .filter(([check, value]) => value !== before.own[check])
      .map(([check, value]) => [check, asSwitch(value)]),
  );
  if (Object.keys(own).length) body.own = own;
  for (const stage of STAGES) {
    const changed = Object.entries(draft.stages[stage]).filter(
      ([check, value]) => value !== before.stages[stage][check],
    );
    if (changed.length)
      body.stages = { ...body.stages, [stage]: Object.fromEntries(changed.map(([c, v]) => [c, asSwitch(v)])) };
  }
  const customNow = custom.map((c) => ({
    name: c.name.trim(),
    command: c.command.trim(),
    minutes: Number(c.minutes) || 1,
  }));
  if (JSON.stringify(customNow) !== JSON.stringify(data.custom)) body.custom = customNow;
  const changed = Object.keys(body).length > 0;
  const word = (value: CheckSwitch) => (value === "on" ? t.card.on : t.card.off_);
  const serverIn = (check: ProjectCodeChecks["checks"][number], stage: Stage): CheckSwitch =>
    data.enabled &&
    data.server.stages.includes(stage) &&
    (check.kind === "custom" || data.server.default.includes(check.id))
      ? "on"
      : "off";
  const nameOf = (check: ProjectCodeChecks["checks"][number]) =>
    check.kind === "builtin" ? (t.names[check.id] ?? check.name) : check.name;

  return (
    <section className="card bo" aria-labelledby={`${id}-title`}>
      <div className="card-head">
        <h2 id={`${id}-title`}>{t.card.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.card.text}</p>
        {!data.enabled && <Callout tone="info">{t.card.off}</Callout>}
        {!data.can_change && (
          <Callout tone="info">{data.server.for_maintainers ? t.card.readOnlyMaintainers : t.card.readOnly}</Callout>
        )}
        <div className="cc-table-wrap">
          <table className="cc-table">
            <thead>
              <tr>
                <th scope="col">{t.card.check}</th>
                <th scope="col">{t.card.project}</th>
                {STAGES.map((stage) => (
                  <th scope="col" key={stage}>
                    {t.card.stages[stage]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.checks.map((check) => (
                <tr key={check.id}>
                  <th scope="row">
                    <span className="cc-check-name">
                      <bdi>{nameOf(check)}</bdi>
                      {check.locked && (
                        <span title={t.card.locked} aria-label={t.card.locked} role="img">
                          <Lock size={12} aria-hidden />
                        </span>
                      )}
                    </span>
                    <span className="xsmall faint">
                      {check.kind === "builtin"
                        ? t.hints[check.id]
                        : check.level === "project"
                          ? t.card.projectCustom
                          : t.card.custom}
                    </span>
                  </th>
                  <td>
                    <SwitchChoice
                      value={draft.own[check.id] ?? INHERIT}
                      inherited={word(check.server)}
                      locked={check.locked}
                      disabled={!data.can_change}
                      label={`${nameOf(check)}, ${t.card.project}`}
                      onChange={(value) => setDraft({ ...draft, own: { ...draft.own, [check.id]: value } })}
                    />
                  </td>
                  {STAGES.map((stage) => (
                    <td key={stage}>
                      <SwitchChoice
                        value={draft.stages[stage][check.id] ?? INHERIT}
                        inherited={word(
                          check.stages[stage].source === "stage"
                            ? (check.own ?? serverIn(check, stage))
                            : check.stages[stage].value,
                        )}
                        locked={check.locked}
                        disabled={!data.can_change}
                        label={`${nameOf(check)}, ${t.card.stages[stage]}`}
                        onChange={(value) =>
                          setDraft({
                            ...draft,
                            stages: { ...draft.stages, [stage]: { ...draft.stages[stage], [check.id]: value } },
                          })
                        }
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="bo-field">
          <div className="bo-field-head">
            <h4>{t.card.customTitle}</h4>
          </div>
          <p className="xsmall faint">{t.card.customText}</p>
          {custom.map((item, index) => (
            <div className="cc-custom row-wrap" key={index}>
              <Input
                aria-label={t.card.name}
                placeholder={t.card.name}
                maxLength={60}
                value={item.name}
                disabled={!data.can_change}
                onChange={(e) => setCustom(custom.map((c, i) => (i === index ? { ...c, name: e.target.value } : c)))}
              />
              <Input
                aria-label={t.card.command}
                placeholder={t.card.command}
                dir="ltr"
                spellCheck={false}
                maxLength={2000}
                className="cc-command"
                value={item.command}
                disabled={!data.can_change}
                onChange={(e) => setCustom(custom.map((c, i) => (i === index ? { ...c, command: e.target.value } : c)))}
              />
              <Input
                aria-label={t.card.minutes}
                type="number"
                min={1}
                className="cc-minutes"
                value={item.minutes}
                disabled={!data.can_change}
                onChange={(e) => setCustom(custom.map((c, i) => (i === index ? { ...c, minutes: e.target.value } : c)))}
              />
              <Button
                variant="ghost"
                size="sm"
                icon={<Trash2 />}
                aria-label={t.card.remove(item.name || t.card.custom)}
                disabled={!data.can_change}
                onClick={() => setCustom(custom.filter((_, i) => i !== index))}
              />
            </div>
          ))}
          {data.can_change && custom.length < 20 && (
            <div>
              <Button
                size="sm"
                icon={<Plus />}
                onClick={() => setCustom([...custom, { name: "", command: "", minutes: "5" }])}
              >
                {t.card.add}
              </Button>
            </div>
          )}
        </div>

        <div className="row-wrap" style={{ gap: 12 }}>
          {data.changed_by && data.changed_at && (
            <span className="xsmall faint">{t.card.changed(data.changed_by, ago(data.changed_at))}</span>
          )}
          <span className="spacer" />
          <span className="bo-saved" data-shown={saved || undefined} aria-live="polite">
            {saved ? t.card.saved : ""}
          </span>
          <Button
            variant="primary"
            disabled={!data.can_change || !changed}
            loading={save.isPending}
            onClick={() => save.mutate(body)}
          >
            {t.card.save}
          </Button>
        </div>
      </div>
    </section>
  );
}

function SwitchChoice({
  value,
  inherited,
  locked,
  disabled,
  label,
  onChange,
}: {
  value: string;
  inherited: string;
  locked: boolean;
  disabled: boolean;
  label: string;
  onChange: (value: string) => void;
}) {
  const t = useT(words).card;
  return (
    <SelectBox value={value} onValueChange={onChange} size="sm" disabled={disabled} aria-label={label}>
      <option value={INHERIT}>{t.inherit(inherited)}</option>
      <option value="on">{t.on}</option>
      {!locked && <option value="off">{t.off_}</option>}
    </SelectBox>
  );
}
