// The Starter data page: templates of what a new instance's database starts with (web/v1/starter_data.py), made,
// checked and previewed here, with no file to edit. Everyone who sees instances reads them; administrators
// (starter_data.manage) make, change and delete them. Which ones each stage and branch uses is a project's rule,
// set by its leads (components/StarterDataRules.tsx).

import { useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Eye, Plus, Sprout, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiError, api, errorText } from "@/api/client";
import {
  catalogKeys,
  useStarterTemplates,
  type StarterDraft,
  type StarterMeta,
  type StarterPreview,
  type StarterProblem,
  type StarterRecord,
  type StarterStep,
  type StarterTemplate,
} from "@/api/products";
import { Page, PageHead, useCan } from "@/components/Shell";
import { Button, Callout, Empty, Field, LoadFailed, Skeleton, Switch, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/products";
import { useVersions } from "@/api/queries";
import {
  fieldsOf,
  kindOf,
  problemsAt,
  starterBody,
  starterDraftOf,
  textOf,
  valueOf,
  type ValueKind,
} from "@/lib/products";
import { STARTER_TOUR } from "@/lib/tour";

const KINDS: ValueKind[] = ["text", "number", "bool", "empty", "ref", "xmlid"];

export function StarterDataPage() {
  const t = useT(words).starter;
  const can = useCan();
  const manage = can("starter_data.manage");
  const { data, isPending, error, refetch } = useStarterTemplates();
  const [chosen, setChosen] = useState<string | "new" | null>(null);
  const templates = data?.items ?? [];
  const current = chosen === "new" ? null : (templates.find((item) => item.id === chosen) ?? templates[0] ?? null);
  return (
    <Page wide>
      <PageHead
        title={t.title}
        tour={STARTER_TOUR}
        actions={
          manage &&
          data?.meta.enabled !== false && (
            <Button variant="primary" icon={<Plus />} onClick={() => setChosen("new")} data-tour="starter-new">
              {t.new}
            </Button>
          )
        }
      >
        {t.lead}
      </PageHead>
      {data?.meta.enabled === false && <Callout tone="info">{t.turnedOff}</Callout>}
      {!manage && <Callout tone="info">{t.readOnly}</Callout>}
      {isPending ? (
        <div className="starter-layout">
          <Skeleton height={240} />
          <Skeleton height={420} />
        </div>
      ) : error ? (
        <LoadFailed error={error} onRetry={refetch} />
      ) : (
        <div className="starter-layout">
          <nav className="card starter-list" aria-label={t.title} data-tour="starter-list">
            {templates.map((template) => (
              <button
                key={template.id}
                type="button"
                className="starter-item"
                aria-current={chosen !== "new" && current?.id === template.id ? "true" : undefined}
                onClick={() => setChosen(template.id)}
              >
                <span className="row">
                  <bdi className="spacer truncate">{template.name}</bdi>
                  {template.builtin ? (
                    <Tag>{t.builtin}</Tag>
                  ) : template.ok ? (
                    <Tag tone="positive">{t.ok}</Tag>
                  ) : (
                    <Tag tone="caution">{t.problems(template.problems.length)}</Tag>
                  )}
                </span>
                <span className="xsmall faint">
                  {template.demo ? `${t.sample} · ` : ""}
                  {t.records(template.records.length)}
                </span>
              </button>
            ))}
            {chosen === "new" && (
              <button type="button" className="starter-item" aria-current="true">
                <span>{t.newTitle}</span>
              </button>
            )}
          </nav>
          {current || chosen === "new" ? (
            <TemplateEditor
              key={chosen === "new" ? "new" : `${current!.id}-${current!.revision}`}
              template={chosen === "new" ? null : current}
              meta={data.meta}
              manage={manage}
              onSaved={(id) => setChosen(id)}
              onDeleted={() => setChosen(null)}
            />
          ) : (
            <div className="card">
              <Empty icon={<Sprout />} title={t.title}>
                {t.choose}
              </Empty>
            </div>
          )}
        </div>
      )}
    </Page>
  );
}

function TemplateEditor({
  template,
  meta,
  manage,
  onSaved,
  onDeleted,
}: {
  template: StarterTemplate | null;
  meta: StarterMeta;
  manage: boolean;
  onSaved: (id: string) => void;
  onDeleted: () => void;
}) {
  const t = useT(words).starter;
  const f = t.form;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const [confirm, askDialog] = useConfirm();
  const { data: versions } = useVersions();
  const [draft, setDraft] = useState<StarterDraft>(() => starterDraftOf(template));
  const [preview, setPreview] = useState<StarterPreview | null>(null);
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);
  const readOnly = !manage || !!template?.builtin || meta.enabled === false;
  const set = (values: Partial<StarterDraft>) => setDraft((found) => ({ ...found, ...values }));
  const problems: StarterProblem[] = preview?.problems ?? template?.problems ?? [];
  const at = (where: string) => problemsAt(problems, where)[0]?.message;
  const offered = [...new Set([...(versions ?? []).map((v) => v.version), ...draft.versions])].sort();

  const check = async (): Promise<StarterPreview | null> => {
    setChecking(true);
    try {
      const found = await api.post<StarterPreview>("/starter-data/validate", starterBody(draft));
      setPreview(found);
      return found;
    } catch (error) {
      toast("error", t.notSaved, errorText(error));
      return null;
    } finally {
      setChecking(false);
    }
  };
  // a saved template shows what loading it does at once
  useEffect(() => {
    if (template) void check();
    // only when another template is opened (the editor is drawn again for it)
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      const body = starterBody(draft);
      const saved = template
        ? await api.patch<StarterTemplate>(`/starter-data/${encodeURIComponent(template.id)}`, {
            ...body,
            revision: template.revision,
          })
        : await api.post<StarterTemplate>("/starter-data", body);
      toast("success", template ? t.saved : t.created);
      await client.invalidateQueries({ queryKey: catalogKeys.starter });
      onSaved(saved.id);
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && /meanwhile/.test(error.detail)) setConflict(true);
      else {
        toast("error", t.notSaved, errorText(error));
        void check(); // shows each problem next to its field
      }
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!template) return;
    if (!(await confirm(t.confirmDelete(template.name), { action: t.delete, danger: true }))) return;
    try {
      await api.del(`/starter-data/${encodeURIComponent(template.id)}`);
      toast("success", t.deleted);
      await client.invalidateQueries({ queryKey: catalogKeys.starter });
      onDeleted();
    } catch (error) {
      toast("error", t.notDeleted, errorText(error));
    }
  };

  const setRecord = (index: number, record: StarterRecord) =>
    set({ records: draft.records.map((found, i) => (i === index ? record : found)) });

  return (
    <section className="card starter-editor" aria-label={template?.name ?? t.newTitle} data-tour="starter-editor">
      {askDialog}
      <div className="card-head">
        <h2 className="spacer truncate">
          <bdi>{template?.name ?? t.newTitle}</bdi>
        </h2>
        <Button size="sm" icon={<Eye />} loading={checking} onClick={() => void check()} data-tour="starter-check">
          {t.validate}
        </Button>
      </div>
      <div className="card-body stack">
        {template?.builtin && <Callout tone="info">{t.readOnlyBuiltin}</Callout>}
        {conflict && <Callout tone="warning">{t.conflict}</Callout>}
        {!!template?.used_by?.length && <p className="xsmall faint">{t.usedBy(template.used_by.join(", "))}</p>}
        <fieldset className="stack" disabled={readOnly}>
          <div className="grid-2">
            <Field label={f.name} error={at("name")}>
              <Input dir="auto" value={draft.name} maxLength={60} onChange={(e) => set({ name: e.target.value })} />
            </Field>
            <Field label={f.language} hint={f.languageHint} error={at("language")}>
              <Input
                dir="ltr"
                value={draft.language}
                placeholder="ar_001"
                onChange={(e) => set({ language: e.target.value })}
              />
            </Field>
          </div>
          <Field label={f.description}>
            <Textarea
              dir="auto"
              rows={2}
              value={draft.description}
              onChange={(e) => set({ description: e.target.value })}
            />
          </Field>
          <Switch checked={draft.demo} onChange={(demo) => set({ demo })} label={f.demo} disabled={readOnly} />
          <p className="xsmall faint" style={{ marginTop: -8 }}>
            {f.demoHint}
          </p>
          <div className="grid-3">
            <Field label={f.companyName} error={at("company.name")}>
              <Input
                dir="auto"
                value={draft.company.name ?? ""}
                onChange={(e) => set({ company: { ...draft.company, name: e.target.value } })}
              />
            </Field>
            <Field label={f.country} hint={f.countryHint} error={at("company.country")}>
              <Input
                dir="ltr"
                maxLength={2}
                value={draft.company.country ?? ""}
                placeholder="SA"
                onChange={(e) => set({ company: { ...draft.company, country: e.target.value.toUpperCase() } })}
              />
            </Field>
            <Field label={f.currency} hint={f.currencyHint} error={at("company.currency")}>
              <Input
                dir="ltr"
                maxLength={3}
                value={draft.company.currency ?? ""}
                placeholder="SAR"
                onChange={(e) => set({ company: { ...draft.company, currency: e.target.value.toUpperCase() } })}
              />
            </Field>
          </div>
          <Field label={f.modules} hint={f.modulesHint} error={at("modules")}>
            <Input
              dir="ltr"
              value={draft.modules.join(", ")}
              placeholder="sale_management, stock"
              onChange={(e) =>
                set({
                  modules: e.target.value
                    .split(",")
                    .map((m) => m.trim())
                    .filter((m, i, all) => m || i === all.length - 1),
                })
              }
            />
          </Field>
          <Field label={f.versions} hint={f.versionsHint} error={at("versions")}>
            <div className="row-wrap">
              {offered.map((version) => (
                <label key={version} className="row">
                  <Checkbox
                    checked={draft.versions.includes(version)}
                    onCheckedChange={(value) =>
                      set({
                        versions:
                          value === true
                            ? [...draft.versions, version].sort()
                            : draft.versions.filter((v) => v !== version),
                      })
                    }
                  />
                  <span className="mono small">{version}</span>
                </label>
              ))}
            </div>
          </Field>
          <section className="stack-sm" aria-labelledby="starter-records">
            <div className="row">
              <h3 id="starter-records" className="spacer small">
                {f.recordsTitle}
              </h3>
              <span className="xsmall faint">{f.max(meta.max_records)}</span>
            </div>
            <p className="xsmall muted">{f.recordsText}</p>
            {at("records") && !draft.records.length && <Callout tone="warning">{at("records")}</Callout>}
            {draft.records.map((record, index) => (
              <RecordEditor
                key={index}
                index={index}
                record={record}
                problems={problemsAt(problems, `records[${index + 1}]`)}
                readOnly={readOnly}
                onChange={(next) => setRecord(index, next)}
                onRemove={() => set({ records: draft.records.filter((_, i) => i !== index) })}
              />
            ))}
            {!readOnly && (
              <Button
                size="sm"
                icon={<Plus />}
                disabled={draft.records.length >= meta.max_records}
                onClick={() => set({ records: [...draft.records, { model: "res.partner", values: { name: "" } }] })}
              >
                {f.addRecord}
              </Button>
            )}
          </section>
        </fieldset>
        {preview && <PreviewPanel preview={preview} />}
      </div>
      {!readOnly && (
        <div className="card-foot row">
          {template && (
            <Button variant="ghost" icon={<Trash2 />} onClick={() => void remove()}>
              {t.delete}
            </Button>
          )}
          <span className="spacer" />
          <Button variant="primary" loading={saving} disabled={!draft.name.trim()} onClick={() => void save()}>
            {template ? t.save : c.create}
          </Button>
        </div>
      )}
    </section>
  );
}

