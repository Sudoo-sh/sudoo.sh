// The Updates page (src/sudoo/web/v1/updates.py): this panel's version, the latest release, and planning the update.
// Super admins only (updates.manage). The update itself runs as maintenance and shows on the Maintenance page.

import { ArrowUpCircle, Check, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { errorText } from "@/api/client";
import { useCheckUpdates, usePlanUpdate, useUpdates, type UpdateMode } from "@/api/updates";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Page, PageHead } from "@/components/Shell";
import { Input } from "@/components/ui/input";
import { useLocale, useT } from "@/i18n";
import maintenanceWords from "@/i18n/maintenance";
import words from "@/i18n/updates";
import { dateTime, weekdays } from "@/lib/format";

const MODES: UpdateMode[] = ["now", "window", "at"];

export function UpdatesPage() {
  const t = useT(words);
  const status = useT(maintenanceWords).status;
  const locale = useLocale();
  const toast = useToast();
  const { data, isPending, error, refetch } = useUpdates();
  const check = useCheckUpdates();
  const plan = usePlanUpdate();
  const [mode, setMode] = useState<UpdateMode>("window");
  const [start, setStart] = useState("");

  let body;
  if (isPending) body = <Skeleton height={180} />;
  else if (error && !data)
    body = (
      <div className="card">
        <LoadFailed error={error} onRetry={refetch} />
      </div>
    );
  else {
    const latest = data.latest;
    const off = data.rules.release_source === "off";
    const major = latest?.class === "major";
    body = (
      <div className="stack">
        <section className="card pad updates-card" aria-labelledby="updates-versions">
          <div className="row-wrap">
            <h2 id="updates-versions" className="spacer">
              {t.versions}
            </h2>
            <Button
              size="sm"
              icon={<RefreshCw />}
              loading={check.isPending}
              disabled={off}
              onClick={() => check.mutate(undefined, { onError: (e) => toast("error", errorText(e)) })}
            >
              {check.isPending ? t.checking : t.check}
            </Button>
          </div>
          <dl className="maintenance-facts">
            <dt>{t.current}</dt>
            <dd>
              <span className="mono" dir="ltr">
                {data.current}
              </span>
            </dd>
            <dt>{t.latest}</dt>
            <dd>
              {latest ? (
                <span className="row-wrap">
                  <span className="mono" dir="ltr">
                    {latest.version}
                  </span>
                  {latest.class && <Tag tone={major ? "caution" : undefined}>{t.kind[latest.class]}</Tag>}
                </span>
              ) : (
                <span className="muted">{t.none}</span>
              )}
            </dd>
            {latest && (
              <>
                <dt>{t.lastChecked}</dt>
                <dd>{dateTime(latest.checked_at)}</dd>
              </>
            )}
          </dl>
          {off && (
            <Callout tone="info">
              <strong>{t.offTitle}.</strong> {t.offText}
            </Callout>
          )}
          {latest && !latest.newer && <Callout tone="success">{t.upToDate}</Callout>}
        </section>
        {latest?.newer && (
          <section className="card pad updates-card" aria-labelledby="updates-newer">
            <h2 id="updates-newer">{t.newer(latest.version)}</h2>
            {latest.class && <p className="muted">{t.kindText[latest.class]}</p>}
            {latest.notes && (
              <div className="stack-sm">
                <h3 className="small">{t.notes}</h3>
                <p className="updates-notes">{latest.notes}</p>
              </div>
            )}
            {data.planned ? (
              <Callout tone={data.needs_confirmation ? "warning" : "info"}>
                {data.needs_confirmation ? t.plan.waiting : t.plan.planned}.{" "}
                <Link to="/maintenance" viewTransition>
                  {t.plan.seeMaintenance}
                </Link>
              </Callout>
            ) : null}
            {(!data.planned || data.needs_confirmation) && (
              <form
                method="post"
                className="updates-plan"
                onSubmit={(event) => {
                  event.preventDefault();
                  plan.mutate(
                    { version: latest.version, mode, ...(mode === "at" ? { start } : {}) },
                    {
                      onSuccess: () => toast("success", t.planDone),
                      onError: (e) => toast("error", errorText(e)),
                    },
                  );
                }}
              >
                <h3 className="small">{t.plan.title}</h3>
                {major && <Callout tone="warning">{t.plan.confirmMajor}</Callout>}
                <Segmented
                  value={mode}
                  onChange={setMode}
                  options={MODES.map((m) => ({ value: m, label: t.plan[m] }))}
                />
                {mode === "window" && (
                  <p className="small muted">
                    {t.rules.window(weekdays(data.rules.default_days), data.rules.default_window, data.rules.timezone)}
                  </p>
                )}
                {mode === "at" && (
                  <Field label={t.plan.atLabel}>
                    <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
                  </Field>
                )}
                <div>
                  <Button
                    type="submit"
                    variant="primary"
                    icon={<Check />}
                    loading={plan.isPending}
                    disabled={mode === "at" && !start}
                  >
                    {t.plan.title}
                  </Button>
                </div>
              </form>
            )}
          </section>
        )}
        <section className="card pad updates-card" aria-labelledby="updates-rules">
          <h2 id="updates-rules">{t.rules.title}</h2>
          <ul className="updates-rules">
            <li>{data.rules.auto_rule === "window" ? t.rules.auto.window : t.rules.auto.off}</li>
            <li>{t.rules.major}</li>
            <li>{t.rules.window(weekdays(data.rules.default_days), data.rules.default_window, data.rules.timezone)}</li>
          </ul>
        </section>
        <section className="card" aria-labelledby="updates-history">
          <div className="card-body">
            <h2 id="updates-history">{t.history}</h2>
          </div>
          {data.history.length ? (
            <ul className="expiry-list">
              {data.history.map((item) => (
                <li key={item.id} className="updates-history-row">
                  <span className="truncate">{item.title[locale]}</span>
                  <span className="small muted">{dateTime(item.window?.start ?? item.earliest_start)}</span>
                  <Tag>{status[item.status] ?? item.status}</Tag>
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon={<ArrowUpCircle />} title={t.noHistory} />
          )}
        </section>
      </div>
    );
  }
  return (
    <Page>
      <PageHead title={t.title}>{t.lead}</PageHead>
      {body}
    </Page>
  );
}
