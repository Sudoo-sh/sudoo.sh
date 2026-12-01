// The Updates page (src/sudoo/web/v1/updates.py): this panel's version, the latest release, and planning the update.
// Super admins only (updates.manage). The update itself runs as maintenance and shows on the Maintenance page.

import { CalendarClock, Check, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { errorText } from "@/api/client";
import { useCheckUpdates, usePlanUpdate, useUpdates, type UpdateMode } from "@/api/updates";
import { Button, Callout, Field, Skeleton, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Page, PageHead } from "@/components/Shell";
import { Input } from "@/components/ui/input";
import { useLocale, useT } from "@/i18n";
import words from "@/i18n/updates";

export function UpdatesPage() {
  const t = useT(words);
  const locale = useLocale();
  const toast = useToast();
  const { data, isPending, error } = useUpdates();
  const check = useCheckUpdates();
  const plan = usePlanUpdate();
  const [mode, setMode] = useState<UpdateMode>("window");
  const [start, setStart] = useState("");

  let body;
  if (isPending) body = <Skeleton height={180} />;
  else if (error) body = <Callout tone="warning">{errorText(error)}</Callout>;
  else {
    const latest = data.latest;
    const off = data.rules.release_source === "off";
    const major = latest?.class === "major";
    body = (
      <div className="stack">
        <div className="card">
          <p>
            <strong>{t.current}:</strong> <span dir="ltr">{data.current}</span>
          </p>
          <p>
            <strong>{t.latest}:</strong> {latest ? <span dir="ltr">{latest.version}</span> : t.none}{" "}
            {latest?.class && <Tag tone={major ? "caution" : undefined}>{t.kind[latest.class]}</Tag>}
          </p>
          {latest && <p className="small muted">{t.checked(new Date(latest.checked_at).toLocaleString())}</p>}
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
        {off && (
          <Callout tone="info">
            <strong>{t.offTitle}.</strong> {t.offText}
          </Callout>
        )}
        {latest && !latest.newer && <Callout tone="info">{t.upToDate}</Callout>}
        {latest?.newer && (
          <div className="card">
            <h2>{t.newer(latest.version)}</h2>
            {latest.class && <p>{t.kindText[latest.class]}</p>}
            {latest.notes && (
              <>
                <h3>{t.notes}</h3>
                <pre className="small">{latest.notes}</pre>
              </>
            )}
            {data.planned ? (
              <Callout tone={data.needs_confirmation ? "warning" : "info"}>
                {data.needs_confirmation ? t.plan.waiting : t.plan.planned}{" "}
                <Link to="/maintenance">{t.plan.seeMaintenance}</Link>
              </Callout>
            ) : null}
            {(!data.planned || data.needs_confirmation) && (
              <form
                method="post"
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
                <h3>{t.plan.title}</h3>
                {major && <Callout tone="warning">{t.plan.confirmMajor}</Callout>}
                {(["now", "window", "at"] as UpdateMode[]).map((m) => (
                  <label key={m} className="radio">
                    <input type="radio" name="mode" checked={mode === m} onChange={() => setMode(m)} /> {t.plan[m]}
                  </label>
                ))}
                {mode === "at" && (
                  <Field label={t.plan.atLabel}>
                    <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
                  </Field>
                )}
                <Button
                  type="submit"
                  size="sm"
                  icon={<Check />}
                  loading={plan.isPending}
                  disabled={mode === "at" && !start}
                >
                  {t.plan.title}
                </Button>
              </form>
            )}
          </div>
        )}
        <div className="card">
          <h2>{t.rules.title}</h2>
          <p>{data.rules.auto_rule === "window" ? t.rules.auto.window : t.rules.auto.off}</p>
          <p>{t.rules.major}</p>
          <p className="small muted">
            {t.rules.window(data.rules.default_days, data.rules.default_window, data.rules.timezone)}
          </p>
        </div>
        <div className="card">
          <h2>{t.history}</h2>
          {data.history.length ? (
            <ul>
              {data.history.map((item) => (
                <li key={item.id}>
                  <CalendarClock aria-hidden /> {item.title[locale]} <Tag>{item.status}</Tag>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">{t.noHistory}</p>
          )}
        </div>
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
