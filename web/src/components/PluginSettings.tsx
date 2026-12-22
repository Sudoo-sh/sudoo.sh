// The settings page of one installed plugin (/plugins/installed/<id>), made from what its manifest declares: the
// settings with their limits, the projects it is on for, and the addresses it may reach (core: plugin_settings.py).
// A secret is only ever written here: the panel says whether one is saved, never what it is.

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { useCall, useProjects } from "@/api/queries";
import type { AskAiUsage, PluginSetting, PluginSettingsPage } from "@/api/types";
import { Input } from "@/components/ui/input";
import { getLocale, intlTag, useT } from "@/i18n";
import dict from "@/i18n/plugin-settings";
import { Button, Callout, Field, Skeleton, Switch, Tag } from "./app/basics";
import { useToast } from "./app/overlay";
import { SelectBox } from "./app/select";

type Value = string | number | boolean | null;

const arabic = (en: string, ar: string | null | undefined) => (getLocale() === "ar" && ar ? ar : en);
export const settingLabel = (item: PluginSetting) => arabic(item.label, item.label_ar);

/** What a typed number is worth: the number, or the text itself, which the panel then refuses with a sentence. */
export const numberOf = (text: string): Value => (text.trim() === "" ? null : Number.isNaN(+text) ? text : +text);

function useHint(item: PluginSetting) {
  const t = useT(dict);
  const { minimum: low, maximum: high } = item;
  const range =
    low != null && high != null
      ? t.range(String(low), String(high))
      : low != null
        ? t.least(String(low))
        : high != null
          ? t.most(String(high))
          : "";
  const secret = item.type === "secret" ? (item.is_set ? t.secretSet : t.secretNone) : "";
  const fallback =
    item.type !== "secret" && item.type !== "boolean" && item.default != null && item.default !== ""
      ? t.default(String(item.default))
      : "";
  return [arabic(item.description, item.description_ar), range, secret, fallback].filter(Boolean).join(" ");
}

function SettingField({
  item,
  value,
  onChange,
}: {
  item: PluginSetting;
  value: Value | undefined;
  onChange: (value: Value) => void;
}) {
  const t = useT(dict);
  const hint = useHint(item);
  const label = settingLabel(item);
  const shown = value === undefined ? item.value : value;
  if (item.type === "boolean")
    return <Switch checked={shown === true} onChange={onChange} label={label} hint={hint} disabled={!item.editable} />;
  const named = (
    <span className="row">
      {label}
      {item.required && <Tag>{t.required}</Tag>}
    </span>
  );
  if (item.type === "choice")
    return (
      <Field label={named} hint={hint}>
        <SelectBox value={String(shown ?? "")} onValueChange={onChange} disabled={!item.editable}>
          {item.choices.map((choice) => (
            <option key={choice} value={choice}>
              {choice}
            </option>
          ))}
        </SelectBox>
      </Field>
    );
  const numeric = item.type === "integer" || item.type === "number";
  return (
    <Field label={named} hint={hint}>
      <Input
        dir={numeric || item.type === "secret" ? "ltr" : "auto"}
        className={item.type === "secret" ? "mono" : undefined}
        type={item.type === "secret" ? "password" : "text"}
        inputMode={numeric ? "decimal" : undefined}
        autoComplete="off"
        maxLength={numeric ? undefined : item.max_length}
        disabled={!item.editable}
        value={item.type === "secret" ? String(value ?? "") : String(shown ?? "")}
        onChange={(e) => onChange(numeric ? numberOf(e.target.value) : e.target.value)}
      />
    </Field>
  );
}

/** This month's use of a plugin that answers "Ask AI", against the limits set in Settings; nothing for the others. */
function MonthlyUse({ id }: { id: string }) {
  const t = useT(dict);
  const usage = useQuery({ queryKey: ["ask-ai", "usage"], queryFn: () => api.get<AskAiUsage[]>("/ask-ai/usage") });
  const found = usage.data?.find((one) => one.plugin === id);
  if (!found) return null;
  const n = (value: number) => value.toLocaleString(intlTag(getLocale()));
  return (
    <section className="card" aria-labelledby="ps-usage">
      <div className="card-head">
        <h3 id="ps-usage">{t.usage}</h3>
      </div>
      <div className="card-body stack-sm">
        <p>{t.questionsUsed(n(found.questions), n(found.questions_limit))}</p>
        <p>{t.tokensUsed(n(found.tokens), n(found.tokens_limit))}</p>
        <p className="small muted">{t.usageText}</p>
      </div>
    </section>
  );
}

