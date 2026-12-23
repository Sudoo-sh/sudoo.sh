// The Overview tab of an instance's page (pages/Instance.tsx): the production note, live usage charts with the
// chosen range and metric, the instance's figures and its latest backups.

import { useHistory, useMetricRanges, useRangeHistory } from "@/api/queries";
import { type Instance } from "@/api/types";
import { LiveChart } from "@/components/charts/LiveChart";
import { StatCard } from "@/components/StatCard";
import { Callout, Segmented } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { useT } from "@/i18n";
import notificationWords from "@/i18n/notifications";
import { oneOf, usePreference } from "@/lib/preferences";
import words from "@/i18n/instance";
import { ago, bytes, dateTime, duration, ms, number, percent } from "@/lib/format";
import { BackupsCard } from "./Backups";
import { MaskingReport } from "@/components/ProjectMasking";
import { MailStatusCard } from "@/components/MailChecks";
import { OwnershipCard, ResponsibilityCard } from "@/components/OwnershipCards";
import { RANGES, rangeChoices, shownRange } from "./chart-ranges";

/** What the production stage changes, shown on a production instance's overview. */
function ProductionNote() {
  const t = useT(words).productionNote;
  return (
    <Callout tone="info">
      <b>{t.title}</b>
      {t.text}
    </Callout>
  );
}

// ---------------------------------------------------------------- overview

const METRICS = {
  cpu_percent: { label: "processor", format: (v: number) => percent(v, 1) },
  memory_percent: { label: "memory", format: (v: number) => percent(v), max: 100 },
  requests_per_minute: { label: "requestsPerMinute", format: (v: number) => number(v) },
  response_ms_p95: { label: "responseP95", format: (v: number) => ms(v) },
} as const;
type Metric = keyof typeof METRICS;
const METRIC_NAMES = Object.keys(METRICS) as Metric[];

