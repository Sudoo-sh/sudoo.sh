import { useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  CloudUpload,
  Gauge,
  SlidersHorizontal,
  Mail,
  Plug,
  Puzzle,
  RefreshCcw,
  RotateCcw,
  Send,
  ServerCog,
  Sparkles,
  Webhook,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useAlerts, useCall, useCapacity, usePlugins, useServer, useSettings } from "@/api/queries";
import { RESOURCE_KNOBS, type Server, type Setting, type Stage } from "@/api/types";
import { LicenceSettings } from "@/components/LicenceSettings";
import { MarketplaceSettings } from "@/components/Marketplace";
import { PlanSettings } from "@/components/PlanSettings";
import { PlanReadinessCard, ServerCostCard } from "@/components/PlanReadiness";
import { DockerNetworkingCheck } from "@/components/DockerNetworkingNotice";
import { KubernetesCard } from "@/components/KubernetesCard";
import { ManagedSubdomainsCard } from "@/components/ManagedSubdomainsCard";
import { TunnelSwitch } from "@/components/TunnelSwitch";
import { PlanCard, PremiumFeaturesCard, PremiumSlot } from "@/premium/components";
import { usePremium } from "@/premium/loader";
import { Page, PageHead, useCan, useMe, useSubCrumb } from "@/components/Shell";
import { SETTINGS_TOUR } from "@/lib/tour";
import { PROVIDER_GROUPS, shownForProvider } from "@/lib/offsite-providers";
import { Button, Callout, Skeleton, Switch, Tag } from "@/components/app/basics";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Input } from "@/components/ui/input";
import { SelectBox } from "@/components/app/select";
import { SettingRow } from "@/components/app/setting-row";
import { Modal, useToast } from "@/components/app/overlay";
import { TabInk } from "@/components/app/motion";
import { useLocale, useT } from "@/i18n";
import { useOdoo } from "@/lib/odoo";
import explainI18n from "@/i18n/explain";
import { ExplainSettingsFields } from "@/components/ExplainWithAi";
import { bytes } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import common from "@/i18n/common";
import words from "@/i18n/settings";
import salesWords from "@/i18n/sales";

import {
  Group,
  GroupId,
  KNOWN,
  MARKETPLACE_KEYS,
  PRIORITY_ROWS,
  STAGES,
  TABS,
  TAB_IDS,
  TabId,
  isLastOffer,
  keysOfTab,
  limitKey,
  maximumKey,
  priorityKey,
} from "./settings/definitions";

/** A group's title and explanation, in the language shown. */
function groupWords(t: (typeof words)["en"], group: Group): { title: string; text: string } {
  if (group.id.startsWith("webhook")) {
    const n = Number(group.id.slice(-1));
    return { title: t.webhook(n), text: n === 1 ? t.webhookFirst : t.webhookOther };
  }
  return t.groups[group.id as GroupId];
}

/** A setting's explanation: the server's on the English page, this page's own on the Arabic one when it has one. */
const describe = (t: (typeof words)["en"], locale: string, setting: Setting) =>
  (locale === "en" ? setting.description : t.descriptions[setting.key]) ?? setting.description;

type Value = string | number | boolean;

/** Which of the installed MCP plugins answers: a list, since its id is nothing to type. */
function McpPluginSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const t = useT(words).editor;
  const plugins = usePlugins();
  const found = (plugins.data ?? [])
    .filter((plugin) => plugin.type === "mcp")
    .sort((a, b) => a.name.localeCompare(b.name));
  return (
    <SelectBox value={value} onValueChange={onChange}>
      <option value="">{t.firstByName}</option>
      {found.map((plugin) => (
        <option key={plugin.id} value={plugin.id}>
          {found.some((other) => other !== plugin && other.name === plugin.name)
            ? `${plugin.name} (${plugin.id})`
            : plugin.name}
        </option>
      ))}
      {value && !found.some((plugin) => plugin.id === value) && (
        <option value={value}>{plugins.data ? t.notInstalled(value) : value}</option>
      )}
    </SelectBox>
  );
}

