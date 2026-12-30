// Plugins: the marketplace's catalogue, the installed plugins (versions, updates, licences) and the purchases of
// this server. Installing is one click for a free plugin, on its card: a job downloads and verifies the package, the
// card shows how far it is, and the backend restarts on its own (components/PluginWork.tsx). Buying opens a checkout session: the account owner
// pays on app.sudoo.sh in another tab, this page follows it and installs once paid. The panel never charges anything
// and never shows a plugin's code.

import { useQueryClient } from "@tanstack/react-query";
import {
  Check,
  ExternalLink,
  FileDown,
  MapPin,
  Puzzle,
  Receipt,
  Search,
  ShoppingBag,
  Star,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, useNavigate, useParams } from "react-router";
import { api, ApiError, errorText } from "@/api/client";
import {
  keys,
  useBilling,
  useCatalog,
  useCatalogPlugin,
  useCategories,
  useMarketplace,
  usePlugins,
  usePurchases,
  useReceipts,
  useRecommendations,
  useVisualEffects,
} from "@/api/queries";
import type { CatalogPlugin, CheckoutSession, InstalledPlugin, Job, PricePlan } from "@/api/types";
import { Monogram } from "@/components/InstanceCard";
import { LinkForm, marketplaceProblem, PublisherBadge } from "@/components/Marketplace";
import { PluginSettings } from "@/components/PluginSettings";
import { PluginWorkProvider, usePluginWork, WorkButton } from "@/components/PluginWork";
import { Page, PageHead, useCan } from "@/components/Shell";
import { PLUGINS_TOUR } from "@/lib/tour";
import { ColoursTab } from "./Colours";
import { EffectsTab } from "./Effects";
import {
  ActionsHead,
  Button,
  Callout,
  Empty,
  Field,
  MarkSpinner,
  Segmented,
  Skeleton,
  Status,
  Tag,
} from "@/components/app/basics";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Input } from "@/components/ui/input";
import { SelectBox } from "@/components/app/select";
import { Menu, MenuItem, MenuSeparator, Modal, useToast } from "@/components/app/overlay";
import { RowMenu, type RowItems } from "@/components/app/row-menu";
import { getLocale, useT, words } from "@/i18n";
import common from "@/i18n/common";
import settingsWords from "@/i18n/plugin-settings";
import dict from "@/i18n/plugins";
import effectWords from "@/i18n/visual-effects";
import { ago, day, dayOfYear, money, number } from "@/lib/format";
import { useReducedMotion } from "@/lib/motion";
import { pathPart } from "@/lib/path-part";
import {
  cardState,
  effectNote,
  suggested,
  underWay,
  worthSuggesting,
  type CardState,
  type Verb,
  isData,
} from "@/lib/plugin-work";
import { waitForBackend } from "@/lib/restart";
import { useVisualEffect } from "@/lib/visual-effects";
import { useTilt } from "@/components/app/effects";
import { webAddress } from "@/lib/safe-path";

/** An amount without ".00" when it is whole: 10000, "usd" -> "$100". */
function price(cents: number, currency: string) {
  const text = money(cents, currency);
  return cents % 100 === 0 ? text.replace(/[.,]00(?=\D*$)/, "") : text;
}

/** "$100/year · $8.33/month · save 17%", "$250 once, no renewal", "$30 for 90 days · $10.15/month". */
export function planPrice(plan: PricePlan) {
  const t = words(dict).price;
  const parts: string[] = [];
  if (plan.kind === "one_time" || plan.perpetual) return t.onceNoRenewal(price(plan.price_cents, plan.currency));
  if (plan.kind === "fixed_term")
    parts.push(t.forDays(price(plan.price_cents, plan.currency), String(plan.period_days ?? "?")));
  else
    parts.push(
      plan.kind === "yearly"
        ? t.perYear(price(plan.price_cents, plan.currency))
        : t.perMonth(price(plan.price_cents, plan.currency)),
    );
  if (plan.kind !== "monthly" && plan.monthly_equivalent_cents != null)
    parts.push(t.perMonth(money(plan.monthly_equivalent_cents, plan.currency)));
  if (plan.savings_percent) parts.push(t.save(plan.savings_percent));
  return parts.join(" · ");
}

/** Free, or the cheapest plan (the hub lists plans cheapest first). */
function priceOf(plugin: Pick<CatalogPlugin, "tier"> & { plans?: PricePlan[] }) {
  const t = words(dict).price;
  if (plugin.tier === "free") return t.free;
  const plan = plugin.plans?.[0];
  if (!plan) return t.paid;
  const amount = price(plan.price_cents, plan.currency);
  if (plan.perpetual) return t.once(amount);
  return plan.kind === "yearly"
    ? t.perYear(amount)
    : plan.kind === "fixed_term"
      ? t.perDays(amount, String(plan.period_days ?? "?"))
      : t.perMonth(amount);
}

/** The plugin's icon (through the panel), or its monogram. */
function PluginIcon({ plugin, large }: { plugin: { name: string; icon_url?: string | null }; large?: boolean }) {
  const [broken, setBroken] = useState(false);
  if (!plugin.icon_url || broken) return <Monogram name={plugin.name} large={large} />;
  return (
    <img
      className={`plugin-icon ${large ? "lg" : ""}`}
      src={plugin.icon_url}
      alt=""
      loading="lazy"
      onError={() => setBroken(true)}
    />
  );
}

