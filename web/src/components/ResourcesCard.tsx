import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Gauge } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, errorText } from "@/api/client";
import { keys, useCall, useInstanceResources } from "@/api/queries";
import {
  RESOURCE_KNOBS,
  type Instance,
  type InstanceResources,
  type Job,
  type ResourceKnob,
  type ResourceLimits,
  type ResourcePlan,
  type RightSize,
} from "@/api/types";
import { useCan } from "@/components/Shell";
import { Button, Callout, Skeleton } from "@/components/app/basics";
import { Input } from "@/components/ui/input";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { bytes, count, day, duration, number, percent } from "@/lib/format";
import { memoryBytes, memoryText } from "@/lib/memory";
import { pathPart } from "@/lib/path-part";
import { StorageBar } from "@/components/ProjectResources";

const GROUPS: { id: "odoo" | "containers"; knobs: ResourceKnob[] }[] = [
  {
    id: "odoo",
    knobs: [
      "odoo_workers",
      "odoo_cron_threads",
      "odoo_limit_request",
      "odoo_limit_memory_soft_mb",
      "odoo_limit_memory_hard_mb",
      "odoo_limit_time_cpu",
      "odoo_limit_time_real",
      "odoo_limit_time_real_cron",
    ],
  },
  {
    id: "containers",
    knobs: ["odoo_memory_limit", "odoo_cpu_limit", "db_memory_limit", "db_cpu_limit", "db_max_connections"],
  },
];
const MEMORY = new Set<ResourceKnob>(["odoo_memory_limit", "db_memory_limit"]);
const CORES = new Set<ResourceKnob>(["odoo_cpu_limit", "db_cpu_limit"]);

type Preview = { plan: ResourcePlan; limits: ResourceLimits; warnings: InstanceResources["warnings"] };
const limitsOf = (draft: Record<ResourceKnob, string>) =>
  Object.fromEntries(RESOURCE_KNOBS.map((k) => [k, draft[k].trim() === "" ? null : draft[k].trim()]));

/** The Resources section of an instance's Settings tab: its priority under load, what it uses now against its limits,
 *  and its own limits (administrators change them; an empty field follows the stage's default). */
export function ResourcesCard({ instance }: { instance: Instance }) {
  const { data } = useInstanceResources(instance.name);
  return data ? <Resources instance={instance} data={data} /> : <Skeleton height={320} />;
}

