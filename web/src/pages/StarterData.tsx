// Starter data (web/v1/starter_data.py): the templates of what a new instance's database starts with. The list page
// shows them all; a template's own page is a two-pane editor, made here with no file to edit: on the inline-start
// side (the right in Arabic) what the template is and its live state (where it applies, its check, what it creates,
// the actions), sticky; on the other side the editor, in its own scroll area. On a narrow screen the summary comes
// first, collapsible, and the page scrolls as one. Everyone who sees instances reads them; administrators
// (starter_data.manage) make and change them; a project's leads (projects.manage there) make one mandatory or lock it.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  Eye,
  Lock,
  Plus,
  Save,
  ShieldCheck,
  Sprout,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, errorText } from "@/api/client";
import {
  catalogKeys,
  useProducts,
  useStarterTemplate,
  useStarterTemplates,
  type StarterContent,
  type StarterDraft,
  type StarterMeta,
  type StarterPolicy,
  type StarterPreview,
  type StarterProblem,
  type StarterRecord,
  type StarterStep,
  type StarterTemplate,
} from "@/api/products";
import { useProject, useProjects, useVersions } from "@/api/queries";
import type { OdooApp, Stage } from "@/api/types";
import { ChipsInput, SearchSelect } from "@/components/app/pickers";
import { countries, currencies, languages } from "@/lib/world";
import { Page, PageHead, useCan } from "@/components/Shell";
import { STAGE_LABEL } from "@/components/StageTag";
import { Button, Callout, Field, LoadFailed, Segmented, Skeleton, Switch, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useLocale, useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/products";
import { ago } from "@/lib/format";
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
import { STARTER_EDITOR_TOUR, STARTER_TOUR } from "@/lib/tour";

const MODULE = /^[a-z0-9][a-z0-9_]{0,63}$/;
const KINDS: ValueKind[] = ["text", "number", "bool", "empty", "ref", "xmlid"];
const STAGES: Stage[] = ["production", "staging", "development"];

/** The id of the control that edits `where` ("records[2].values.name" -> "sd-records-2-values-name"). */
export const fieldId = (where: string) => `sd-${where.replace(/[^A-Za-z0-9_]+/g, "-").replace(/-+$/, "")}`;

/** Bring the control of a problem into view and focus it (the closest one there is: the record, else the section). */
function focusField(where: string) {
  const parts = where.split(".");
  for (let n = parts.length; n > 0; n--) {
    const found = document.getElementById(fieldId(parts.slice(0, n).join(".")));
    if (found) {
      found.scrollIntoView({ block: "center" });
      found.focus({ preventScroll: true });
      return;
    }
  }
}

// ---------------------------------------------------------------- the list

export function StarterDataPage() {
  const t = useT(words).starter;
  const can = useCan();
  const manage = can("starter_data.manage");
  const { data, isPending, error, refetch } = useStarterTemplates();
  return (
    <Page>
      <PageHead
        title={t.title}
        tour={STARTER_TOUR}
        actions={
          manage &&
          data?.meta.enabled !== false && (
            <Button asChild variant="primary" icon={<Plus />} data-tour="starter-new">
              <Link to="/starter-data/new" viewTransition>
                {t.new}
              </Link>
            </Button>
          )
        }
      >
        {t.lead}
      </PageHead>
      {data?.meta.enabled === false && <Callout tone="info">{t.turnedOff}</Callout>}
      {!manage && <Callout tone="info">{t.readOnly}</Callout>}
      {isPending ? (
        <Skeleton height={240} />
      ) : error ? (
        <LoadFailed error={error} onRetry={refetch} />
      ) : (
        <ul className="card starter-cards" data-tour="starter-list">
          {data.items.map((template) => (
            <li key={template.id}>
              <Link to={`/starter-data/${encodeURIComponent(template.id)}`} viewTransition className="starter-row">
                <Sprout aria-hidden />
                <span className="spacer stack-xs" style={{ minWidth: 0 }}>
                  <span className="truncate">
                    <bdi>{template.name}</bdi>
                  </span>
                  <span className="xsmall faint truncate">
                    <bdi>{template.description}</bdi>
                  </span>
                </span>
                <span className="row-wrap starter-row-tags">
                  <span className="xsmall faint">
                    {template.demo ? `${t.sample} · ` : ""}
                    {t.records(template.records.length)}
                  </span>
                  {template.builtin ? (
                    <Tag>{t.builtin}</Tag>
                  ) : template.ok ? (
                    <Tag tone="positive">{t.ok}</Tag>
                  ) : (
                    <Tag tone="caution">{t.problems(template.problems.length)}</Tag>
                  )}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}

// ---------------------------------------------------------------- a template's page

export function StarterTemplatePage() {
  const { id = "" } = useParams();
  const isNew = id === "new";
  const t = useT(words).starter;
  const { data: list } = useStarterTemplates();
  const { data, isPending, error, refetch } = useStarterTemplate(id, !isNew);
  if (!isNew && isPending)
    return (
      <Page wide>
        <Skeleton height={500} />
      </Page>
    );
  if (!isNew && (error || !data))
    return (
      <Page wide>
        <BackLink />
        {error instanceof ApiError && error.status === 404 ? (
          <Callout tone="warning">{t.choose}</Callout>
        ) : (
          <LoadFailed error={error} onRetry={refetch} />
        )}
      </Page>
    );
  const meta: StarterMeta = list?.meta ?? { enabled: true, policy: "ask", max_records: 500, max_templates: 100 };
  return (
    <Page wide>
      <BackLink />
      <PageHead title={<bdi>{isNew ? t.newTitle : data!.name}</bdi>} tour={STARTER_EDITOR_TOUR}>
        {isNew ? t.lead : data!.description}
      </PageHead>
      <TemplateEditor
        key={isNew ? "new" : `${data!.id}-${data!.revision}`}
        template={isNew ? null : data!}
        meta={meta}
      />
    </Page>
  );
}

function BackLink() {
  const e = useT(words).editor;
  return (
    <Link to="/starter-data" viewTransition className="back-link small">
      <ArrowLeft className="flip-rtl" size={16} /> {e.back}
    </Link>
  );
}

function TemplateEditor({ template, meta }: { template: StarterTemplate | null; meta: StarterMeta }) {
  const t = useT(words).starter;
  const e = useT(words).editor;
  const r = useT(words).rules;
  const f = t.form;
  const c = useT(common).common;
  const can = useCan();
  const toast = useToast();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [confirm, askDialog] = useConfirm();
  const { data: versions } = useVersions();
  const [draft, setDraft] = useState<StarterDraft>(() => starterDraftOf(template));
  const [preview, setPreview] = useState<StarterPreview | null>(null);
  const [checking, setChecking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [ruling, setRuling] = useState(false);
  const readOnly = !can("starter_data.manage") || !!template?.builtin || meta.enabled === false;
  const set = (values: Partial<StarterDraft>) => setDraft((found) => ({ ...found, ...values }));
  const problems: StarterProblem[] = preview?.problems ?? template?.problems ?? [];
  const at = (where: string) => problems.find((p) => p.where === where)?.message;
  const offered = [...new Set([...(versions ?? []).map((v) => v.version), ...draft.versions])].sort();
  const locale = useLocale();
  const languageChoices = useMemo(() => languages(locale), [locale]);
  const countryChoices = useMemo(() => countries(locale), [locale]);
  const currencyChoices = useMemo(() => currencies(locale), [locale]);
  const edition = draft.edition === "enterprise" ? "enterprise" : "community";
  // the apps of the chosen versions (none chosen: the newest one offered)
  const appsVersions = draft.versions.length ? draft.versions : offered.slice(-1);
  const appsQuery = appsVersions.map((v) => encodeURIComponent(v)).join(",");
  const { data: apps } = useQuery({
    queryKey: ["odoo-apps", appsQuery, edition],
    queryFn: () => api.get<OdooApp[]>(`/odoo-apps?version=${appsQuery}&edition=${edition}`),
    enabled: !!appsQuery,
    staleTime: Infinity,
  });
  const missingEnterprise = draft.versions.find((v) => versions?.find((x) => x.version === v)?.enterprise === false);
  const modulesOnly = draft.content === "modules_only";
  const chooseContent = async (content: StarterContent) => {
    if (content === "modules_only" && draft.records.length) {
      if (!(await confirm(f.removeRecordsAsk(draft.records.length), { action: f.contentModules, danger: true })))
        return;
      set({ content, records: [] });
    } else set({ content });
  };
  const { data: catalog } = useProducts();
  const moduleChoices = useMemo(() => {
    const own = (catalog?.items ?? []).flatMap((p) => p.modules.map((m) => ({ value: m, label: `${m} · ${p.name}` })));
    const standard = (apps ?? []).map((a) => ({ value: a.name, label: `${a.name} · ${a.title}` }));
    const seen = new Set<string>();
    return [...own, ...standard].filter((c) => !seen.has(c.value) && seen.add(c.value));
  }, [apps, catalog]);

  const check = async (): Promise<StarterPreview | null> => {
    setChecking(true);
    try {
      const found = await api.post<StarterPreview>("/starter-data/validate", starterBody(draft));
      setPreview(found);
      return found;
    } catch (failure) {
      toast("error", t.notSaved, errorText(failure));
      return null;
    } finally {
      setChecking(false);
    }
  };
  // a saved template shows its check and what it creates at once (another template draws this anew: its key)
  useEffect(() => {
    if (template) void check();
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
      if (!template) void navigate(`/starter-data/${encodeURIComponent(saved.id)}`, { replace: true });
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409 && /meanwhile/.test(failure.detail)) setConflict(true);
      else {
        toast("error", t.notSaved, errorText(failure));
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
      void navigate("/starter-data");
    } catch (failure) {
      toast("error", t.notDeleted, errorText(failure));
    }
  };

  const setRecord = (index: number, record: StarterRecord) =>
    set({ records: draft.records.map((found, i) => (i === index ? record : found)) });

  return (
    <div className="starter-panes">
      {askDialog}
      <aside
        className="starter-side"
        data-collapsed={collapsed || undefined}
        aria-label={e.summary}
        data-tour="starter-summary"
      >
        <button
          type="button"
          className="starter-side-toggle"
          aria-expanded={!collapsed}
          onClick={() => setCollapsed(!collapsed)}
        >
          <span className="spacer">{e.summary}</span>
          <span className="xsmall faint">{collapsed ? e.showSummary : e.hideSummary}</span>
          <ChevronDown aria-hidden />
        </button>
        <div className="starter-side-body stack">
          <section className="card">
            <div className="card-body stack-sm">
              <h2 className="small">
                <bdi>{draft.name || t.newTitle}</bdi>
              </h2>
              {draft.description && (
                <p className="xsmall muted">
                  <bdi>{draft.description}</bdi>
                </p>
              )}
              {template?.product && <Callout tone="info">{e.fromProduct(template.product)}</Callout>}
              <p className="xsmall faint">
                {template?.changed_at
                  ? e.lastChanged(template.changed_by ?? "", ago(template.changed_at))
                  : template?.builtin
                    ? t.builtin
                    : e.neverSaved}
              </p>
              <div className="stack-sm" data-tour="starter-actions">
                <Button block icon={<Eye />} loading={checking} onClick={() => void check()} data-tour="starter-check">
                  {e.validation}
                </Button>
                {!readOnly && (
                  <Button
                    block
                    variant="primary"
                    icon={<Save />}
                    loading={saving}
                    disabled={!draft.name.trim()}
                    onClick={() => void save()}
                  >
                    {template ? t.save : c.create}
                  </Button>
                )}
                {template && can("projects.manage") && (
                  <Button block icon={<Lock />} disabled={!template.ok} onClick={() => setRuling(true)}>
                    {e.makeMandatory}
                  </Button>
                )}
                {!readOnly && template && (
                  <Button block variant="ghost" icon={<Trash2 />} onClick={() => void remove()}>
                    {t.delete}
                  </Button>
                )}
              </div>
            </div>
          </section>
          <section className="card" aria-labelledby="starter-check-title" aria-live="polite">
            <div className="card-body stack-sm">
              <h2 id="starter-check-title" className="small row">
                {preview &&
                  (preview.ok ? (
                    <CheckCircle2 className="positive" size={16} />
                  ) : (
                    <TriangleAlert className="caution" size={16} />
                  ))}
                {e.validation}
              </h2>
              {!preview ? (
                <p className="xsmall faint">{e.notChecked}</p>
              ) : preview.ok ? (
                <p className="xsmall muted">{e.passes}</p>
              ) : (
                <ul className="starter-problems xsmall">
                  {preview.problems.map((problem, i) => (
                    <li key={i}>
                      <button
                        type="button"
                        className="link-button"
                        aria-label={e.goTo(problem.where)}
                        onClick={() => focusField(problem.where)}
                      >
                        <span className="mono">{problem.where}</span>
                      </button>
                      : {problem.message}
                    </li>
                  ))}
                </ul>
              )}
              {preview && <PreviewSummary preview={preview} />}
            </div>
          </section>
          <section className="card" aria-labelledby="starter-applies">
            <div className="card-body stack-sm">
              <h2 id="starter-applies" className="small">
                {e.appliesTo}
              </h2>
              {template?.rules?.length ? (
                <ul className="starter-uses">
                  {template.rules.map((rule, i) => (
                    <li key={i} className="stack-xs">
                      <span className="small">
                        <bdi>{rule.project_name}</bdi> ·{" "}
                        {rule.stage ? STAGE_LABEL[rule.stage] : <bdi className="mono">{rule.branch}</bdi>}
                      </span>
                      <span className="row-wrap">
                        <Tag>{r.policies[rule.policy]}</Tag>
                        {rule.mandatory && !rule.locked && (
                          <Tag tone="accent" icon={<ShieldCheck />}>
                            {e.mandatory}
                          </Tag>
                        )}
                        {rule.locked && (
                          <Tag tone="caution" icon={<Lock />}>
                            {e.locked}
                          </Tag>
                        )}
                      </span>
                      {rule.changed_by && (
                        <span className="xsmall faint">{e.setBy(rule.changed_by, ago(rule.changed_at))}</span>
                      )}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="xsmall faint">{e.noRules}</p>
              )}
            </div>
          </section>
        </div>
      </aside>
      <section className="starter-main card" tabIndex={0} aria-label={e.editorLabel} data-tour="starter-editor">
        <div className="card-body stack">
          {template?.builtin && <Callout tone="info">{t.readOnlyBuiltin}</Callout>}
          {!can("starter_data.manage") && <Callout tone="info">{t.readOnly}</Callout>}
          {conflict && <Callout tone="warning">{t.conflict}</Callout>}
          <fieldset className="stack" disabled={readOnly}>
            <EditorSection title={e.sections.general}>
              <div className="grid-2">
                <Field label={f.name} error={at("name")} htmlFor={fieldId("name")}>
                  <Input
                    id={fieldId("name")}
                    dir="auto"
                    value={draft.name}
                    maxLength={60}
                    onChange={(ev) => set({ name: ev.target.value })}
                  />
                </Field>
                <Field label={f.language} hint={f.languageHint} error={at("language")} htmlFor={fieldId("language")}>
                  <SearchSelect
                    id={fieldId("language")}
                    value={draft.language}
                    options={languageChoices}
                    empty={f.englishDefault}
                    invalid={!!at("language")}
                    disabled={readOnly}
                    onChange={(language) => set({ language })}
                  />
                </Field>
              </div>
              <Field label={f.description} htmlFor={fieldId("description")}>
                <Textarea
                  id={fieldId("description")}
                  dir="auto"
                  rows={2}
                  value={draft.description}
                  onChange={(ev) => set({ description: ev.target.value })}
                />
              </Field>
              <Switch checked={draft.demo} onChange={(demo) => set({ demo })} label={f.demo} disabled={readOnly} />
              <p className="xsmall faint">{f.demoHint}</p>
            </EditorSection>
            <EditorSection title={e.sections.company}>
              <div className="grid-3">
                <Field label={f.companyName} error={at("company.name")} htmlFor={fieldId("company.name")}>
                  <Input
                    id={fieldId("company.name")}
                    dir="auto"
                    value={draft.company.name ?? ""}
                    onChange={(ev) => set({ company: { ...draft.company, name: ev.target.value } })}
                  />
                </Field>
                <Field
                  label={f.country}
                  hint={f.countryHint}
                  error={at("company.country")}
                  htmlFor={fieldId("company.country")}
                >
                  <SearchSelect
                    id={fieldId("company.country")}
                    value={draft.company.country ?? ""}
                    options={countryChoices}
                    empty={f.noCountry}
                    placeholder={f.chooseCountry}
                    invalid={!!at("company.country")}
                    disabled={readOnly}
                    onChange={(country) => set({ company: { ...draft.company, country } })}
                  />
                </Field>
                <Field
                  label={f.currency}
                  hint={f.currencyHint}
                  error={at("company.currency")}
                  htmlFor={fieldId("company.currency")}
                >
                  <SearchSelect
                    id={fieldId("company.currency")}
                    value={draft.company.currency ?? ""}
                    options={currencyChoices}
                    empty={f.noCountry}
                    placeholder={f.chooseCurrency}
                    invalid={!!at("company.currency")}
                    disabled={readOnly}
                    onChange={(currency) => set({ company: { ...draft.company, currency } })}
                  />
                </Field>
              </div>
            </EditorSection>
            <EditorSection title={e.sections.modules}>
              <Field label={f.contentLabel} hint={f.contentHint}>
                <div id={fieldId("content")} tabIndex={-1}>
                  <Segmented
                    brand
                    value={draft.content}
                    options={[
                      { value: "records_and_modules", label: f.contentBoth, disabled: readOnly },
                      { value: "modules_only", label: f.contentModules, disabled: readOnly },
                    ]}
                    onChange={chooseContent}
                  />
                </div>
              </Field>
              <Field
                label={f.editionLabel}
                hint={missingEnterprise ? f.enterpriseMissing(missingEnterprise) : f.editionHint}
                error={at("edition")}
              >
                <div id={fieldId("edition")} tabIndex={-1}>
                  <Segmented
                    brand
                    value={draft.edition}
                    options={[
                      { value: "", label: f.editionCommunity, disabled: readOnly },
                      { value: "enterprise", label: f.editionEnterprise, disabled: readOnly || !!missingEnterprise },
                    ]}
                    onChange={(value) => set({ edition: value })}
                  />
                </div>
              </Field>
              <Field label={f.modules} hint={f.modulesHint} error={at("modules")} htmlFor={fieldId("modules")}>
                <ChipsInput
                  id={fieldId("modules")}
                  label={f.modules}
                  mono
                  values={draft.modules}
                  options={moduleChoices}
                  valid={(name) => MODULE.test(name)}
                  invalid={!!at("modules")}
                  disabled={readOnly}
                  placeholder="sale_management"
                  onChange={(modules) => set({ modules })}
                />
              </Field>
              <Field label={f.versions} hint={f.versionsHint} error={at("versions")}>
                <ChipsInput
                  id={fieldId("versions")}
                  label={f.versions}
                  mono
                  values={draft.versions}
                  options={offered.map((version) => ({ value: version, label: version }))}
                  invalid={!!at("versions")}
                  disabled={readOnly}
                  placeholder={f.allVersions}
                  onChange={(next) => set({ versions: [...next].sort() })}
                />
              </Field>
            </EditorSection>
            {!modulesOnly && (
              <EditorSection
                title={e.sections.records}
                side={<span className="xsmall faint">{f.max(meta.max_records)}</span>}
              >
                <p className="xsmall muted">{f.recordsText}</p>
                {at("records") && (
                  <Callout tone="warning">
                    <span id={fieldId("records")} tabIndex={-1}>
                      {at("records")}
                    </span>
                  </Callout>
                )}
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
              </EditorSection>
            )}
          </fieldset>
          {preview && <PreviewPanel preview={preview} />}
        </div>
      </section>
      {ruling && template && <RuleDialog template={template} onClose={() => setRuling(false)} />}
    </div>
  );
}

function EditorSection({ title, side, children }: { title: string; side?: ReactNode; children: ReactNode }) {
  const id = `sd-section-${title.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <section className="starter-section stack-sm" aria-labelledby={id}>
      <div className="row">
        <h3 id={id} className="spacer">
          {title}
        </h3>
        {side}
      </div>
      {children}
    </section>
  );
}

function PreviewSummary({ preview }: { preview: StarterPreview }) {
  const e = useT(words).editor;
  const t = useT(words).starter;
  const models = Object.entries(preview.models);
  return (
    <div className="stack-xs">
      <h3 className="xsmall faint">{e.loads}</h3>
      {models.length ? (
        <ul className="starter-model-list xsmall">
          {models.map(([model, count]) => (
            <li key={model} className="row">
              <span className="mono spacer">{model}</span>
              <span className="tabular">{count}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="xsmall faint">{preview.steps.length ? t.records(0) : t.previewNothing}</p>
      )}
    </div>
  );
}

function RuleDialog({ template, onClose }: { template: StarterTemplate; onClose: () => void }) {
  const e = useT(words).editor;
  const r = useT(words).rules;
  const d = useT(words).detail;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const { data: list } = useProjects();
  const [projectId, setProjectId] = useState("");
  const { data: detail } = useProject(projectId || "-");
  const [target, setTarget] = useState<"stage" | "branch">("stage");
  const [stage, setStage] = useState<Stage>("development");
  const [branch, setBranch] = useState("");
  const [policy, setPolicy] = useState<StarterPolicy>("lock");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api.put(`/projects/${encodeURIComponent(projectId)}/starter-data`, {
        ...(target === "stage" ? { stage } : { branch }),
        rule: { policy, template: template.id, allowed: [] },
      });
      toast("success", r.saved);
      await client.invalidateQueries({ queryKey: catalogKeys.starter });
      onClose();
    } catch (failure) {
      toast("error", r.notSaved, errorText(failure));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={e.ruleTitle}
      description={e.ruleText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            loading={busy}
            disabled={!projectId || (target === "branch" && !branch)}
            onClick={() => void save()}
          >
            {e.apply}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={d.project}>
          <SelectBox value={projectId} onValueChange={setProjectId}>
            <option value="">{d.chooseProject}</option>
            {(list?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectBox>
        </Field>
        <Field label={e.where}>
          <Segmented
            value={target}
            onChange={setTarget}
            options={[
              { value: "stage", label: e.stage },
              { value: "branch", label: e.branch },
            ]}
          />
        </Field>
        {target === "stage" ? (
          <Field label={e.stage}>
            <SelectBox value={stage} onValueChange={(v) => setStage(v as Stage)}>
              {STAGES.map((s) => (
                <option key={s} value={s}>
                  {STAGE_LABEL[s]}
                </option>
              ))}
            </SelectBox>
          </Field>
        ) : (
          <Field label={e.branch}>
            <SelectBox value={branch} onValueChange={setBranch} disabled={!projectId} dir="ltr">
              <option value="">{d.chooseBranch}</option>
              {(detail?.project.branches_list ?? []).map((b) => (
                <option key={b.name} value={b.name}>
                  {b.name}
                </option>
              ))}
            </SelectBox>
          </Field>
        )}
        <Field label={e.policy} hint={r.policyHints[policy]}>
          <Segmented
            value={policy}
            onChange={setPolicy}
            options={(["always", "lock"] as const).map((value) => ({ value, label: r.policies[value]! }))}
          />
        </Field>
      </div>
    </Modal>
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
    <div
      className="starter-record"
      id={fieldId(where)}
      tabIndex={-1}
      data-invalid={problems.length ? true : undefined}
      role="group"
      aria-label={f.recordN(index + 1)}
    >
      <div className="row starter-record-head">
        <span className="xsmall faint spacer">{f.recordN(index + 1)}</span>
        {!readOnly && (
          <Button size="sm" variant="ghost" icon={<Trash2 />} aria-label={f.removeRecord} onClick={onRemove} />
        )}
      </div>
      <div className="grid-2">
        <Field label={f.model} hint={f.modelHint} error={at(".model")} htmlFor={fieldId(`${where}.model`)}>
          <Input
            id={fieldId(`${where}.model`)}
            dir="ltr"
            value={record.model}
            onChange={(e) => onChange({ ...record, model: e.target.value })}
          />
        </Field>
        <Field label={f.key} hint={f.keyHint} error={at(".key")} htmlFor={fieldId(`${where}.key`)}>
          <Input
            id={fieldId(`${where}.key`)}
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
                  id={fieldId(`${where}.values.${name}`)}
                  dir="auto"
                  aria-label={`${f.value}: ${name}`}
                  aria-invalid={problem ? true : undefined}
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
      <h3 id="starter-preview" className="small">
        {t.previewTitle}
      </h3>
      {preview.steps.length ? (
        <ol className="small starter-steps">
          {preview.steps.map((step, i) => (
            <li key={i}>{stepText(step, t)}</li>
          ))}
        </ol>
      ) : (
        <p className="small muted">{t.previewNothing}</p>
      )}
    </section>
  );
}