/** "Made for your country", or the countries a plugin is made for. */
function Countries({ plugin }: { plugin: { countries?: string[]; local?: boolean | null } }) {
  const t = useT(dict);
  if (plugin.local)
    return (
      <Tag tone="accent" icon={<MapPin />}>
        {t.madeForYou}
      </Tag>
    );
  if (!plugin.countries?.length) return null;
  const shown =
    plugin.countries.slice(0, 3).join(", ") + (plugin.countries.length > 3 ? ` +${plugin.countries.length - 3}` : "");
  return <Tag icon={<MapPin />}>{shown}</Tag>;
}

/** A new key for each press of Buy; the same key is sent again if that one request is retried. */
function newIdempotencyKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(18));
  return btoa(String.fromCharCode(...bytes))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

const reasonText = (reason: string | null) =>
  reason ? (words(dict).reasons[reason] ?? reason.replace(/_/g, " ")) : "";

// ---------------------------------------------------------------- catalogue

/** An announced plugin in the reader's language: the marketplace gives those an Arabic name and text. */
function announcedText(plugin: CatalogPlugin): CatalogPlugin {
  if (plugin.action !== "coming_soon" || getLocale() !== "ar") return plugin;
  return {
    ...plugin,
    name: plugin.name_ar || plugin.name,
    description: plugin.description_ar || plugin.description,
  };
}

/** Installing, buying, turning on: what a plugin's button does. Buying asks for a plan first, in the plugin's own
 *  window (`onOpen`). */
function PluginAction({
  plugin,
  installed,
  onOpen,
  primary,
}: {
  plugin: CatalogPlugin;
  installed?: InstalledPlugin;
  onOpen: () => void;
  primary?: boolean;
}) {
  const t = useT(dict);
  const manage = useCan()("settings.manage");
  const { works, start, turn, details } = usePluginWork();
  const work = works[plugin.id];
  const state = cardState(plugin, installed, work);
  if (state === "coming_soon") return <Tag tone="accent">{t.actionTags.coming_soon}</Tag>;
  if (state === "incompatible") return <Tag tone="caution">{t.actionTags.incompatible}</Tag>;
  if (state === "installed" || !manage)
    return installed || plugin.installed_version ? (
      <Tag tone="positive" icon={<Check />}>
        {t.card.installed}
      </Tag>
    ) : state === "renew" ? (
      <Tag tone="caution">{t.actionTags.renew}</Tag>
    ) : null;
  if (state === "restarting" && !work)
    return (
      <span className="row small muted">
        <MarkSpinner /> {t.card.restarting}
      </span>
    );
  const data = isData(plugin.type);
  const install = (verb: Verb) =>
    void start(plugin, verb, () =>
      // the one press that installs an effect or colours also turns it on; an update leaves it as it was
      api.post<Job>("/plugins", { id: plugin.id, ...(data && !installed && { turn_on: true }) }),
    );
  const press: Partial<Record<CardState, () => void>> = {
    failed: () => install(work?.verb === "updated" ? "updated" : "installed"),
    turn_on: () => (installed ? void turn(plugin, true) : install("installed")),
    turn_off: () => void turn(plugin, false),
    update: () => install("updated"),
    buy: onOpen,
    renew: onOpen,
  };
  const label = state in t.card.actions ? t.card.actions[state]! : t.card.actions.install!;
  return (
    <>
      {state === "failed" && work?.job && (
        <Button size="sm" variant="ghost" onClick={() => details(work.job!)}>
          {t.work.details}
        </Button>
      )}
      <WorkButton
        plugin={plugin}
        label={label}
        variant={primary && state !== "turn_off" ? "primary" : undefined}
        accent={!primary && state !== "turn_off" && state !== "update"}
        onPress={press[state] ?? (() => install("installed"))}
      />
    </>
  );
}

/** What the card says: what the plugin does (`text`) or, in its place so that the card keeps its height, the restart
 *  that comes, or why an effect that is on is not seen here. */
function CardText({ plugin, installed, text }: { plugin: CatalogPlugin; installed?: InstalledPlugin; text: string }) {
  const t = useT(dict);
  const effects = useT(effectWords);
  const work = usePluginWork().works[plugin.id];
  const { choice } = useVisualEffect();
  const reduced = useReducedMotion();
  const on = plugin.type === "effect" && !!installed?.enabled;
  const { data } = useVisualEffects(on);
  if (work?.stage === "running" && work.restarts) return <p className="pc-text pc-note">{t.card.restarts}</p>;
  if (work?.stage === "restarting" || (!work && installed?.restart_pending))
    return <p className="pc-text pc-note">{t.card.comesBack}</p>;
  if (work?.stage === "failed")
    return <p className="pc-text pc-note failed">{t.work.notDone[work.verb](plugin.name)}</p>;
  const item = data?.items.find((one) => one.id === plugin.id);
  const note = on ? effectNote(item, choice, reduced) : null;
  if (!note) return <p className="pc-text">{text}</p>;
  const dates = item?.effect?.dates;
  return (
    <p className="pc-text pc-note">
      {note === "out_of_season" && dates
        ? effects.note.season(dayOfYear(dates.from), dayOfYear(dates.to))
        : effects.note[note]}
    </p>
  );
}

