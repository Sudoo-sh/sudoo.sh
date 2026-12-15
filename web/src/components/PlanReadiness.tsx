// Settings › Plan: before a trial or plan ends, what stops and the full export (src/sudoo/plan_readiness.py), and the
// server cost view (src/sudoo/costs.py).

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/api/client";
import type { PlanReadiness, ServerCosts } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/readiness";
import { dateTime } from "@/lib/format";
import { Button, Callout } from "./app/basics";
import { useCan } from "./Session";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";

const amount = (value: number, currency: string) => {
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(value);
  } catch {
    return `${value.toFixed(2)} ${currency}`;
  }
};

export function PlanReadinessCard() {
  const t = useT(words).readiness;
  const can = useCan();
  const { data } = useQuery({
    queryKey: ["plan-readiness"],
    queryFn: () => api.get<PlanReadiness>("/plan/readiness"),
    enabled: can("settings.manage"),
  });
  if (!data || !data.notice) return null;
  const when = data.ends_at ? dateTime(data.ends_at) : "";
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <Callout tone={data.ended ? "danger" : "warning"}>
          {data.ended ? t.ended : data.trial ? t.trialEnds(when) : t.ends(when)}
        </Callout>
        <h3 className="small">{t.stops}</h3>
        {data.stops.length ? (
          <ul className="small">
            {data.stops.map((stop) => (
              <li key={stop.kind === "feature" ? stop.feature : stop.kind}>
                {stop.kind === "feature"
                  ? t.feature(t.features[stop.feature] ?? stop.feature)
                  : stop.kind === "production_branches"
                    ? t.production(stop.over, stop.allowed)
                    : t.servers(stop.over, stop.allowed)}
              </li>
            ))}
          </ul>
        ) : (
          <p className="small muted">{t.nothing}</p>
        )}
        {data.export.enabled && (
          <div className="stack">
            <p className="small muted">{t.exportText}</p>
            <div>
              <Button asChild size="sm" variant="primary">
                <a href="/api/v1/export" download>
                  <Download /> {t.export}
                </a>
              </Button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export function ServerCostCard() {
  const t = useT(words).costs;
  const can = useCan();
  const { data } = useQuery({
    queryKey: ["server-costs"],
    queryFn: () => api.get<ServerCosts>("/server/costs"),
    enabled: can("settings.manage"),
  });
  if (!data?.enabled || !data.currency) return null;
  const currency = data.currency;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="sub">{t.instances(data.instances ?? 0)}</span>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <dl className="dl small">
          <dt>{t.monthly}</dt>
          <dd>{amount(data.monthly_cost ?? 0, currency)}</dd>
          <dt>{t.perInstance}</dt>
          <dd>{data.per_instance == null ? "—" : amount(data.per_instance, currency)}</dd>
          {data.comparison && (
            <>
              <dt>{t.elsewhere}</dt>
              <dd>
                {amount(data.comparison.monthly_elsewhere, currency)}{" "}
                <span className="faint">
                  (
                  {data.comparison.difference >= 0
                    ? t.difference(amount(data.comparison.difference, currency))
                    : t.cheaper(amount(-data.comparison.difference, currency))}
                  )
                </span>
              </dd>
            </>
          )}
        </dl>
        {(data.projects ?? []).length > 0 && (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.project}</TableHead>
                <TableHead>{t.instancesHead}</TableHead>
                <TableHead>{t.share}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(data.projects ?? []).map((row) => (
                <TableRow key={row.project ?? ""}>
                  <TableCell>{row.name ?? t.outside}</TableCell>
                  <TableCell>{row.instances}</TableCell>
                  <TableCell>{amount(row.monthly_cost, currency)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
    </section>
  );
}