function Resources({ instance, data }: { instance: Instance; data: InstanceResources }) {
  const all = useT(words);
  const t = all.resources;
  const c = useT(common);
  const can = useCan();
  const toast = useToast();
  const editable = can("instances.resources");
  const initial = useMemo(
    () =>
      Object.fromEntries(RESOURCE_KNOBS.map((k) => [k, data.own[k] == null ? "" : String(data.own[k])])) as Record<
        ResourceKnob,
        string
      >,
    [data.own],
  );
  const [draft, setDraft] = useState(initial);
  useEffect(() => setDraft(initial), [initial]);
  const [asking, setAsking] = useState(false);
  // the advice the open question was filled from: kept as it was then, so what it lists is what is sent
  const [advised, setAdvised] = useState<RightSize["advice"] | null>(null);
  const dirty = RESOURCE_KNOBS.some((k) => draft[k] !== initial[k]);
  const production = data.stage === "production";
  const apply = useCall(
    (body: Record<string, unknown>) => api.put<Job>(`/instances/${pathPart(instance.name)}/resources`, body),
    [keys.resources(instance.name), keys.instance(instance.name), keys.jobs(instance.name)],
  );

  const shown = (knob: ResourceKnob, value: number | string): string => {
    const zero = value === 0 || value === "0" || value === "";
    if (zero) {
      if (knob === "odoo_workers") return t.threaded;
      const odoo = data.odoo_defaults[knob];
      if (odoo != null) return t.odooDefault(shown(knob, odoo));
      return t.noLimit;
    }
    if (knob.endsWith("_mb")) return `${number(Number(value))} MB`;
    if (knob.startsWith("odoo_limit_time")) return `${number(Number(value))} s`;
    if (knob === "db_max_connections") return number(Number(value));
    if (CORES.has(knob)) return number(Number(value), 2);
    if (MEMORY.has(knob)) return bytes(memoryBytes(value));
    return number(Number(value));
  };

  // checked as it is typed, as a project's values are: the server's own checks, asked a moment after the last
  // keystroke; what is plainly wrong (workers above the maximum, memory that does not read) is said at once
  const [asked, setAsked] = useState(() => limitsOf(draft));
  useEffect(() => {
    const timer = window.setTimeout(() => setAsked(limitsOf(draft)), 350);
    return () => window.clearTimeout(timer);
  }, [draft]);
  const preview = useQuery({
    queryKey: ["instance-resources-preview", instance.name, asked],
    queryFn: () =>
      api.put<Preview>(`/instances/${pathPart(instance.name)}/resources`, { limits: asked, preview: true }),
    enabled: editable && dirty,
    placeholderData: keepPreviousData,
    retry: false,
  });
  const most = Number(data.maxima?.odoo_workers ?? 0);
  const typed = (knob: ResourceKnob): string | null => {
    const value = draft[knob].trim();
    if (value === "") return null;
    if (knob === "odoo_workers" && /^\d+$/.test(value) && most && Number(value) > most)
      return t.tooManyWorkers(number(most));
    if (MEMORY.has(knob) && memoryText(value) == null) return t.badMemory;
    return null;
  };
  const problems = Object.fromEntries(
    RESOURCE_KNOBS.map((k) => [k, typed(k)]).filter((entry) => entry[1] != null),
  ) as Partial<Record<ResourceKnob, string>>;
  const previewError = dirty && preview.error ? errorText(preview.error) : null;
  // the server names the field first ("odoo_workers: at most 8"): shown under that field
  const named = previewError ? /^([a-z_]+): (.*)$/s.exec(previewError) : null;
  const errorField =
    named && (RESOURCE_KNOBS as readonly string[]).includes(named[1]!) ? (named[1] as ResourceKnob) : null;
  const fieldError = (knob: ResourceKnob) => problems[knob] ?? (errorField === knob ? named![2]! : null);
  const generalError = previewError && !errorField ? previewError : null;
  const refusal = dirty && preview.data && !preview.error ? preview.data.plan.refusal : null;
  const blocked = Object.keys(problems).length > 0 || Boolean(previewError) || Boolean(refusal);
  const shownWarnings = dirty && preview.data && !preview.error ? preview.data.warnings : data.warnings;

  const run = () =>
    apply.mutate(
      {
        limits: limitsOf(draft),
        ...(production ? { confirm_production: true } : {}),
      },
      {
        onSuccess: () => {
          toast("success", t.started, t.startedText);
          setAsking(false);
          setAdvised(null);
        },
        onError: (error) => {
          // a refused change closes the question: the reason is said, and the form keeps the values to correct
          setAsking(false);
          setAdvised(null);
          toast("error", t.notApplied, errorText(error));
        },
      },
    );

  const memoryLimit = memoryBytes(data.limits.odoo_memory_limit);
  const warning = (w: InstanceResources["warnings"][number]): string => {
    const v = w.values;
    switch (w.code) {
      case "reserved_over_total":
        return t.warnings.reserved_over_total(bytes(v.reserved_bytes), bytes(v.total_bytes));
      case "reserved_over_usable":
        return t.warnings.reserved_over_usable(bytes(v.reserved_bytes), bytes(v.usable_bytes));
      case "workers_memory":
        return t.warnings.workers_memory(number(v.workers), number(v.cron), bytes(v.limit_bytes));
      case "limit_over_total":
        return t.warnings.limit_over_total(bytes(v.limit_bytes), bytes(v.total_bytes));
      case "time_cpu_over_real":
        return t.warnings.time_cpu_over_real;
      case "workers_over_cores":
        return t.warnings.workers_over_cores(number(v.workers), number(v.cores), number(v.suggested));
      default:
        return w.text;
    }
  };
  const suggestion = data.suggestion;
  // the values are shown only when applying them would warn about nothing
  const suggested = suggestion?.suggestion && !suggestion.warnings?.length ? suggestion.suggestion : null;
  const copy = () => {
    if (!suggested) return;
    // only the form's draft changes: nothing is sent, applied or restarted until the admin applies it
    setDraft((d) => ({ ...d, ...Object.fromEntries(Object.entries(suggested).map(([k, v]) => [k, String(v)])) }));
    toast("success", t.suggestion.copied, t.suggestion.copiedText);
  };
  const fit = data.right_size;
  const amount = (knob: ResourceKnob, value: number | string) =>
    CORES.has(knob) ? count(Number(value), "core") : bytes(typeof value === "number" ? value : memoryBytes(value));
  // the existing question, with the advised values filled in: nothing is sent before the person confirms it
  const review = () => {
    if (!fit) return;
    setDraft({ ...initial, ...Object.fromEntries(fit.advice.map((a) => [a.knob, String(a.value)])) });
    setAdvised(fit.advice);
    setAsking(true);
  };
  const closeQuestion = () => {
    setAsking(false);
    if (advised) setDraft(initial);
    setAdvised(null);
  };
  const sizes = data.sizes ?? [];
  // the size whose cores and memory the form holds, or null: Custom
  const current =
    sizes.find(
      (s) =>
        Number(draft.odoo_cpu_limit) === s.cpu &&
        draft.odoo_memory_limit !== "" &&
        memoryBytes(draft.odoo_memory_limit) === memoryBytes(s.memory),
    )?.name ?? null;
  const left =
    data.server.usable_bytes != null ? Math.max(0, data.server.usable_bytes - data.server.reserved_bytes) : null;
  const reservation = (value: string) => (memoryBytes(value) ? bytes(memoryBytes(value)) : t.none);

  return (
    <section className="card resources-card">
      <div className="card-head">
        <Gauge />
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        <div className="resources-priority">
          <div className="stack-sm">
            <div className="small muted">{t.priority}</div>
            <b className={`resources-rank rank-${data.priority.rank}`}>{t.rank[data.stage]}</b>
            <p className="small muted">
              {t.rankText[data.stage]} {t.onlyUnderLoad}
            </p>
          </div>
          <dl className="dl small">
            <dt>{t.cpuWeight}</dt>
            <dd className="tabular">{number(data.priority.cpu_weight)}</dd>
            <dt>{t.reservation}</dt>
            <dd>
              {t.reservationValue(
                reservation(data.priority.memory_reservation),
                reservation(data.priority.db_memory_reservation),
              )}
            </dd>
            <dt>{t.oomScore}</dt>
            <dd className="tabular" dir="ltr">
              {number(data.priority.oom_score_adj)}
            </dd>
          </dl>
        </div>
        {instance.usage && (
          <div className="resources-usage">
            <div>
              <div className="small muted">
                {t.usage}: {t.processor}
              </div>
              <div className="tabular">{t.ofServer(percent(instance.usage?.cpu_percent, 1))}</div>
            </div>
            <div>
              <div className="small muted">
                {t.usage}: {t.memory}
              </div>
              <div className="tabular">
                {t.used(bytes(instance.usage?.memory_bytes), memoryLimit ? bytes(memoryLimit) : t.noLimit)}
              </div>
            </div>
          </div>
        )}
        {data.storage && <StorageBar use={data.storage} label={t.storage} />}
        {data.unlimited && <p className="small muted">{t.unlimited}</p>}
        {data.pending && <Callout tone="info">{t.pending}</Callout>}
        {shownWarnings.length > 0 && (
          <Callout tone="warning">
            <ul className="resources-warnings">
              {shownWarnings.map((w) => (
                <li key={w.code}>{warning(w)}</li>
              ))}
            </ul>
          </Callout>
        )}
      </div>
      {fit && <RightSizeAdvice fit={fit} editable={editable} dirty={dirty} amount={amount} onReview={review} />}
      {suggestion && (
        <div role="group" aria-label={t.suggestion.title} className="resources-suggestion">
          <div className="card-head resources-limits-head">
            <div className="spacer">
              <h2>{t.suggestion.title}</h2>
              <div className="sub">{t.suggestion.text}</div>
            </div>
          </div>
          <div className="card-body stack">
            {suggested ? (
              <>
                <table className="table small">
                  <thead>
                    <tr>
                      <th>
                        <span className="sr-only">{t.suggestion.setting}</span>
                      </th>
                      <th>{t.suggestion.now}</th>
                      <th>{t.suggestion.suggested}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(Object.keys(suggested) as ResourceKnob[]).map((knob) => (
                      <tr key={knob}>
                        <td>{t.knobs[knob].label}</td>
                        <td className="tabular" dir="ltr">
                          {shown(knob, data.limits[knob])}
                        </td>
                        <td className="tabular" dir="ltr">
                          <b>{shown(knob, suggested[knob] ?? 0)}</b>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="small muted">
                  {t.suggestion.inputs(
                    number(suggestion.inputs.cores),
                    bytes(suggestion.inputs.total_bytes),
                    bytes(suggestion.inputs.reserve_bytes + suggestion.inputs.panel_bytes),
                    bytes(suggestion.inputs.others_reserved_bytes + suggestion.inputs.fixed_bytes),
                    bytes(suggestion.inputs.room_bytes),
                    duration(suggestion.inputs.measurement_age_seconds),
                  )}
                </p>
              </>
            ) : (
              <p className="small muted">{t.suggestion.reasons[suggestion.reason ?? "no_measurement"]}</p>
            )}
          </div>
          {editable && suggested && (
            <div className="card-foot row-wrap">
              <span className="spacer" />
              <Button disabled={apply.isPending} onClick={copy}>
                {t.suggestion.copy}
              </Button>
            </div>
          )}
        </div>
      )}
      {sizes.length > 0 && (
        <div role="group" aria-label={t.sizes.title} className="resources-sizes card-body stack-sm">
          <div className="small muted">{t.sizes.title}</div>
          <div className="row-wrap">
            {sizes.map((size) => (
              <Button
                key={size.name}
                size="sm"
                variant={current === size.name ? "primary" : "default"}
                disabled={!editable || apply.isPending}
                aria-pressed={current === size.name}
                title={t.sizes.label(size.name, number(size.cpu, 2), bytes(memoryBytes(size.memory)))}
                onClick={() =>
                  setDraft((d) => ({ ...d, odoo_cpu_limit: String(size.cpu), odoo_memory_limit: size.memory }))
                }
              >
                {size.name}
              </Button>
            ))}
            <Button
              size="sm"
              variant={current === null ? "primary" : "default"}
              aria-pressed={current === null}
              disabled
            >
              {t.sizes.custom}
            </Button>
          </div>
          <p className="small muted">{t.sizes.text}</p>
          <p className="small muted">
            {left == null ? t.sizes.leftUnknown : t.sizes.left(bytes(left), number(data.server.cores))}
          </p>
        </div>
      )}
      <div className="card-head resources-limits-head">
        <div className="spacer">
          <h2>{t.limits}</h2>
          <div className="sub">{editable ? t.limitsText : t.readOnly}</div>
        </div>
      </div>
      {GROUPS.map((group) => (
        <div key={group.id} role="group" aria-label={t.groups[group.id]}>
          <div className="resources-group small">{t.groups[group.id]}</div>
          {group.knobs.map((knob) => {
            const words = t.knobs[knob];
            const id = `resource-${knob}`;
            const problem = fieldError(knob);
            return (
              <div className="settings-row" key={knob}>
                <div>
                  <label className="name" htmlFor={id}>
                    {words.label}
                  </label>
                  <div className="desc">{words.hint}</div>
                </div>
                <div className="stack-sm">
                  <Input
                    id={id}
                    className="tabular"
                    dir="ltr"
                    inputMode={MEMORY.has(knob) ? "text" : CORES.has(knob) ? "decimal" : "numeric"}
                    disabled={!editable || apply.isPending}
                    placeholder={String((data.inherited ?? data.stage_defaults)[knob] ?? "")}
                    value={draft[knob]}
                    aria-invalid={problem ? true : undefined}
                    aria-describedby={problem ? `${id}-problem` : undefined}
                    onChange={(e) => setDraft((d) => ({ ...d, [knob]: e.target.value }))}
                  />
                  {problem ? (
                    <span id={`${id}-problem`} className="small resources-problem" role="alert">
                      {problem}
                    </span>
                  ) : (
                    <span className="small faint">
                      {draft[knob] === ""
                        ? data.computed?.includes(knob)
                          ? t.computed(shown(knob, data.limits[knob]))
                          : (instance.source === "plain" ? t.stageDefaultAlone : t.stageDefault)(
                              shown(knob, (data.inherited ?? data.stage_defaults)[knob] ?? 0),
                            )
                        : shown(knob, draft[knob])}
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ))}
      {editable && (refusal || generalError) && (
        <div className="card-body">
          <Callout tone="warning">{refusal ?? generalError}</Callout>
        </div>
      )}
      {editable && (
        <div className="card-foot row-wrap">
          <span className="spacer" />
          <Button variant="ghost" disabled={!dirty || apply.isPending} onClick={() => setDraft(initial)}>
            {t.discard}
          </Button>
          <Button
            variant="primary"
            disabled={(!dirty && !data.pending) || (dirty && blocked)}
            loading={apply.isPending}
            onClick={() => setAsking(true)}
          >
            {t.apply}
          </Button>
        </div>
      )}
      {asking && (
        <Modal
          title={t.applyTitle(instance.name)}
          description={t.applyText}
          onClose={closeQuestion}
          footer={
            <>
              <Button onClick={closeQuestion}>{c.common.cancel}</Button>
              <Button variant={production ? "danger" : "primary"} loading={apply.isPending} onClick={run}>
                {t.apply}
              </Button>
            </>
          }
        >
          {advised ? (
            <ul className="resources-warnings">
              {advised.map((a) => (
                <li key={a.knob}>
                  {t.rightSize.change(t.rightSize.names[a.knob], amount(a.knob, a.limit), amount(a.knob, a.value))}
                </li>
              ))}
            </ul>
          ) : null}
          {production ? <Callout tone="warning">{t.applyProduction}</Callout> : null}
        </Modal>
      )}
    </section>
  );
}

/** Why there is no advice; null where the card says it already (no limit, a restart needed) or there is some. */
function useWhyNone(fit: RightSize | null | undefined): string | null {
  const t = useT(words).resources.rightSize.reasons;
  switch (fit?.reason) {
    case "collecting":
      return t.collecting(day(fit.advice_from), count(fit.needed_days, "day"));
    case "no_change":
    case "no_more":
      return t[fit.reason](count(Math.floor(fit.days), "day"));
    case "sleeps":
    case "not_running":
    case "unfinished_copy":
    case "not_adjustable":
    case "not_measured":
      return t[fit.reason];
    default:
      return null;
  }
}

/** For an instance whose limits are not changed here (ERPNext): says plainly that there is no advice yet, to the
 *  people who would get it. */
export function RightSizeNote({ name }: { name: string }) {
  const t = useT(words).resources.rightSize;
  const none = useWhyNone(useInstanceResources(name).data?.right_size);
  if (!none) return null;
  return (
    <section className="card">
      <div className="card-head">
        <Gauge />
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{none}</div>
        </div>
      </div>
    </section>
  );
}

/** Whether the limits fit what was measured (the server decides: instances/right_size.py), the peak and the period it
 *  comes from, and the way to the change. Says nothing where there is nothing to advise on. */
function RightSizeAdvice({
  fit,
  editable,
  dirty,
  amount,
  onReview,
}: {
  fit: RightSize;
  editable: boolean;
  dirty: boolean;
  amount: (knob: ResourceKnob, value: number | string) => string;
  onReview: () => void;
}) {
  const t = useT(words).resources.rightSize;
  const days = (value: number) => count(Math.floor(value), "day");
  const none = useWhyNone(fit);
  if (!none && !fit.advice.length) return null;
  const directions = new Set(fit.advice.map((a) => a.direction));
  return (
    <div role="group" aria-label={t.title} className="resources-fit">
      <div className="card-head resources-limits-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        {none && <p className="small muted">{none}</p>}
        {fit.advice.map((a) => {
          const say = a.direction === "lower" ? t.lower : CORES.has(a.knob) ? t.raiseCores : t.raise;
          return (
            <Callout key={a.knob} tone={a.direction === "raise" ? "warning" : "info"}>
              {say(
                t.names[a.knob],
                amount(a.knob, a.limit),
                amount(a.knob, a.peak),
                days(fit.days),
                amount(a.knob, a.value),
              )}
            </Callout>
          );
        })}
        {directions.has("lower") && <p className="small muted">{t.basisLower(percent(fit.margin_percent))}</p>}
        {directions.has("raise") && <p className="small muted">{t.basisRaise}</p>}
        {fit.refusal && <Callout tone="warning">{fit.refusal}</Callout>}
      </div>
      {editable && fit.advice.length > 0 && !fit.refusal && (
        <div className="card-foot row-wrap">
          <span className="spacer small muted">{dirty ? t.dirty : null}</span>
          <Button disabled={dirty} onClick={onReview}>
            {t.review}
          </Button>
        </div>
      )}
    </div>
  );
}