/** A plugin of the store. Its name opens the plugin's window and covers the whole card (.pc-open::after); the button
 *  lies above it. The card leans a little towards the pointer while the catalogue is browsed (useTilt). */
export function PluginCard({
  plugin,
  installed,
  onOpen,
  why,
  tour,
}: {
  plugin: CatalogPlugin;
  installed?: InstalledPlugin;
  onOpen: () => void;
  /** why it is suggested, instead of what it does */
  why?: string;
  tour?: string;
}) {
  const t = useT(dict);
  const tilt = useTilt<HTMLElement>();
  return (
    <article ref={tilt} className="card link plugin-card" data-plugin-card={plugin.id} data-tour={tour}>
      <div className="pc-head">
        <PluginIcon plugin={plugin} />
        <div className="pc-titles">
          <h3 className="pc-name">
            <button type="button" className="pc-open" aria-haspopup="dialog" onClick={onOpen}>
              <bdi className="truncate">{plugin.name}</bdi>
            </button>
          </h3>
          <PublisherBadge publisher={plugin.publisher} />
        </div>
      </div>
      <CardText plugin={plugin} installed={installed} text={why ?? plugin.description} />
      {plugin.action !== "coming_soon" && !why && (
        <p className="pc-meta">
          <span className="row">
            <Star /> {plugin.rating_count ? number(plugin.avg_rating, 1) : "—"}
          </span>
          <span>{t.installs(plugin.install_count, number(plugin.install_count))}</span>
        </p>
      )}
      <div className="pc-foot">
        {plugin.action !== "coming_soon" && (
          <Tag tone={plugin.tier === "free" ? "positive" : undefined}>{priceOf(plugin)}</Tag>
        )}
        <Countries plugin={plugin} />
        <span className="spacer" />
        <div className="pc-action">
          <PluginAction plugin={plugin} installed={installed} onOpen={onOpen} />
        </div>
      </div>
    </article>
  );
}