export function PluginSettings({ id }: { id: string }) {
  const t = useT(dict);
  const toast = useToast();
  const key = ["plugin-settings", id];
  const path = `/plugins/${encodeURIComponent(id)}`;
  const page = useQuery({ queryKey: key, queryFn: () => api.get<PluginSettingsPage>(`${path}/settings`) });
  const projects = useProjects();
  const [draft, setDraft] = useState<Record<string, Value>>({});
  const refresh = [key, ["ask-ai"]];
  const save = useCall((settings: Record<string, Value>) => api.patch(`${path}/settings`, { settings }), refresh);
  const where = useCall((body: PluginSettingsPage["projects"]) => api.put(`${path}/projects`, body), refresh);
  const host = useCall(
    ({ name, ...body }: { name: string; approved: boolean; fingerprint: string }) =>
      api.put(`${path}/hosts/${encodeURIComponent(name)}`, body),
    refresh,
  );
  const failed = (error: unknown) => toast("error", t.notSaved, errorText(error));
  const back = (
    <Link to="/plugins/installed" className="row small muted">
      <ArrowLeft size={16} className="flip-rtl" /> {t.back}
    </Link>
  );
  if (page.error)
    return (
      <div className="stack">
        {back}
        <Callout tone="danger">{errorText(page.error)}</Callout>
      </div>
    );
  const found = page.data;
  if (!found) return <Skeleton height={240} />;
  const on = found.projects;
  const missing = found.settings.filter((item) => found.missing.includes(item.key)).map(settingLabel);
  const nameOf = (setting: string | null) => {
    const item = found.settings.find((one) => one.key === setting);
    return item ? settingLabel(item) : (setting ?? "");
  };
  return (
    <div className="stack" data-testid="plugin-settings">
      {back}
      <div className="row-wrap">
        <h2>{t.title(found.name)}</h2>
        <Tag tone={found.ready ? "positive" : "caution"}>{found.ready ? t.readyYes : t.readyNo}</Tag>
      </div>
      {!found.ready && (
        <Callout tone="warning">
          {missing.length ? t.missingText(missing.join(getLocale() === "ar" ? "، " : ", ")) : t.hostsMissing}
        </Callout>
      )}
      <section className="card" aria-labelledby="ps-settings">
        <div className="card-head">
          <h3 id="ps-settings">{t.settings}</h3>
        </div>
        <div className="card-body stack">
          {!found.settings.length && <p className="small muted">{t.none}</p>}
          {found.settings.map((item) => (
            <div key={item.key} className="stack-sm">
              <SettingField
                item={item}
                value={draft[item.key]}
                onChange={(value) => setDraft((d) => ({ ...d, [item.key]: value }))}
              />
              {item.type === "secret" && item.is_set && item.editable && (
                <div>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={save.isPending}
                    onClick={() =>
                      save.mutate(
                        { [item.key]: null },
                        { onSuccess: () => toast("success", t.removed), onError: failed },
                      )
                    }
                  >
                    {t.remove}
                  </Button>
                </div>
              )}
            </div>
          ))}
          {found.settings.length > 0 && (
            <div>
              <Button
                variant="primary"
                loading={save.isPending}
                disabled={!Object.keys(draft).length}
                onClick={() =>
                  save.mutate(draft, {
                    onSuccess: () => {
                      setDraft({});
                      toast("success", t.saved);
                    },
                    onError: failed,
                  })
                }
              >
                {t.save}
              </Button>
            </div>
          )}
        </div>
      </section>
      {found.hosts.length > 0 && (
        <section className="card" aria-labelledby="ps-hosts">
          <div className="card-head">
            <h3 id="ps-hosts">{t.hosts}</h3>
          </div>
          <div className="card-body stack">
            <p className="small muted">{t.hostsText}</p>
            <Callout tone="warning">{t.warning}</Callout>
            {found.hosts.map((one) => (
              <div key={one.name} className="row-wrap">
                <div className="stack-sm spacer" style={{ gap: 2 }}>
                  <span className="row-wrap">
                    <span className="mono" dir="ltr">
                      {one.host}
                      {one.port === 443 ? "" : `:${one.port}`}
                    </span>
                    <Tag tone={one.approved ? "positive" : "caution"}>{one.approved ? t.approved : t.waiting}</Tag>
                  </span>
                  <span className="small muted">{arabic(one.purpose, one.purpose_ar)}</span>
                  {one.secret && <span className="xsmall faint">{t.uses(nameOf(one.secret))}</span>}
                </div>
                <Button
                  size="sm"
                  variant={one.approved ? "ghost" : "primary"}
                  loading={host.isPending}
                  onClick={() =>
                    host.mutate(
                      { name: one.name, approved: !one.approved, fingerprint: one.fingerprint },
                      { onError: failed },
                    )
                  }
                >
                  {one.approved ? t.withdraw : t.approve}
                </Button>
              </div>
            ))}
          </div>
        </section>
      )}
      <MonthlyUse id={id} />
      <section className="card" aria-labelledby="ps-projects">
        <div className="card-head">
          <h3 id="ps-projects">{t.projects}</h3>
        </div>
        <div className="card-body stack">
          <p className="small muted">{t.projectsText}</p>
          <Switch
            checked={on.all}
            onChange={(all) => where.mutate({ ...on, all }, { onError: failed })}
            label={t.all}
            hint={t.allHint}
            disabled={where.isPending}
          />
          {projects.data && !projects.data.projects.length && <p className="small muted">{t.noProjects}</p>}
          {!on.all &&
            projects.data?.projects.map((project) => (
              <Switch
                key={project.id}
                checked={on.projects.includes(project.id)}
                disabled={where.isPending}
                label={<bdi>{project.name}</bdi>}
                onChange={(value) =>
                  where.mutate(
                    {
                      all: false,
                      projects: value ? [...on.projects, project.id] : on.projects.filter((one) => one !== project.id),
                    },
                    { onError: failed },
                  )
                }
              />
            ))}
        </div>
      </section>
    </div>
  );
}