export function Overview({
  instance,
  busy,
  act,
}: {
  instance: Instance;
  busy: boolean;
  act: (action: string, title: string, body?: Record<string, unknown>) => void;
}) {
  const { data: history } = useHistory(); // only for who may see figures (enabled inside)
  // the figure and the time range of the chart are kept for the account (lib/preferences.ts)
  const [metric, setMetric] = usePreference<Metric>("instance.chart", "cpu_percent", oneOf(METRIC_NAMES));
  const [chosen, setRange] = usePreference<number>("instance.range", 60, oneOf(RANGES));
  const n = useT(notificationWords).instance;
  // up to an hour from the live figures in memory; longer ranges from those the panel keeps on disk (chart-ranges.ts)
  const choices = rangeChoices(useMetricRanges().data, n.notKept);
  const range = shownRange(chosen, choices);
  const kept = choices.find((c) => c.minutes === range)?.code ?? null;
  const { data: longer } = useRangeHistory(instance.name, kept);
  const series = history?.instances[instance.name];
  // the chart shows the last `range` minutes of the hour the panel keeps
  const from = series ? series.t.findIndex((at) => at >= (series.t[series.t.length - 1] ?? 0) - range * 60) : 0;
  const recent =
    series && from > 0
      ? (Object.fromEntries(
          Object.entries(series).map(([key, values]) => [key, (values as unknown[]).slice(from)]),
        ) as typeof series)
      : series;
  const shown = kept ? longer?.history : recent;
  const u = instance.usage;
  const figure = METRICS[metric];
  const t = useT(words).overview;
  const label = t[figure.label];
  return (
    <div className="stack">
      {instance.stage === "production" && <ProductionNote />}
      {u && (
        <div className="grid-4 stagger">
          <StatCard
            label={t.processor}
            value={u.cpu_percent ?? null}
            unit="%"
            decimals={1}
            detail={t.ofServer}
            trend={{ t: series?.t ?? [], values: series?.cpu_percent ?? [] }}
          />
          <StatCard
            label={t.memory}
            value={u.memory_percent != null ? Math.round(u.memory_percent) : null}
            unit="%"
            detail={t.memoryOf(bytes(u.memory_bytes), bytes(u.memory_limit_bytes))}
            trend={{ t: series?.t ?? [], values: series?.memory_percent ?? [], max: 100 }}
          />
          <StatCard
            label={t.requests}
            value={u.requests_per_minute != null ? Math.round(u.requests_per_minute) : null}
            unit={t.perMinute}
            detail={u.error_rate_percent ? t.errors(percent(u.error_rate_percent, 1)) : t.noErrors}
            trend={{ t: series?.t ?? [], values: series?.requests_per_minute ?? [] }}
          />
          <StatCard
            label={t.responseTime}
            value={u.response_ms_p95 != null ? Math.round(u.response_ms_p95) : null}
            unit="ms"
            detail={t.responseDetail(ms(u.response_ms_avg))}
            trend={{ t: series?.t ?? [], values: series?.response_ms_p95 ?? [] }}
          />
        </div>
      )}

      <div className="overview">
        {u && (
          <section className="card chart-card">
            <div className="chart-head">
              <h2>{label}</h2>
              <span className="spacer" />
              <Segmented<Metric>
                value={metric}
                onChange={setMetric}
                options={[
                  { value: "cpu_percent", label: t.cpu },
                  { value: "memory_percent", label: t.memory },
                  { value: "requests_per_minute", label: t.requests },
                  { value: "response_ms_p95", label: t.response },
                ]}
              />
              <SelectBox
                size="sm"
                className="chart-range"
                aria-label={n.range}
                value={String(range)}
                onValueChange={(value) => setRange(Number(value))}
              >
                {choices.map(({ minutes, available, reason }) => (
                  <option key={minutes} value={String(minutes)} disabled={!available} title={reason ?? undefined}>
                    {minutes === 60
                      ? n.hour
                      : minutes < 60
                        ? n.minutes(minutes)
                        : minutes < 1440 * 2
                          ? n.hours(minutes / 60)
                          : n.days(minutes / 1440)}
                  </option>
                ))}
              </SelectBox>
            </div>
            <div className="chart-body">
              <LiveChart
                t={shown?.t ?? []}
                max={"max" in figure ? figure.max : undefined}
                format={figure.format}
                gaps={kept !== null}
                series={[{ label, values: shown?.[metric] ?? [], color: "--brand", fill: true }]}
              />
            </div>
          </section>
        )}
        <section className="card">
          <div className="card-head">
            <h2>{t.details}</h2>
          </div>
          <div className="card-body">
            <dl className="dl small">
              {instance.managed_name && (
                <>
                  <dt>{t.managedName}</dt>
                  <dd className="truncate">
                    {instance.managed_name.url ? (
                      <a href={instance.managed_name.url} target="_blank" rel="noreferrer" dir="ltr">
                        {instance.managed_name.hostname}
                      </a>
                    ) : (
                      <>
                        <bdi dir="ltr" className="mono">
                          {instance.managed_name.hostname}
                        </bdi>{" "}
                        <span className="faint">{t.managedPending}</span>
                      </>
                    )}
                  </dd>
                </>
              )}
              {instance.odoo ? (
                <>
                  <dt>{t.database}</dt>
                  <dd className="mono" dir="ltr">
                    {instance.odoo.database}
                  </dd>
                  <dt>{t.repository}</dt>
                  <dd className="truncate">
                    {instance.git.repository ? (
                      <a href={instance.git.repository} target="_blank" rel="noreferrer" dir="ltr">
                        {instance.git.repository.replace(/^https:\/\/github\.com\//, "")}
                      </a>
                    ) : (
                      <span className="faint">{instance.source === "plain" ? t.nonePlain : t.none}</span>
                    )}
                  </dd>
                </>
              ) : (
                <>
                  <dt>{t.apps}</dt>
                  <dd>
                    {(instance.apps ?? []).map((app) => (
                      <div key={app.name} className="truncate" dir="ltr">
                        <a href={app.url} target="_blank" rel="noreferrer">
                          {app.name}
                        </a>{" "}
                        <span className="mono xsmall muted">
                          {app.ref} · {app.commit.slice(0, 7)}
                        </span>
                      </div>
                    ))}
                  </dd>
                </>
              )}
              {u && (
                <>
                  <dt>{t.runningFor}</dt>
                  <dd>{duration(u.uptime_seconds)}</dd>
                  <dt>{t.disk}</dt>
                  <dd>
                    {instance.disk
                      ? t.diskSplit(bytes(instance.disk.database_bytes), bytes(instance.disk.files_bytes))
                      : bytes(u.disk_bytes)}
                  </dd>
                </>
              )}
              <dt>{t.lastVisit}</dt>
              <dd>{ago(instance.last_visit_at)}</dd>
              <dt>{t.pauses}</dt>
              <dd>
                {instance.pauses_at
                  ? t.pausesAt(ago(instance.pauses_at))
                  : instance.settings.auto_pause
                    ? t.whenIdle
                    : t.never}
              </dd>
              <dt>{t.created}</dt>
              <dd>
                {dateTime(instance.created_at)}
                {instance.created_by ? t.createdBy(instance.created_by) : ""}
              </dd>
              <dt>{t.deleted}</dt>
              <dd>{instance.expires_at ? t.deletedAt(dateTime(instance.expires_at)) : t.keptByHand}</dd>
            </dl>
          </div>
        </section>
        {instance.odoo && instance.stage !== "production" && <MaskingReport instance={instance.name} />}
      </div>
      <div className="grid-2">
        <ResponsibilityCard instance={instance} />
        {instance.odoo && instance.stage === "production" ? (
          <MailStatusCard instance={instance} />
        ) : (
          <OwnershipCard instance={instance} />
        )}
      </div>
      <BackupsCard instance={instance} busy={busy} act={act} />
    </div>
  );
}