function PluginSheet({
  plugin,
  installed,
  onClose,
}: {
  plugin: CatalogPlugin;
  installed?: InstalledPlugin;
  onClose: () => void;
}) {
  const { data: detail } = useCatalogPlugin(plugin.id);
  const all = useT(dict);
  const t = all.sheet;
  const c = useT(common).common;
  const can = useCan();
  const manage = can("settings.manage");
  const paid = plugin.tier === "paid" && (plugin.action === "buy" || plugin.action === "renew");
  const plans = plugin.plans?.length ? plugin.plans : (detail?.plans ?? []);
  const { data: billing, error: billingError } = useBilling(manage && paid);
  const toast = useToast();
  const client = useQueryClient();
  const [plan, setPlan] = useState<string>("");
  const [step, setStep] = useState<"idle" | "working" | "paying">("idle");
  const [session, setSession] = useState<CheckoutSession | null>(null);
  const [ended, setEnded] = useState<string | null>(null);
  const chosen = plans.find((p) => p.id === plan) ?? plans[0];
  const { works, start } = usePluginWork();
  const state = cardState(plugin, installed, works[plugin.id]);
  const action = plugin.action;

  // work that begins here goes on, and is shown, on the plugin's card
  const working = !!works[plugin.id];
  const wasWorking = useRef(working);
  useEffect(() => {
    if (working && !wasWorking.current) onClose();
    wasWorking.current = working;
  }, [working]);

  // a checkout session the owner pays on app.sudoo.sh: follow it every 4 seconds and when this tab gets the focus
  // back, while it is open, processing or on Stripe; install once it succeeded
  useEffect(() => {
    if (step !== "paying" || !session) return;
    let stop = false;
    let checking = false;
    const check = async () => {
      if (stop || checking) return;
      checking = true;
      try {
        const current = await api.get<CheckoutSession>(`/marketplace/checkout-sessions/${pathPart(session.id)}`);
        if (stop) return;
        setSession(current);
        if (current.status === "succeeded") {
          stop = true;
          toast("success", t.paymentReceived, t.installing(plugin.name));
          void client.invalidateQueries({ queryKey: keys.purchases });
          const began = await start(plugin, "installed", () =>
            api.post<Job>("/plugins", { id: plugin.id, ...(isData(plugin.type) && { turn_on: true }) }),
          );
          if (!began) {
            toast("error", t.paidNotInstalled(plugin.name), t.installFromMarketplace.trim());
            setStep("idle");
          }
        } else if (current.status === "expired" || current.status === "cancelled" || current.status === "failed") {
          stop = true;
          setEnded(
            current.status === "expired"
              ? t.expired
              : current.status === "cancelled"
                ? t.cancelled
                : t.failed(reasonText(current.reason)),
          );
          setStep("idle");
        }
      } catch (err) {
        if (!(err instanceof ApiError && err.status === 503)) {
          stop = true;
          toast("error", t.lostTrack, errorText(err));
          setStep("idle");
        }
      } finally {
        checking = false;
      }
    };
    const timer = setInterval(() => void check(), 4000);
    const focus = () => document.visibilityState === "visible" && void check();
    document.addEventListener("visibilitychange", focus);
    window.addEventListener("focus", focus);
    return () => {
      stop = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", focus);
      window.removeEventListener("focus", focus);
    };
  }, [step, session?.id]);

  const buy = async () => {
    if (!chosen) return;
    setStep("working");
    setEnded(null);
    // opened now, while the click still counts, so the browser does not block it; sent to the payment page once
    // the hub answers
    const tab = window.open("about:blank", "_blank");
    try {
      const body = { plugin_id: plugin.id, plan_id: chosen.id, idempotency_key: newIdempotencyKey() };
      const opened = await api.post<CheckoutSession>("/marketplace/checkout-sessions", body);
      if (opened.status === "succeeded") {
        tab?.close();
        setSession(opened);
        setStep("paying");
        return;
      }
      if (!opened.url) throw new Error(t.noPaymentPage);
      if (tab) {
        tab.opener = null;
        tab.location.href = webAddress(opened.url);
      } else {
        window.open(webAddress(opened.url), "_blank", "noopener");
      }
      setSession(opened);
      setStep("paying");
    } catch (err) {
      tab?.close();
      toast("error", t.notBought, errorText(err));
      setStep("idle");
    }
  };

  const button = () => {
    if (state === "coming_soon") return null;
    if (state === "installed")
      return <Tag tone="positive">{t.installedVersion(installed?.version ?? plugin.installed_version ?? "")}</Tag>;
    if (!manage) return null;
    if (state === "incompatible") return <Button disabled>{t.needsNewer}</Button>;
    if (state !== "buy" && state !== "renew")
      return <PluginAction plugin={plugin} installed={installed} onOpen={onClose} primary />;
    return (
      <Button
        variant="primary"
        icon={<ShoppingBag />}
        loading={step === "working"}
        disabled={!billing?.can_buy || !chosen || step === "paying"}
        onClick={buy}
      >
        {action === "renew" ? t.renew : t.buy}
      </Button>
    );
  };

  const waiting =
    session?.status === "processing"
      ? t.processing
      : session?.status === "open" && session.reason
        ? t.tryAnotherCard(reasonText(session.reason))
        : t.waiting;

  const version = plugin.compatible_version ?? plugin.latest_version;
  return (
    <Modal
      wide
      title={
        <span className="row">
          <PluginIcon plugin={plugin} large /> <bdi>{plugin.name}</bdi>
        </span>
      }
      description={<PublisherBadge publisher={plugin.publisher} />}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.close}</Button>
          {button()}
        </>
      }
    >
      <div className="stack">
        <p>{plugin.description}</p>
        <div className="row-wrap">
          <Tag>{all.types[plugin.type] ?? plugin.type}</Tag>
          {version && (
            <Tag mono>
              <span dir="ltr">v{version.version}</span>
            </Tag>
          )}
          {version?.min_sudoo_version && (
            <Tag mono>
              <span dir="ltr">Sudoo.sh {version.min_sudoo_version}+</span>
            </Tag>
          )}
          {action === "coming_soon" ? (
            <Tag tone="accent">{all.actionTags.coming_soon}</Tag>
          ) : (
            <Tag tone={plugin.tier === "free" ? "positive" : undefined}>{priceOf({ ...plugin, plans })}</Tag>
          )}
          <Countries plugin={plugin} />
        </div>
        {action === "coming_soon" && <Callout tone="info">{t.comingSoon}</Callout>}
        {action !== "coming_soon" && (detail?.permissions?.length ?? 0) > 0 && (
          <Field label={t.asksTo}>
            <div className="row-wrap">
              {detail!.permissions.map((p) => (
                <Tag key={p} mono>
                  <span dir="ltr">{p}</span>
                </Tag>
              ))}
            </div>
          </Field>
        )}
        {(plugin.requires?.length ?? 0) > 0 && (
          <Field label={t.needs}>
            <div className="row-wrap">
              {plugin.requires.map((r) => (
                <Tag key={r.id} mono>
                  <span dir="ltr">
                    {r.id} {r.version ?? ""}
                  </span>
                </Tag>
              ))}
            </div>
          </Field>
        )}
        {plugin.license?.perpetual ? (
          <p className="small muted">
            {t.licencePerpetual(all.licenceStates[plugin.license.state] ?? plugin.license.state)}
          </p>
        ) : plugin.license?.expires_at ? (
          <p className="small muted">
            {t.licenceEnds(
              all.licenceStates[plugin.license.state] ?? plugin.license.state,
              day(plugin.license.expires_at),
            )}
          </p>
        ) : null}
        {paid && manage && (
          <>
            {plans.length > 0 && (
              <Field label={t.plan}>
                <RadioGroup
                  className="plan-list"
                  value={chosen?.id ?? ""}
                  onValueChange={setPlan}
                  disabled={step === "paying"}
                >
                  {plans.map((p) => (
                    <label key={p.id} className="plan">
                      <RadioGroupItem value={p.id} />
                      <span className="stack-sm" style={{ gap: 0 }}>
                        <span className="plan-price">{all.plans[p.kind] ?? p.kind}</span>
                        <span className="small muted">{planPrice(p)}</span>
                      </span>
                    </label>
                  ))}
                </RadioGroup>
              </Field>
            )}
            {chosen && (
              <p className="small muted">
                {chosen.perpetual ? t.paidOnce : chosen.kind === "fixed_term" ? t.paidForTerm : t.renewed} {t.ownerPays}
              </p>
            )}
            {billingError && <Callout tone="warning">{errorText(billingError)}</Callout>}
            {billing?.reason === "link_required" && (
              <Callout tone="info">
                <div className="stack-sm">
                  <span>{t.linkFirst}</span>
                  <LinkForm onLinked={() => void client.invalidateQueries({ queryKey: ["marketplace", "billing"] })} />
                </div>
              </Callout>
            )}
            {billing?.reason === "fingerprint_mismatch" && (
              <Callout tone="danger">
                {t.flagged}{" "}
                {billing.manage_url && (
                  <a href={billing.manage_url} target="_blank" rel="noreferrer noopener">
                    {t.acceptMachine} <ExternalLink className="flip-rtl" />
                  </a>
                )}
              </Callout>
            )}
            {billing?.reason === "payments_disabled" && <Callout tone="warning">{t.paymentsOff}</Callout>}
            {billing?.reason === "installation_suspended" && <Callout tone="danger">{t.suspended}</Callout>}
            {step === "paying" && session && (
              <Callout tone={session.status === "open" && session.reason ? "warning" : "info"}>
                <div className="stack-sm">
                  <div className="row">
                    <MarkSpinner /> {waiting}
                    {t.installsWhenPaid}
                  </div>
                  {session.url && (
                    <a href={session.url} target="_blank" rel="noreferrer noopener">
                      {t.openAgain} <ExternalLink className="flip-rtl" />
                    </a>
                  )}
                </div>
              </Callout>
            )}
            {ended && step === "idle" && (
              <Callout tone="warning">
                <div className="stack-sm">
                  <span>{ended}</span>
                  <span className="small">{t.pressAgain}</span>
                </div>
              </Callout>
            )}
          </>
        )}
        {action !== "coming_soon" && (
          <>
            {!manage && <p className="small muted">{t.superAdminOnly}</p>}
            <p className="xsmall faint">{t.signed}</p>
          </>
        )}
      </div>
    </Modal>
  );
}

