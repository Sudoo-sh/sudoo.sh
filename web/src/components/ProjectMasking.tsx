// Personal data masked in copies (instances/masking.py): the project's card (whether copies of its production made
// for staging and development are masked, and its own rules on top of the standard ones), and an instance's report of
// what was masked in the copy it runs on.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { Button, Callout } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/masking";
import { dateTime } from "@/lib/format";

export type MaskingKind = keyof (typeof words)["en"]["kinds"];
export interface MaskingRule {
  model: string;
  field: string;
  kind: MaskingKind;
}
/** GET /projects/<id>/masking */
export interface ProjectMaskingState {
  enabled: boolean;
  own: boolean | null;
  server: boolean;
  rules: MaskingRule[];
  defaults: MaskingRule[];
  kinds: MaskingKind[];
  rules_max: number;
}
/** GET /instances/<name>/masking */
export interface MaskingReportData {
  at: string | null;
  rules: (MaskingRule & { rows: number })[];
  skipped: (MaskingRule & { reason: string })[];
  masked_rows: number;
  masked_columns: number;
}

export type Mode = "server" | "on" | "off";
export const modeOf = (own: boolean | null): Mode => (own === null ? "server" : own ? "on" : "off");
export const maskOf = (mode: Mode): boolean | null => (mode === "server" ? null : mode === "on");

/** The rules sent on save: complete rows only, trimmed. */
export function cleanRules(rules: MaskingRule[]): MaskingRule[] {
  return rules
    .map((r) => ({ ...r, model: r.model.trim(), field: r.field.trim() }))
    .filter((r) => r.model && r.field);
}

export function ProjectMaskingView({
  state,
  editable,
  onSave,
  saving,
  error,
}: {
  state: ProjectMaskingState;
  editable: boolean;
  onSave: (body: { mask: boolean | null; rules: MaskingRule[] }) => void;
  saving: boolean;
  error?: unknown;
}) {
  const t = useT(words);
  const [mode, setMode] = useState<Mode>(modeOf(state.own));
  const [rules, setRules] = useState<MaskingRule[]>(state.rules);
  const change = (i: number, patch: Partial<MaskingRule>) =>
    setRules((all) => all.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  return (
    <section className="card" aria-labelledby="masking-title">
      <div className="card-head">
        <ShieldCheck />
        <div className="spacer">
          <h2 id="masking-title">{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        <div className="row-wrap">
          <span className="small">{t.mode}</span>
          <SelectBox
            aria-label={t.mode}
            value={mode}
            disabled={!editable}
            onValueChange={(value) => setMode(value as Mode)}
          >
            {(["server", "on", "off"] as const).map((m) => (
              <option key={m} value={m}>
                {t.modes[m]}
              </option>
            ))}
          </SelectBox>
          {mode === "server" && <span className="xsmall muted">{t.server(state.server)}</span>}
        </div>
        <p className="xsmall faint">{t.standard(state.defaults.length)}</p>
        <div className="stack-sm">
          <h3 className="small">{t.own}</h3>
          <p className="xsmall muted">{t.ownText}</p>
          {rules.length === 0 && <p className="small muted">{t.noOwn}</p>}
          {rules.map((rule, i) => (
            <div key={i} className="row-wrap masking-rule">
              <Input
                aria-label={t.model}
                placeholder="res.partner"
                dir="ltr"
                className="mono"
                value={rule.model}
                disabled={!editable}
                onChange={(e) => change(i, { model: e.target.value })}
              />
              <Input
                aria-label={t.field}
                placeholder="email"
                dir="ltr"
                className="mono"
                value={rule.field}
                disabled={!editable}
                onChange={(e) => change(i, { field: e.target.value })}
              />
              <SelectBox
                aria-label={t.kind}
                value={rule.kind}
                disabled={!editable}
                onValueChange={(value) => change(i, { kind: value as MaskingKind })}
              >
                {state.kinds.map((k) => (
                  <option key={k} value={k}>
                    {t.kinds[k]}
                  </option>
                ))}
              </SelectBox>
              {editable && (
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<X />}
                  aria-label={t.remove}
                  onClick={() => setRules((all) => all.filter((_, j) => j !== i))}
                />
              )}
            </div>
          ))}
          {editable && (
            <div className="row-wrap">
              <Button
                size="sm"
                icon={<Plus />}
                disabled={rules.length >= state.rules_max}
                onClick={() => setRules((all) => [...all, { model: "", field: "", kind: "name" }])}
              >
                {t.add}
              </Button>
              <span className="xsmall faint">{t.limit(state.rules_max)}</span>
            </div>
          )}
        </div>
        {error ? <Callout tone="danger">{errorText(error)}</Callout> : null}
      </div>
      {editable && (
        <div className="card-foot row-wrap">
          <Button
            variant="primary"
            disabled={saving}
            onClick={() => onSave({ mask: maskOf(mode), rules: cleanRules(rules) })}
          >
            {t.save}
          </Button>
        </div>
      )}
    </section>
  );
}

export function ProjectMasking({ project, editable }: { project: string; editable: boolean }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const key = ["project-masking", project];
  const found = useQuery({
    queryKey: key,
    queryFn: () => api.get<ProjectMaskingState>(`/projects/${encodeURIComponent(project)}/masking`),
    retry: false,
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  if (!found.data) return null;
  return (
    <ProjectMaskingView
      key={JSON.stringify(found.data)}
      state={found.data}
      editable={editable}
      saving={saving}
      error={error}
      onSave={async (body) => {
        setSaving(true);
        setError(null);
        try {
          await api.put(`/projects/${encodeURIComponent(project)}/masking`, body);
          await client.invalidateQueries({ queryKey: key });
          toast("success", t.saved);
        } catch (failed) {
          setError(failed);
        } finally {
          setSaving(false);
        }
      }}
    />
  );
}

export function MaskingReportView({ report }: { report: MaskingReportData }) {
  const t = useT(words).report;
  const k = useT(words).kinds;
  return (
    <section className="card" aria-labelledby="masking-report-title">
      <div className="card-head">
        <ShieldCheck />
        <div className="spacer">
          <h2 id="masking-report-title">{t.title}</h2>
          <div className="sub">
            {t.summary(report.masked_rows, report.masked_columns)} {t.when}: {dateTime(report.at)}
          </div>
        </div>
      </div>
      <div className="card-body stack-sm">
        <ul className="stack-sm small" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {report.rules.map((r) => (
            <li key={`${r.model}.${r.field}`} className="row">
              <bdi dir="ltr" className="mono truncate">
                {r.model}.{r.field}
              </bdi>
              <span className="muted">{k[r.kind]}</span>
              <span className="spacer" />
              <span>
                {t.rows}: {r.rows}
              </span>
            </li>
          ))}
        </ul>
        {report.skipped.length > 0 && <p className="xsmall faint">{t.skipped(report.skipped.length)}</p>}
        <p className="xsmall muted">{t.note}</p>
      </div>
    </section>
  );
}

export function MaskingReport({ instance }: { instance: string }) {
  const found = useQuery({
    queryKey: ["instance", instance, "masking"],
    queryFn: () => api.get<MaskingReportData | null>(`/instances/${encodeURIComponent(instance)}/masking`),
    retry: false,
    staleTime: 60_000,
  });
  if (!found.data) return null;
  return <MaskingReportView report={found.data} />;
}