function Editor({
  setting,
  value,
  onChange,
  locked,
}: {
  setting: Setting;
  value: Value;
  onChange: (value: Value) => void;
  locked?: boolean;
}) {
  const t = useT(words);
  if (setting.secret)
    return (
      <Input
        type="password"
        autoComplete="new-password"
        placeholder={setting.value ? t.editor.secretSet : t.editor.secretNotSet}
        value={typeof value === "string" ? value : ""}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  const choices = t.choices[setting.key];
  if (choices)
    return (
      <SelectBox value={String(value)} onValueChange={(value) => onChange(value)}>
        {Object.entries(choices).map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </SelectBox>
    );
  if (setting.key === "mcp_plugin") return <McpPluginSelect value={String(value)} onChange={onChange} />;
  if (setting.key === "brand_color")
    return (
      <div className="row">
        <input
          type="color"
          aria-label={t.editor.pickColour}
          value={String(value)}
          onChange={(e) => onChange(e.target.value)}
          style={{
            width: 40,
            height: 36,
            padding: 2,
            border: "1px solid var(--hairline-strong)",
            borderRadius: 8,
            background: "var(--surface)",
          }}
        />
        <Input className="mono" dir="ltr" value={String(value)} onChange={(e) => onChange(e.target.value)} />
      </div>
    );
  if (setting.type === "boolean")
    return (
      <div style={{ justifySelf: "end" }}>
        <Switch checked={Boolean(value)} onChange={onChange} disabled={locked} />
      </div>
    );
  if (setting.type === "integer" || setting.type === "number")
    return (
      <Input
        className="tabular"
        type="number"
        min={setting.minimum ?? undefined}
        step={setting.type === "integer" ? 1 : "any"}
        value={String(value)}
        onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
      />
    );
  return <Input dir="auto" value={String(value)} onChange={(e) => onChange(e.target.value)} />;
}

function Section({
  title,
  text,
  icon,
  actions,
  children,
  tour,
}: {
  tour?: string;
  title: string;
  text: ReactNode;
  icon?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card">
      <div className="card-head" data-tour={tour}>
        {icon}
        <div className="spacer">
          <h2>{title}</h2>
          <div className="sub">{text}</div>
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}

function TestEmail({ onClose }: { onClose: () => void }) {
  const me = useMe();
  const toast = useToast();
  const [to, setTo] = useState(me.email ?? "");
  const [busy, setBusy] = useState(false);
  const t = useT(words).testEmail;
  const c = useT(common).common;
  const send = async () => {
    setBusy(true);
    try {
      await api.post("/settings/test-email", { to });
      toast("success", t.sent, t.check(to));
      onClose();
    } catch (error) {
      toast("error", t.notSent, errorText(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" icon={<Send />} loading={busy} disabled={!to} onClick={send}>
            {c.send}
          </Button>
        </>
      }
    >
      <Input type="email" dir="ltr" autoFocus value={to} onChange={(e) => setTo(e.target.value)} />
    </Modal>
  );
}

/** Sends a test alert with the saved settings: by e-mail to every alert recipient, or to one webhook. */
function useTestAlert() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const t = useT(words).testAlert;
  const send = async (target: "email" | 1 | 2 | 3, unsaved: boolean) => {
    const id = String(target);
    setBusy(id);
    try {
      const body = target === "email" ? { channel: "email" } : { channel: "webhook", webhook: target };
      const result = await api.post<{ sent_to?: string[]; status?: number }>("/alerts/test", body);
      const where =
        target === "email" ? t.to(result.sent_to?.join(", ") ?? "") : t.answered(target, String(result.status));
      toast("success", t.sent, where + (unsaved ? t.unsaved : ""));
    } catch (error) {
      toast("error", t.notSent, errorText(error));
    } finally {
      setBusy(null);
    }
  };
  return { busy, send };
}

/** The tabs as an accessible tablist: arrow keys, Home and End move between tabs and open them; the chosen tab is
 *  the only one in the Tab order. A dot marks a tab with unsaved changes, or one waiting for a restart. */
function TabList({
  tabs,
  tab,
  onSelect,
  marks,
}: {
  tabs: typeof TABS;
  tab: TabId;
  onSelect: (id: TabId) => void;
  marks: Record<string, { unsaved: number; restart: boolean }>;
}) {
  const list = useRef<HTMLDivElement>(null);
  const t = useT(words);
  const rtl = useLocale() === "ar";
  useEffect(() => {
    // on a narrow screen the tabs scroll sideways: keep the chosen one in view
    const chosen = list.current?.querySelector<HTMLElement>('[aria-selected="true"]');
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    chosen?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [tab]);
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const index = tabs.findIndex((t) => t.id === tab);
    // the arrow keys follow the reading direction: in Arabic the next tab is on the left
    const forward = rtl ? "ArrowLeft" : "ArrowRight";
    const backward = rtl ? "ArrowRight" : "ArrowLeft";
    const next =
      event.key === forward
        ? (index + 1) % tabs.length
        : event.key === backward
          ? (index - 1 + tabs.length) % tabs.length
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? tabs.length - 1
              : null;
    if (next === null) return;
    event.preventDefault();
    onSelect(tabs[next]!.id);
    list.current?.querySelector<HTMLElement>(`#settings-tab-${tabs[next]!.id}`)?.focus();
  };
  return (
    <div
      className="tabs settings-tabs"
      data-tour="settings-tabs"
      role="tablist"
      aria-label={t.tabsLabel}
      ref={list}
      onKeyDown={move}
    >
      {tabs.map((item) => {
        const mark = marks[item.id];
        const state = [mark?.unsaved ? t.tabState.unsaved(mark.unsaved) : "", mark?.restart ? t.tabState.restart : ""]
          .filter(Boolean)
          .join(t.saveBar.separator);
        return (
          <button
            key={item.id}
            id={`settings-tab-${item.id}`}
            role="tab"
            type="button"
            aria-selected={item.id === tab}
            aria-controls={`settings-panel-${item.id}`}
            tabIndex={item.id === tab ? 0 : -1}
            className={item.id === tab ? "active" : ""}
            title={state || undefined}
            onClick={() => onSelect(item.id)}
          >
            {t.tabs[item.id]}
            <span
              className={`tab-mark ${mark?.unsaved ? "unsaved" : mark?.restart ? "restart" : ""}`}
              aria-hidden="true"
            />
            {state && (
              <span className="sr-only">
                {t.saveBar.separator}
                {state}
              </span>
            )}
          </button>
        );
      })}
      <TabInk />
    </div>
  );
}

/** Settings, Addresses and domains: how people reach this server now, and what a change of EXPOSURE does. */
function ExposureNotice({ saved, chosen }: { saved: string; chosen: string }) {
  const t = useT(words);
  const server = useServer().data;
  const now = server?.public_address;
  const label = (mode: string) => t.choices.exposure?.[mode] ?? mode;
  const certificate = now?.status ? t.exposure.certificate[now.status] : "";
  const target = chosen === "cloudflare-quick" ? "tunnel" : chosen;
  return (
    <div className="card-body stack-sm">
      <p className="small muted">
        {t.exposure.now(
          label(saved),
          server?.panel_url ? (
            <bdi dir="ltr" className="mono">
              {server.panel_url}
            </bdi>
          ) : (
            t.exposure.noAddress
          ),
        )}
      </p>
      {certificate && (
        <p className="small muted">
          {certificate} {now?.reason && <bdi>{now.reason}</bdi>}
        </p>
      )}
      <ManagedPanelName address={now} />
      {chosen !== saved && t.exposure.to[target] && (
        <Callout tone="warning">
          <div className="stack-sm">
            <span>
              <strong>{t.exposure.change}</strong> {t.exposure.to[target]}
            </span>
            <span>{t.exposure.keepOpen}</span>
          </div>
        </Callout>
      )}
    </div>
  );
}

/** Settings, Addresses and domains: the panel's own managed name from Sudoo.sh, when it has or wants one. */
function ManagedPanelName({ address }: { address: NonNullable<Server["public_address"]> | undefined }) {
  const t = useT(words).exposure.managedName;
  const managed = address?.managed_name;
  if (!managed || !managed.wanted) return null;
  let text: ReactNode;
  if (managed.hostname)
    text = t.serving(
      <bdi dir="ltr" className="mono">
        {managed.hostname}
      </bdi>,
    );
  else if (managed.error)
    text = (
      <>
        {t.failed} <bdi>{managed.error}</bdi>
      </>
    );
  else if (managed.checked_at && !managed.offered) text = t.notOffered;
  else text = t.waiting;
  return <p className="small muted">{text}</p>;
}

/** One cell of a resources table: the setting's editor, named for screen readers by its row and its stage. */
function Cell({
  setting,
  value,
  label,
  onChange,
}: {
  setting: Setting | undefined;
  value: Value;
  label: string;
  onChange: (value: Value) => void;
}) {
  if (!setting) return <TableCell />;
  const number = setting.type === "integer" || setting.type === "number";
  return (
    <TableCell>
      <Input
        className="tabular"
        dir="ltr"
        aria-label={label}
        type={number ? "number" : "text"}
        min={setting.minimum ?? undefined}
        step={setting.type === "integer" ? 1 : "any"}
        value={String(value)}
        onChange={(e) => onChange(number ? (e.target.value === "" ? "" : Number(e.target.value)) : e.target.value)}
      />
    </TableCell>
  );
}

/** Settings, Resources: the priority weights of each stage and the default limits of each stage, as two tables. */
function ResourceSettings({
  byKey,
  draft,
  onChange,
}: {
  byKey: Record<string, Setting>;
  draft: Record<string, Value>;
  onChange: (key: string, value: Value) => void;
}) {
  const t = useT(words);
  const r = t.resources;
  const c = useT(common);
  const capacity = useCapacity();
  const valueOf = (key: string): Value => (key in draft ? draft[key]! : ((byKey[key]?.value as Value) ?? ""));
  const table = (
    rows: readonly string[],
    keyOf: (row: string, stage: Stage) => string,
    extra?: (row: string) => string,
  ) => (
    <Table className="resources-table">
      <TableHeader>
        <TableRow>
          <TableHead>{r.knob}</TableHead>
          {STAGES.map((stage) => (
            <TableHead key={stage}>{c.stages[stage]?.label ?? stage}</TableHead>
          ))}
          {extra && <TableHead title={r.maximumText}>{r.maximum}</TableHead>}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row) => {
          const words = r.rows[row as keyof typeof r.rows];
          return (
            <TableRow key={row}>
              <TableHead scope="row">
                <div>{words.label}</div>
                <div className="small faint">{words.hint}</div>
              </TableHead>
              {STAGES.map((stage) => {
                const key = keyOf(row, stage);
                return (
                  <Cell
                    key={stage}
                    setting={byKey[key]}
                    value={valueOf(key)}
                    label={r.cell(words.label, c.stages[stage]?.label ?? stage)}
                    onChange={(v) => onChange(key, v)}
                  />
                );
              })}
              {extra && (
                <Cell
                  setting={byKey[extra(row)]}
                  value={valueOf(extra(row))}
                  label={r.cell(words.label, r.maximum)}
                  onChange={(v) => onChange(extra(row), v)}
                />
              )}
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
  const reserved = capacity?.reservations?.total_bytes;
  const usable = capacity?.memory.usable_bytes;
  return (
    <>
      <Section title={r.priorityTitle} text={r.priorityText} icon={<Gauge />}>
        {table(PRIORITY_ROWS, priorityKey)}
        {reserved != null && usable != null && (
          <div className="card-body stack-sm">
            <p className="small muted">{r.reserved(bytes(reserved), bytes(usable))}</p>
            {reserved > usable && <Callout tone="warning">{r.overReserved}</Callout>}
          </div>
        )}
      </Section>
      <Section title={r.defaultsTitle} text={r.defaultsText} icon={<SlidersHorizontal />}>
        {table(RESOURCE_KNOBS, limitKey, maximumKey)}
        <div className="card-body">
          <p className="small muted">{r.maximumText}</p>
        </div>
      </Section>
    </>
  );
}

export function SettingsPage() {
  const me = useMe();
  const can = useCan();
  const selling = useT(salesWords).orders;
  const explainWords = useT(explainI18n).settings;
  const { data: settings, isPending } = useSettings();
  const { data: alerts } = useAlerts(can("audit.view"));
  // the standing alert of the bell, shown here too: the page is where the password is changed
  const defaultPassword = (alerts ?? []).some((a) => a.type === "default_admin_password");
  const [flash, setFlash] = useState<string | null>(null);
  const toast = useToast();
  const client = useQueryClient();
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab") ?? "";
  // where Odoo is switched off and nothing of it exists, the server leaves out what is only for Odoo
  const odooShown = useOdoo().shown;
  const tabs = TABS.filter((each) => odooShown || each.id !== "odoo");
  const tab: TabId = TAB_IDS.has(asked) && tabs.some((each) => each.id === asked) ? (asked as TabId) : "general";
  const [draft, setDraft] = useState<Record<string, Value>>({});
  const [testing, setTesting] = useState(false);
  const testAlert = useTestAlert();
  const [restarting, setRestarting] = useState(false);
  const t = useT(words);
  const all = useT(common);
  const locale = useLocale();
  // the settings of off-site copies show while the premium off-site package runs (they are kept either way)
  const offsiteRuns = usePremium().data?.packages.some((p) => p.id === "offsite" && p.status === "active") ?? false;
  const byKey = useMemo(() => Object.fromEntries((settings ?? []).map((s) => [s.key, s])), [settings]);
  const dirty = Object.keys(draft).filter(
    (k) => byKey[k] && (byKey[k]!.secret ? draft[k] !== "" : draft[k] !== byKey[k]!.value),
  );
  // a change of one of the security settings needs "Confirm it's you": the server asks for it and the shared dialog
  // opens by itself, then the change is sent again (api/client.ts)
  const save = useCall(
    (values: Record<string, Value>) => api.patch<Setting[]>("/settings", values),
    [keys.settings, keys.session, ["frameworks"]],
  );
  const reset = useCall(
    (key: string) => api.del(`/settings/${pathPart(key)}`),
    [keys.settings, keys.session, ["frameworks"]],
  );
  const pending = (settings ?? []).some((s) => s.pending_restart);
  // a setting the page does not place yet still shows, under Advanced
  const other = (settings ?? []).filter((s) => s.applies !== "env" && !KNOWN.has(s.key)).map((s) => s.key);
  const marks = Object.fromEntries(
    TABS.map((t) => {
      const keysOf = keysOfTab(t, other);
      return [
        t.id,
        {
          unsaved: dirty.filter((k) => keysOf.includes(k)).length,
          restart: keysOf.some((k) => byKey[k]?.pending_restart),
        },
      ];
    }),
  );
  const dirtyTabs = TABS.filter((tab) => marks[tab.id]!.unsaved > 0).map((tab) => t.tabs[tab.id]);

  // the content of a tab comes in only when the visitor moves between tabs (opening the page has its own transition)
  const [moved, setMoved] = useState(false);
  const select = (id: TabId) => {
    if (id === tab) return;
    setMoved(true);
    const next = new URLSearchParams(params);
    if (id === "general") next.delete("tab");
    else next.set("tab", id);
    // no page transition: the title and the tabs stay still, only the tab's content comes in (.tab-enter)
    setParams(next, { preventScrollReset: true });
  };

  const submit = () =>
    save.mutate(Object.fromEntries(dirty.map((k) => [k, draft[k]!])), {
      onSuccess: (done) => {
        if (done === null) return; // the check was closed: nothing was saved
        setDraft({});
        toast("success", t.saved);
      },
      onError: (error) => toast("error", t.notSaved, errorText(error)),
    });

  const restart = async () => {
    setRestarting(true);
    try {
      await api.post("/server/restart");
      toast("info", t.restarting, t.restartingText);
      setTimeout(async () => {
        for (let i = 0; i < 30; i++) {
          if (
            await fetch("/healthz")
              .then((r) => r.ok)
              .catch(() => false)
          )
            break;
          await new Promise((r) => setTimeout(r, 1000));
        }
        await client.invalidateQueries();
        setRestarting(false);
        toast("success", t.restarted);
      }, 2500);
    } catch (error) {
      setRestarting(false);
      toast("error", t.notRestarted, errorText(error));
    }
  };

  // a "focus" parameter (the bell's default-password alert, or the notice on this page) scrolls to the field
  // and flashes it, then leaves the address bar clean
  useEffect(() => {
    const key = params.get("focus");
    if (!key || !byKey[key]) return;
    const element = document.getElementById(`setting-${key}`);
    if (!element) return;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    element.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
    element.querySelector<HTMLElement>("input, select, button")?.focus({ preventScroll: true });
    setFlash(key);
    const next = new URLSearchParams(params);
    next.delete("focus");
    setParams(next, { preventScrollReset: true, replace: true });
    const timer = setTimeout(() => setFlash(null), 2400);
    return () => clearTimeout(timer);
  }, [params, byKey, setParams]);

  const goToPasswordField = () => {
    setMoved(true);
    const next = new URLSearchParams(params);
    next.set("tab", "instances");
    next.set("focus", "odoo_admin_password");
    setParams(next, { preventScrollReset: true });
  };
  // settings whose value in .env is wrong: the panel uses their default and says which, so they can be fixed
  const invalid = (settings ?? []).filter((s) => s.problem);
  const goToSetting = (key: string) => {
    setMoved(true);
    const next = new URLSearchParams(params);
    const owner = TABS.find((each) => keysOfTab(each, other).includes(key))?.id ?? "advanced";
    if (owner === "general") next.delete("tab");
    else next.set("tab", owner);
    next.set("focus", key);
    setParams(next, { preventScrollReset: true });
  };

  const rows = (keysOf: string[]) =>
    keysOf.map((key) => {
      const setting = byKey[key];
      if (!setting) return null;
      const value = key in draft ? draft[key]! : setting.secret ? "" : setting.value;
      const locked = isLastOffer(key, (each) => Boolean(draft[each] ?? byKey[each]?.value));
      return (
        <SettingRow
          className={flash === key ? "flash" : undefined}
          key={key}
          id={`setting-${key}`}
          idBase={`setting-${key}`}
          name={t.titles[key] ?? key}
          tags={
            <>
              {setting.secret && (
                <Tag tone={setting.value ? "positive" : undefined}>{setting.value ? t.tags.set : t.tags.notSet}</Tag>
              )}
              {setting.pending_restart ? (
                <Tag tone="caution">{t.tags.afterRestart}</Tag>
              ) : (
                setting.applies === "restart" && <Tag>{t.tags.plugin}</Tag>
              )}
            </>
          }
          description={[describe(t, locale, setting) ?? "", locked && t.lastOffer[key]]}
          more={
            <>
              {setting.problem && (
                <Callout tone="warning">
                  {t.invalid.row(
                    setting.invalid_value === null ? null : (
                      <bdi key="value">{setting.invalid_value || t.env.empty}</bdi>
                    ),
                    setting.problem,
                  )}
                </Callout>
              )}
              <div className="env">
                <span dir="ltr">{setting.env}</span>
                {setting.changed_in_panel && !setting.secret && (
                  <span>
                    · <span dir="ltr">.env</span>{" "}
                    {String(setting.env_value) ? <bdi>{String(setting.env_value)}</bdi> : t.env.empty}
                  </span>
                )}
                {setting.changed_in_panel && (
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={<RotateCcw />}
                    style={{ height: 24 }}
                    loading={reset.isPending && reset.variables === key}
                    onClick={() =>
                      reset.mutate(key, {
                        onSuccess: (done) => done !== null && toast("success", t.env.backToEnv(t.titles[key] ?? key)),
                      })
                    }
                  >
                    {t.env.useEnv}
                  </Button>
                )}
              </div>
            </>
          }
        >
          <Editor
            setting={setting}
            value={value}
            onChange={(v) => setDraft((d) => ({ ...d, [key]: v }))}
            locked={locked}
          />
        </SettingRow>
      );
    });

  const current = TABS.find((t) => t.id === tab)!;
  useSubCrumb(t.tabs[tab]);
  return (
    <Page>
      <PageHead title={t.title} tour={SETTINGS_TOUR}>
        {t.lead(<code key="env">.env</code>)}
      </PageHead>
      {isPending ? (
        <Skeleton height={400} />
      ) : (
        <>
          {pending && (
            <Callout tone="warning">
              <div className="row-wrap">
                <span className="spacer">{t.pending}</span>
                <Button size="sm" variant="primary" icon={<RefreshCcw />} loading={restarting} onClick={restart}>
                  {t.restart}
                </Button>
              </div>
            </Callout>
          )}
          {invalid.length > 0 && (
            <Callout tone="warning">
              <div className="stack" style={{ gap: 6 }}>
                <span>{t.invalid.notice(invalid.length)}</span>
                <div className="row-wrap">
                  {invalid.map((s) => (
                    <Button key={s.key} size="sm" onClick={() => goToSetting(s.key)}>
                      <span dir="ltr">{s.env}</span>
                    </Button>
                  ))}
                </div>
              </div>
            </Callout>
          )}
          {defaultPassword && (
            <Callout tone="warning">
              <div className="row-wrap">
                <span className="spacer">{t.defaultPassword.notice}</span>
                <Button size="sm" onClick={goToPasswordField}>
                  {t.defaultPassword.goToField}
                </Button>
              </div>
            </Callout>
          )}
          <TabList tabs={tabs} tab={tab} onSelect={select} marks={marks} />
          {can("orders.manage") && (
            <nav className="row-wrap" aria-label={selling.configuration}>
              <Button asChild variant="ghost" size="sm">
                <Link to="/settings/company">{selling.companySettings}</Link>
              </Button>
              {tab === "sales" && (
                <Button asChild variant="ghost" size="sm">
                  <Link to="/settings/selling/approval-layers">{selling.layers.title}</Link>
                </Button>
              )}
            </nav>
          )}
          <div
            className={moved ? "tab-enter stack" : "stack"}
            key={tab}
            id={`settings-panel-${tab}`}
            role="tabpanel"
            aria-labelledby={`settings-tab-${tab}`}
          >
            {current.groups
              .filter((group) => !group.id.startsWith("offsite") || offsiteRuns)
              .filter((group) =>
                shownForProvider(group.id, String(draft.offsite_provider ?? byKey.offsite_provider?.value ?? "s3")),
              )
              .map((group, index) => (
                <Section
                  key={group.id}
                  tour={index === 0 ? "settings-section" : undefined}
                  {...groupWords(t, group)}
                  icon={
                    group.id === "email" ? (
                      <Mail />
                    ) : group.id === "offsiteStorage" || group.id in PROVIDER_GROUPS ? (
                      <CloudUpload />
                    ) : group.test === "email" ? (
                      <Bell />
                    ) : group.test ? (
                      <Webhook />
                    ) : undefined
                  }
                  actions={
                    group.id === "email" ? (
                      <div className="row">
                        {me.permissions.includes("mail.manage") && (
                          <Button asChild variant="ghost" size="sm">
                            <Link to="/email-templates" viewTransition>
                              {t.testEmail.texts}
                            </Link>
                          </Button>
                        )}
                        <Button size="sm" icon={<Send />} onClick={() => setTesting(true)}>
                          {t.testEmail.open}
                        </Button>
                      </div>
                    ) : group.test ? (
                      <Button
                        size="sm"
                        icon={<Send />}
                        loading={testAlert.busy === String(group.test)}
                        onClick={() =>
                          testAlert.send(
                            group.test!,
                            group.keys.some((k) => dirty.includes(k)),
                          )
                        }
                      >
                        {t.testAlert.send}
                      </Button>
                    ) : undefined
                  }
                >
                  {rows(group.keys)}
                  {group.id === "publicAddress" && byKey.exposure && (
                    <ExposureNotice
                      saved={String(byKey.exposure.value)}
                      chosen={String(draft.exposure ?? byKey.exposure.value)}
                    />
                  )}
                </Section>
              ))}
            {tab === "resources" && (
              <ResourceSettings
                byKey={byKey}
                draft={draft}
                onChange={(key, v) => setDraft((d) => ({ ...d, [key]: v }))}
              />
            )}
            {tab === "backups" && <PremiumSlot name="settings.offsite" props={{ dirty }} />}
            {tab === "domains" && <TunnelSwitch />}
            {tab === "domains" && <ManagedSubdomainsCard />}
            {tab === "servers" && can("settings.manage") && <DockerNetworkingCheck />}
            {tab === "servers" && <KubernetesCard />}
            {tab === "marketplace" && (
              <Section
                title={t.marketplace.title}
                text={t.marketplace.text}
                icon={<Puzzle />}
                actions={
                  <Button asChild size="sm">
                    <Link to="/plugins" viewTransition>
                      {t.marketplace.open}
                    </Link>
                  </Button>
                }
              >
                {rows(MARKETPLACE_KEYS)}
                <MarketplaceSettings />
              </Section>
            )}
            {tab === "plan" && (
              <>
                <PlanSettings />
                <PlanReadinessCard />
                <ServerCostCard />
                <PremiumFeaturesCard />
              </>
            )}
            {tab === "support" && <PremiumSlot name="settings.support" fallback={<PlanCard id="support" />} />}
            {tab === "about" && (
              <LicenceSettings>{rows(["licence_required_version", "link_deadline_days"])}</LicenceSettings>
            )}
            {tab === "advanced" && (
              <>
                <Section title={explainWords.title} text={explainWords.text} icon={<Sparkles />}>
                  <ExplainSettingsFields />
                </Section>
                {other.length > 0 && (
                  <Section title={t.other.title} text={t.other.text}>
                    {rows(other)}
                  </Section>
                )}
                <Section
                  title={t.restart}
                  icon={<Plug />}
                  text={t.restartSection}
                  actions={
                    <Button
                      size="sm"
                      variant={pending ? "primary" : "default"}
                      icon={<RefreshCcw />}
                      loading={restarting}
                      onClick={restart}
                    >
                      {t.restart}
                    </Button>
                  }
                >
                  {null}
                </Section>
                <Section
                  title={t.server.title}
                  text={<>{t.server.text(<code key="p">/opt/odoo/manager/.env</code>)}</>}
                  icon={<ServerCog />}
                >
                  <Table>
                    <TableBody>
                      {(settings ?? [])
                        .filter((s) => s.applies === "env")
                        .map((s) => (
                          <TableRow key={s.key}>
                            <TableCell className="mono small nowrap" dir="ltr">
                              {s.env}
                            </TableCell>
                            <TableCell className="mono small">
                              {String(s.value) ? (
                                <bdi dir="ltr">{String(s.value)}</bdi>
                              ) : (
                                <span className="faint">{t.env.empty}</span>
                              )}
                            </TableCell>
                            <TableCell className="small muted">{describe(t, locale, s)}</TableCell>
                          </TableRow>
                        ))}
                    </TableBody>
                  </Table>
                </Section>
              </>
            )}
          </div>
          {dirty.length > 0 && (
            <div className="save-bar">
              <span className="spacer">
                {t.saveBar.unsaved(dirty.length)}
                <span className="count">{t.saveBar.in(dirtyTabs.join(t.saveBar.separator))}</span>
              </span>
              <Button variant="ghost" onClick={() => setDraft({})}>
                {t.saveBar.discard}
              </Button>
              <Button variant="primary" loading={save.isPending} onClick={submit}>
                {all.common.save}
              </Button>
            </div>
          )}
        </>
      )}
      {testing && <TestEmail onClose={() => setTesting(false)} />}
    </Page>
  );
}