/** The catalogue request for what is typed and chosen: one place, so the page and its tests agree. */
export function catalogueQuery(filters: { q: string; type: string; tier: "" | "free" | "paid"; sort: string }): string {
  const params = new URLSearchParams({ sort: filters.sort, limit: "60" });
  if (filters.q) params.set("q", filters.q);
  if (filters.type) params.set("type", filters.type);
  if (filters.tier) params.set("tier", filters.tier);
  return params.toString();
}

/** What an empty list says: with nothing searched or filtered the marketplace itself is empty, there is no other
 * word to try; otherwise the person is asked to change the search. */
export function catalogueEmpty(
  t: { emptyMarketplace: string; emptyMarketplaceText: string; noneFound: string; noneFoundText: string },
  browsing: boolean,
) {
  return browsing
    ? { title: t.emptyMarketplace, text: t.emptyMarketplaceText }
    : { title: t.noneFound, text: t.noneFoundText };
}

export function Catalogue({ installed }: { installed: InstalledPlugin[] }) {
  const { data: status } = useMarketplace();
  const all = useT(dict);
  const t = all.catalogue;
  const usable = !!status?.enabled;
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [tier, setTier] = useState<"" | "free" | "paid">("");
  const [sort, setSort] = useState("trusted");
  const [open, setOpen] = useState<CatalogPlugin | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed.trim()), 250);
    return () => clearTimeout(timer);
  }, [typed]);
  const query = useMemo(() => catalogueQuery({ q, type, tier, sort }), [q, type, tier, sort]);
  const { data: plugins, error, isPending } = useCatalog(query, usable);
  const { data: categories } = useCategories(usable);
  const { data: recommended } = useRecommendations(usable);
  const byId = Object.fromEntries(installed.map((p) => [p.id, p]));
  const browsing = !q && !type && !tier;
  const picks = browsing ? worthSuggesting(recommended, plugins, installed, status?.recommended_above ?? 6) : [];

  if (!usable) return null;
  return (
    <div className="stack">
      <div className="toolbar">
        <div className="input-group">
          <Search />
          <Input
            placeholder={t.search}
            aria-label={t.search}
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
          />
        </div>
        <SelectBox
          style={{ width: "auto" }}
          aria-label={t.category}
          value={type}
          onValueChange={(value) => setType(value)}
        >
          <option value="">{t.allCategories}</option>
          {(categories ?? []).map((c) => (
            <option key={c.type} value={c.type}>
              {all.types[c.type] ?? c.type} ({number(c.count)})
            </option>
          ))}
        </SelectBox>
        <Segmented
          value={tier}
          onChange={setTier}
          options={[
            { value: "", label: t.all },
            { value: "free", label: all.price.free },
            { value: "paid", label: all.price.paid },
          ]}
        />
        <span className="spacer" />
        <SelectBox
          style={{ width: "auto" }}
          aria-label={t.order}
          value={sort}
          onValueChange={(value) => setSort(value)}
        >
          {(Object.keys(t.sort) as (keyof typeof t.sort)[]).map((key) => (
            <option key={key} value={key}>
              {t.sort[key]}
            </option>
          ))}
        </SelectBox>
      </div>
      {picks.length > 0 && (
        <section className="stack-sm rise" aria-labelledby="recommended">
          <h2 id="recommended" className="row small">
            <ThumbsUp className="faint" size={16} /> {t.recommended}
          </h2>
          <div className="reco-row">
            {picks.map((pick) => {
              const plugin = announcedText(suggested(pick, plugins));
              return (
                <PluginCard
                  key={plugin.id}
                  plugin={plugin}
                  onOpen={() => setOpen(plugin)}
                  why={pick.reasons[0] ?? t.suggested}
                />
              );
            })}
          </div>
        </section>
      )}
      {isPending ? (
        <div className="plugin-grid">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} height={168} />
          ))}
        </div>
      ) : error ? (
        <Callout tone="warning">{errorText(error)}</Callout>
      ) : !plugins?.length ? (
        <div className="card">
          <Empty icon={<Puzzle />} title={catalogueEmpty(t, browsing).title}>
            {catalogueEmpty(t, browsing).text}
          </Empty>
        </div>
      ) : (
        <section aria-label={t.everyPlugin} className="plugin-grid rise">
          {plugins.map(announcedText).map((plugin, index) => (
            <PluginCard
              key={plugin.id}
              plugin={plugin}
              installed={byId[plugin.id]}
              onOpen={() => setOpen(plugin)}
              tour={index === 0 ? "plugins-card" : undefined}
            />
          ))}
        </section>
      )}
      {open && <PluginSheet plugin={open} installed={byId[open.id]} onClose={() => setOpen(null)} />}
    </div>
  );
}

