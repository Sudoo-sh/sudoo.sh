// The Visual effects tab of the Plugins page: the installed effects and those the marketplace offers, each with a
// small live picture and one button to turn it on. An effect is only a description the panel draws, so turning one on
// or off never restarts the panel.

import { lazy, Suspense, useState } from "react";
import { Link } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { SlidersHorizontal, Snowflake } from "lucide-react";
import { api, errorText } from "@/api/client";
import { useVisualEffects } from "@/api/queries";
import type { Job, VisualEffectItem } from "@/api/types";
import { Button, Callout, Empty, Field, Segmented, Skeleton, Status } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Quiet } from "@/components/app/Quiet";
import { PublisherBadge } from "@/components/Marketplace";
import { usePluginWork, WorkButton } from "@/components/PluginWork";
import { useCan } from "@/components/Session";
import { Input } from "@/components/ui/input";
import { useLocale, useT } from "@/i18n";
import common from "@/i18n/common";
import dict from "@/i18n/visual-effects";
import { dayOfYear } from "@/lib/format";
import { pathPart } from "@/lib/path-part";

const EffectPreview = lazy(() => import("@/visual-effects/EffectPreview"));

const DOT: Record<string, string> = {
  showing: "online",
  off: "stopped",
  not_allowed: "paused",
  refused: "failed",
  out_of_season: "paused",
  behind: "paused",
};

export function EffectsTab() {
  const { data, isPending, error } = useVisualEffects();
  const t = useT(dict).page;
  const manage = useCan()("settings.manage");
  if (isPending)
    return (
      <div className="plugin-grid">
        {[0, 1].map((i) => (
          <Skeleton key={i} height={280} />
        ))}
      </div>
    );
  if (error) return <Callout tone="warning">{errorText(error)}</Callout>;
  return (
    <div className="stack">
      <p className="muted">{t.text}</p>
      {!data.meta.allowed && <Callout tone="warning">{t.notAllowed}</Callout>}
      {!data.meta.marketplace && <Callout tone="info">{t.unreachable}</Callout>}
      {!manage && <p className="small muted">{t.superAdminOnly}</p>}
      {data.items.length ? (
        <div className="plugin-grid">
          {data.items.map((item) => (
            <EffectCard key={item.id} item={item} manage={manage} />
          ))}
        </div>
      ) : (
        <div className="card">
          <Empty icon={<Snowflake />} title={t.none}>
            {t.noneText}
          </Empty>
        </div>
      )}
    </div>
  );
}

function EffectCard({ item, manage }: { item: VisualEffectItem; manage: boolean }) {
  const client = useQueryClient();
  const locale = useLocale();
  const all = useT(dict);
  const t = all.page;
  const [options, setOptions] = useState(false);
  const name = item.name[locale];

  const { start, turn } = usePluginWork();
  const subject = { id: item.id, name, type: "effect" };
  const press = () => {
    if (item.installed) void turn(subject, !item.on);
    else void start(subject, "turned_on", () => api.post<Job>("/plugins", { id: item.id, turn_on: true }));
  };

  const dates = item.effect?.dates;
  return (
    <article className="card effect-card" data-plugin-card={item.id}>
      {item.effect?.particles.length ? (
        <Quiet>
          <Suspense fallback={<div className="effect-stage" />}>
            <EffectPreview effect={item.effect} images={item.images} strength={item.strength} />
          </Suspense>
        </Quiet>
      ) : (
        <div className="effect-stage none small muted">{t.noPreview}</div>
      )}
      <div className="effect-body">
        <div className="pc-titles">
          <h2 className="pc-name">
            <bdi>{name}</bdi>
          </h2>
          <PublisherBadge publisher={item.publisher} />
        </div>
        {item.effect?.description && <p className="small muted">{item.effect.description[locale]}</p>}
        <p className="xsmall muted">
          {dates && item.show === "dates" ? t.dates(dayOfYear(dates.from), dayOfYear(dates.to)) : t.allYear}
        </p>
        {/* a line of its own, also while it is empty: the buttons stand in the same place on every card */}
        <div className="effect-status">
          {item.installed && <Status status={DOT[item.status] ?? "unknown"} label={t.status[item.status]} />}
        </div>
        <div className="row">
          <span className="spacer" />
          {manage && item.installed && (
            <Button size="sm" variant="ghost" icon={<SlidersHorizontal />} onClick={() => setOptions(true)}>
              {t.options}
            </Button>
          )}
          {item.status === "marketplace" ? (
            <Button size="sm" asChild>
              <Link to="/plugins" viewTransition>
                {t.open}
              </Link>
            </Button>
          ) : (
            manage && (
              <WorkButton
                plugin={subject}
                label={item.on ? t.turnOff : t.turnOn}
                accent={!item.on}
                disabled={!item.on && item.status === "refused"}
                onPress={press}
              />
            )
          )}
        </div>
      </div>
      {options && (
        <EffectOptions
          item={item}
          name={name}
          onClose={() => setOptions(false)}
          onSaved={() => client.invalidateQueries()}
        />
      )}
    </article>
  );
}

function EffectOptions({
  item,
  name,
  onClose,
  onSaved,
}: {
  item: VisualEffectItem;
  name: string;
  onClose: () => void;
  onSaved: () => Promise<unknown>;
}) {
  const t = useT(dict);
  const c = useT(common).common;
  const toast = useToast();
  const [show, setShow] = useState(item.show);
  const [strength, setStrength] = useState(String(item.strength));
  const [saving, setSaving] = useState(false);
  const amount = Number(strength);
  const fits = Number.isInteger(amount) && amount >= 10 && amount <= 150;
  const save = async () => {
    setSaving(true);
    try {
      await api.patch(`/visual-effects/${pathPart(item.id)}`, { show, strength: amount });
      await onSaved();
      toast("success", t.options.saved);
      onClose();
    } catch (problem) {
      toast("error", t.page.notChanged, errorText(problem));
      setSaving(false);
    }
  };
  return (
    <Modal
      title={t.options.title(name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" loading={saving} disabled={!fits} onClick={save}>
            {t.options.save}
          </Button>
        </>
      }
    >
      <div className="stack">
        {item.effect?.dates && (
          <Field label={t.options.show}>
            <Segmented
              value={show}
              onChange={setShow}
              options={[
                { value: "dates", label: t.options.showDates },
                { value: "always", label: t.options.showAlways },
              ]}
            />
          </Field>
        )}
        <Field label={t.options.strength} hint={t.options.strengthHint}>
          <Input
            type="number"
            dir="ltr"
            min={10}
            max={150}
            step={5}
            value={strength}
            onChange={(event) => setStrength(event.target.value)}
          />
        </Field>
      </div>
    </Modal>
  );
}