function RecordEditor({
  index,
  record,
  problems,
  readOnly,
  onChange,
  onRemove,
}: {
  index: number;
  record: StarterRecord;
  problems: StarterProblem[];
  readOnly: boolean;
  onChange: (record: StarterRecord) => void;
  onRemove: () => void;
}) {
  const f = useT(words).starter.form;
  const where = `records[${index + 1}]`;
  const at = (suffix: string) => problems.find((p) => p.where === `${where}${suffix}`)?.message;
  const fields = fieldsOf(record);
  const setField = (position: number, name: string, value: StarterRecord["values"][string]) => {
    const entries = fields.map(([n, v], i) => (i === position ? [name, value] : [n, v]));
    onChange({ ...record, values: Object.fromEntries(entries) });
  };
  return (
    <div className="starter-record" data-invalid={problems.length ? true : undefined}>
      <div className="row starter-record-head">
        <span className="xsmall faint spacer">{f.recordN(index + 1)}</span>
        {!readOnly && (
          <Button size="sm" variant="ghost" icon={<Trash2 />} aria-label={f.removeRecord} onClick={onRemove} />
        )}
      </div>
      <div className="grid-2">
        <Field label={f.model} hint={f.modelHint} error={at(".model")}>
          <Input dir="ltr" value={record.model} onChange={(e) => onChange({ ...record, model: e.target.value })} />
        </Field>
        <Field label={f.key} hint={f.keyHint} error={at(".key")}>
          <Input
            dir="ltr"
            value={record.key ?? ""}
            placeholder="acme"
            onChange={(e) => onChange({ ...record, key: e.target.value })}
          />
        </Field>
      </div>
      {at(".values") && <p className="xsmall negative">{at(".values")}</p>}
      <div className="starter-fields">
        {fields.map(([name, value], position) => {
          const kind = kindOf(value);
          const problem = at(`.values.${name}`);
          return (
            <div key={position} className="starter-field" data-invalid={problem ? true : undefined}>
              <Input
                dir="ltr"
                aria-label={f.field}
                placeholder={f.field}
                value={name}
                onChange={(e) => setField(position, e.target.value, value)}
              />
              <SelectBox
                aria-label={f.kind}
                value={kind}
                disabled={readOnly}
                onValueChange={(next) => setField(position, name, valueOf(next as ValueKind, textOf(value)))}
              >
                {KINDS.map((k) => (
                  <option key={k} value={k}>
                    {f.kinds[k]}
                  </option>
                ))}
              </SelectBox>
              {kind === "bool" ? (
                <SelectBox
                  aria-label={f.value}
                  value={String(value)}
                  disabled={readOnly}
                  onValueChange={(next) => setField(position, name, next === "true")}
                >
                  <option value="true">{f.yes}</option>
                  <option value="false">{f.no}</option>
                </SelectBox>
              ) : (
                <Input
                  dir="auto"
                  aria-label={f.value}
                  placeholder={kind === "ref" ? "acme" : kind === "xmlid" ? "base.sa" : f.value}
                  disabled={kind === "empty"}
                  value={textOf(value)}
                  onChange={(e) => setField(position, name, valueOf(kind, e.target.value))}
                />
              )}
              {!readOnly && (
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<Trash2 />}
                  aria-label={f.removeField}
                  onClick={() =>
                    onChange({ ...record, values: Object.fromEntries(fields.filter((_, i) => i !== position)) })
                  }
                />
              )}
              {problem && <p className="xsmall negative starter-field-problem">{problem}</p>}
            </div>
          );
        })}
      </div>
      {!readOnly && (
        <Button
          size="sm"
          variant="ghost"
          icon={<Plus />}
          onClick={() => onChange({ ...record, values: { ...record.values, [`field_${fields.length + 1}`]: "" } })}
        >
          {f.addField}
        </Button>
      )}
    </div>
  );
}