// ---------------------------------------------------------------- installed

const STATUS: Record<InstalledPlugin["status"], string> = {
  active: "online",
  disabled: "stopped",
  modified: "failed",
  blocked: "failed",
  withheld: "failed",
  switched_off: "paused",
  unlicensed: "paused",
};
const PHASE: Record<string, "positive" | "caution" | "negative"> = {
  active: "positive",
  perpetual: "positive",
  withheld: "negative",
  expiring: "caution",
  grace: "caution",
  ended: "negative",
  no_lease: "negative",
  unlicensed: "negative",
};

function Installed({ plugins }: { plugins: InstalledPlugin[] }) {
  const can = useCan();
  const t = useT(dict).installed;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const [removing, setRemoving] = useState<InstalledPlugin | null>(null);
  const [confirm, setConfirm] = useState("");
  const manage = can("settings.manage");
  const navigate = useNavigate();
  const openSettings = useT(settingsWords).open;
  const { works, start, turn } = usePluginWork();

  const switchTo = async (plugin: InstalledPlugin, on: boolean) => {
    if (isData(plugin.type)) return turn(plugin, on);
    try {
      await api.post(`/plugins/${pathPart(plugin.id)}/${on ? "enable" : "disable"}`);
      toast("info", t.switched(plugin.name, on), t.restartsToApply);
      await waitForBackend();
      await client.invalidateQueries();
    } catch (error) {
      toast("error", t.notChanged, errorText(error));
    }
  };
  const update = (plugin: InstalledPlugin) =>
    void start(plugin, "updated", () => api.post<Job>(`/plugins/${pathPart(plugin.id)}/update`));
  const uninstall = () => {
    if (!removing) return;
    void start(removing, "uninstalled", () => api.del<Job>(`/plugins/${pathPart(removing.id)}`, { confirm }));
    setRemoving(null);
    setConfirm("");
  };

  if (!plugins.length)
    return (
      <div className="card">
        <Empty icon={<Puzzle />} title={t.none}>
          {t.noneText}
        </Empty>
      </div>
    );
  return (
    <div className="card rise">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t.columns.plugin}</TableHead>
            <TableHead>{t.columns.version}</TableHead>
            <TableHead>{t.columns.status}</TableHead>
            <TableHead>{t.columns.licence}</TableHead>
            <ActionsHead />
          </TableRow>
        </TableHeader>
        <TableBody>
          {plugins.map((p) => {
            const busy = underWay(works[p.id]);
            const cls = STATUS[p.status] ?? "unknown";
            const label = t.status[p.status] ?? p.status;
            const phase = p.licence?.phase
              ? ([t.phase[p.licence.phase] ?? p.licence.phase, PHASE[p.licence.phase]] as const)
              : null;
            const items: RowItems = (close) => (
              <>
                <MenuItem
                  onSelect={() => {
                    close();
                    navigate(`/plugins/installed/${pathPart(p.id)}`, { viewTransition: true });
                  }}
                >
                  {openSettings}
                </MenuItem>
                {p.enabled ? (
                  <MenuItem
                    onSelect={() => {
                      close();
                      void switchTo(p, false);
                    }}
                  >
                    {t.switchOff}
                  </MenuItem>
                ) : (
                  <MenuItem
                    disabled={p.status === "modified"}
                    onSelect={() => {
                      close();
                      void switchTo(p, true);
                    }}
                  >
                    {t.switchOn}
                  </MenuItem>
                )}
                <MenuSeparator />
                <MenuItem
                  danger
                  onSelect={() => {
                    close();
                    setRemoving(p);
                  }}
                >
                  <Trash2 /> {t.uninstall}
                </MenuItem>
              </>
            );
            return (
              <RowMenu
                key={p.id}
                label={c.actionsFor(p.name)}
                items={manage && !busy ? items : undefined}
                to={manage ? `/plugins/installed/${pathPart(p.id)}` : undefined}
              >
                <TableRow>
                  <TableCell>
                    <div className="row">
                      <PluginIcon plugin={p} />
                      <div style={{ minWidth: 0 }}>
                        <div className="truncate">
                          <bdi>{p.name}</bdi>
                        </div>
                        <div className="xsmall faint">
                          <PublisherBadge publisher={p.publisher} />
                        </div>
                      </div>
                    </div>
                  </TableCell>
                  <TableCell className="nowrap">
                    <span className="mono small">v{p.version}</span>
                    {p.update_available && manage && (
                      <>
                        {" "}
                        <Button size="sm" variant="soft" disabled={busy} onClick={() => update(p)}>
                          {t.updateTo(p.latest_version ?? "")}
                        </Button>
                      </>
                    )}
                  </TableCell>
                  <TableCell>
                    <Status
                      status={p.restart_pending ? "starting" : cls}
                      label={p.restart_pending ? t.waitingRestart : label}
                    />
                  </TableCell>
                  <TableCell className="small">
                    {p.tier === "free" ? (
                      <span className="faint">{t.free}</span>
                    ) : (
                      <div className="stack-sm" style={{ gap: 2, alignItems: "flex-start" }}>
                        {phase && <Tag tone={phase[1]}>{phase[0]}</Tag>}
                        {p.licence?.expires_at && (
                          <span className="xsmall faint">
                            {t.ends(day(p.licence.expires_at))}
                            {p.licence.grace_until ? t.stops(day(p.licence.grace_until)) : ""}
                          </span>
                        )}
                        {p.licence?.perpetual && <span className="xsmall faint">{t.oneTime}</span>}
                      </div>
                    )}
                  </TableCell>
                  <TableCell className="actions">
                    {manage && (busy || works[p.id]?.stage === "done") ? (
                      <WorkButton plugin={p} label={t.manage} onPress={() => {}} />
                    ) : (
                      manage && (
                        <Menu
                          trigger={(toggle) => (
                            <Button size="sm" variant="ghost" onClick={toggle} disabled={busy}>
                              {t.manage}
                            </Button>
                          )}
                        >
                          {items}
                        </Menu>
                      )
                    )}
                  </TableCell>
                </TableRow>
              </RowMenu>
            );
          })}
        </TableBody>
      </Table>
      {removing && (
        <Modal
          title={t.uninstallTitle(removing.name)}
          description={t.uninstallText}
          onClose={() => setRemoving(null)}
          footer={
            <>
              <Button onClick={() => setRemoving(null)}>{c.cancel}</Button>
              <Button variant="danger" icon={<Trash2 />} disabled={confirm !== removing.id} onClick={uninstall}>
                {t.uninstall}
              </Button>
            </>
          }
        >
          <Field label={<>{t.typeToConfirm(<code key="id">{removing.id}</code>)}</>}>
            <Input className="mono" dir="ltr" autoFocus value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </Field>
          {removing.tier === "paid" && (
            <p className="small muted" style={{ marginTop: 12 }}>
              {t.subscriptionStays}
            </p>
          )}
        </Modal>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- purchases

const PURCHASE_TONE: Record<string, "positive" | "caution" | "negative"> = {
  succeeded: "positive",
  open: "caution",
  processing: "caution",
  checkout_required: "caution",
  failed: "negative",
};

function Purchases() {
  const { data: status } = useMarketplace();
  const usable = !!status?.enabled;
  const { data: receipts, error: receiptsError, isPending: receiptsPending } = useReceipts(usable);
  const { data: purchases, error, isPending } = usePurchases(usable);
  const { data: billing } = useBilling(usable);
  const all = useT(dict);
  const t = all.purchases;
  if (!usable) return null;
  return (
    <div className="stack">
      <div className="card rise">
        <div className="card-head">
          <Receipt />
          <div className="spacer">
            <h2>{t.receipts}</h2>
            <div className="sub">{t.receiptsText}</div>
          </div>
          {billing?.manage_url && (
            <Button asChild variant="ghost" size="sm">
              <a href={billing.manage_url} target="_blank" rel="noreferrer noopener">
                app.sudoo.sh <ExternalLink className="flip-rtl" />
              </a>
            </Button>
          )}
          {!!receipts?.length && (
            <Button asChild size="sm">
              <a href="/api/v1/marketplace/receipts?format=csv" download>
                <FileDown /> {t.exportCsv}
              </a>
            </Button>
          )}
        </div>
        {receiptsPending ? (
          <div className="card-body">
            <Skeleton height={100} />
          </div>
        ) : receiptsError ? (
          <div className="card-body">
            <Callout tone="warning">{errorText(receiptsError)}</Callout>
          </div>
        ) : !receipts?.length ? (
          <Empty icon={<Receipt />} title={t.noReceipts}>
            {t.noReceiptsText}
          </Empty>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.columns.number}</TableHead>
                <TableHead>{t.columns.date}</TableHead>
                <TableHead>{t.columns.plugin}</TableHead>
                <TableHead>{t.columns.plan}</TableHead>
                <TableHead>{t.columns.askedBy}</TableHead>
                <TableHead className="num">{t.columns.total}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {receipts.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="small nowrap">
                    <span className="mono">{r.number}</span>
                    {r.kind === "credit_note" && <span className="faint">{t.creditNote}</span>}
                  </TableCell>
                  <TableCell className="small nowrap">{day(r.issued_at)}</TableCell>
                  <TableCell>
                    <bdi>{r.plugin_name ?? r.plugin_id}</bdi>
                    {r.payment_kind === "renewal" && <span className="faint small">{t.renewal}</span>}
                  </TableCell>
                  <TableCell className="small">{r.plan_kind ? (all.plans[r.plan_kind] ?? r.plan_kind) : "—"}</TableCell>
                  <TableCell className="small muted">
                    <bdi>{r.requested_by_name ?? "—"}</bdi>
                  </TableCell>
                  <TableCell className="num">
                    {money(r.kind === "credit_note" ? -Math.abs(r.total_cents) : r.total_cents, r.currency)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </div>
      <div className="card rise">
        <div className="card-head">
          <ShoppingBag />
          <div className="spacer">
            <h2>{t.title}</h2>
            <div className="sub">{t.text}</div>
          </div>
          {!!purchases?.length && (
            <Button asChild size="sm">
              <a href="/api/v1/marketplace/checkout-sessions?format=csv" download>
                <FileDown /> {t.exportCsv}
              </a>
            </Button>
          )}
        </div>
        {isPending ? (
          <div className="card-body">
            <Skeleton height={100} />
          </div>
        ) : error ? (
          <div className="card-body">
            <Callout tone="warning">{errorText(error)}</Callout>
          </div>
        ) : !purchases?.length ? (
          <Empty icon={<ShoppingBag />} title={t.none}>
            {t.noneText}
          </Empty>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.columns.date}</TableHead>
                <TableHead>{t.columns.plugin}</TableHead>
                <TableHead>{t.columns.plan}</TableHead>
                <TableHead>{t.columns.askedBy}</TableHead>
                <TableHead>{t.columns.status}</TableHead>
                <TableHead className="num">{t.columns.amount}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {purchases.map((p) => {
                const label = t.status[p.status ?? ""] ?? p.status ?? "—";
                const tone = PURCHASE_TONE[p.status ?? ""];
                return (
                  <TableRow key={p.id}>
                    <TableCell className="small nowrap">
                      {day(p.created_at)} <span className="faint">· {ago(p.created_at)}</span>
                    </TableCell>
                    <TableCell>
                      <bdi>{p.plugin_name}</bdi>
                    </TableCell>
                    <TableCell className="small">
                      {p.plan_kind ? (all.plans[p.plan_kind] ?? p.plan_kind) : "—"}
                    </TableCell>
                    <TableCell className="small muted">
                      <bdi>{p.requested_by?.name ?? "—"}</bdi>
                    </TableCell>
                    <TableCell>
                      <div className="stack-sm" style={{ gap: 2, alignItems: "flex-start" }}>
                        <Tag tone={tone}>{label}</Tag>
                        {p.reason && p.status !== "succeeded" && (
                          <span className="xsmall faint">{reasonText(p.reason)}</span>
                        )}
                        {p.receipt_number && <span className="xsmall faint mono">{p.receipt_number}</span>}
                        {p.url && (
                          <a className="xsmall" href={p.url} target="_blank" rel="noreferrer noopener">
                            {t.paymentPage} <ExternalLink className="flip-rtl" />
                          </a>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="num">{money(p.amount_cents, p.currency)}</TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- the page

const TABS = ["", "effects", "colours", "installed", "purchases"];

export function PluginsPage() {
  const { tab = "", plugin } = useParams();
  const can = useCan();
  const { data: status } = useMarketplace();
  const { data: installed, isPending } = usePlugins();
  const t = useT(dict).page;
  const problem = marketplaceProblem(status);
  const updates = installed?.filter((p) => p.update_available).length ?? 0;
  return (
    <Page>
      <PageHead title={t.title} tour={PLUGINS_TOUR}>
        {t.text}
      </PageHead>
      {problem && <Callout tone={problem.tone}>{problem.text}</Callout>}
      <nav className="tabs" data-tour="plugins-tabs">
        {TABS.map((id) => (
          <NavLink
            key={id}
            to={`/plugins${id ? `/${pathPart(id)}` : ""}`}
            end
            viewTransition
            className={({ isActive }) => (isActive ? "active" : "")}
          >
            {t.tabs[id]}
            {id === "installed" && !!installed?.length && (
              <span className="faint tabular">{number(installed.length)}</span>
            )}
            {id === "installed" && updates > 0 && <Tag tone="accent">{t.updates(updates)}</Tag>}
          </NavLink>
        ))}
      </nav>
      <PluginWorkProvider>
        <div className="rise tab-panel" key={`${tab}/${plugin ?? ""}`}>
          {tab === "installed" && plugin && can("settings.manage") ? (
            <PluginSettings id={plugin} />
          ) : tab === "installed" ? (
            isPending ? (
              <Skeleton height={160} />
            ) : (
              <Installed plugins={installed ?? []} />
            )
          ) : tab === "effects" ? (
            <EffectsTab />
          ) : tab === "colours" ? (
            <ColoursTab />
          ) : tab === "purchases" ? (
            <Purchases />
          ) : (
            <Catalogue installed={installed ?? []} />
          )}
        </div>
      </PluginWorkProvider>
    </Page>
  );
}