function stepText(step: StarterStep, t: (typeof words)["en"]["starter"]) {
  switch (step.kind) {
    case "demo":
      return t.steps.demo;
    case "modules":
      return t.steps.modules(step.modules.join(", "));
    case "language":
      return t.steps.language(step.language);
    case "company":
      return t.steps.company([step.name, step.country, step.currency].filter(Boolean).join(", "));
    case "records":
      return t.steps.records(step.count);
  }
}

function PreviewPanel({ preview }: { preview: StarterPreview }) {
  const t = useT(words).starter;
  return (
    <section className="starter-preview stack-sm" aria-labelledby="starter-preview" data-tour="starter-preview">
      <h3 id="starter-preview" className="small row">
        {preview.ok ? <CheckCircle2 className="positive" /> : <TriangleAlert className="caution" />}
        {t.previewTitle}
      </h3>
      {preview.ok ? (
        <p className="xsmall muted">{t.valid}</p>
      ) : (
        <ul className="xsmall starter-problems">
          {preview.problems.map((problem, i) => (
            <li key={i}>
              <span className="mono">{problem.where}</span>: {problem.message}
            </li>
          ))}
        </ul>
      )}
      {preview.steps.length ? (
        <ol className="small starter-steps">
          {preview.steps.map((step, i) => (
            <li key={i}>{stepText(step, t)}</li>
          ))}
        </ol>
      ) : (
        <p className="small muted">{t.previewNothing}</p>
      )}
      {Object.keys(preview.models).length > 0 && (
        <table className="starter-models xsmall">
          <thead>
            <tr>
              <th>{t.model}</th>
              <th>{t.count}</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(preview.models).map(([model, count]) => (
              <tr key={model}>
                <td className="mono">{model}</td>
                <td className="tabular">{count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
