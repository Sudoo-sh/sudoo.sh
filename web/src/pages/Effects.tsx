// The Visual effects tab of the Plugins page: the installed effects and those the marketplace offers, each with a
// small live picture and one button to turn it on. An effect is only a description the panel draws, so turning one on
// or off never restarts the panel.

import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { SlidersHorizontal, Snowflake } from "lucide-react";
import { api, errorText } from "@/api/client";
import { keys, useJob, useVisualEffects } from "@/api/queries";
import type { Job, VisualEffectItem } from "@/api/types";
import { Button, Callout, Empty, Field, Segmented, Skeleton, Status } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Quiet } from "@/components/app/Quiet";
import { PublisherBadge } from "@/components/Marketplace";
import { useCan } from "@/components/Session";
import { Input } from "@/components/ui/input";
import { useLocale, useT } from "@/i18n";
import common from "@/i18n/common";
import dict from "@/i18n/visual-effects";
import { shortDay } from "@/lib/format";

const EffectPreview = lazy(() => import("@/visual-effects/EffectPreview"));

const DOT: Record<string, string> = {
  showing: "online",
  off: "stopped",
  not_allowed: "paused",
  refused: "failed",
  out_of_season: "paused",
  behind: "paused",
};

/** "12-01" as "1 Dec". */
const dayOfYear = (date: string) => {
  const [month = 1, day = 1] = date.split("-").map(Number);
  return shortDay(new Date(2024, month - 1, day));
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
  const toast = useToast();
  const locale = useLocale();
  const all = useT(dict);
  const t = all.page;
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<string | null>(null);
  const [options, setOptions] = useState(false);
  const name = item.name[locale];

  const refresh = () =>
    Promise.all(
      [["visual-effects"], keys.session, keys.plugins, ["marketplace"]].map((queryKey) =>
        client.invalidateQueries({ queryKey }),
      ),
    );
  const failed = (problem: string) => {
    toast("error", t.notChanged, problem);
    setBusy(false);
    setJob(null);
  };
  const turn = async (on: boolean) => {
    setBusy(true);
    try {
      if (!item.installed) {
        const started = await api.post<Job>("/plugins", { id: item.id, turn_on: true });
        setJob(started.id);
        return;
      }
      await api.post(`/plugins/${item.id}/${on ? "enable" : "disable"}`);
      await refresh();
      toast("success", on ? t.isOn(name) : t.isOff(name));
      setBusy(false);
    } catch (problem) {
      failed(errorText(problem));
    }
  };
  const installed = async () => {
    await refresh();
    toast("success", t.isOn(name));
    setBusy(false);
    setJob(null);
  };

  const dates = item.effect?.dates;
  return (
    <article className="card effect-card">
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
        <div className="row-wrap">
          {item.installed && <Status status={DOT[item.status] ?? "unknown"} label={t.status[item.status]} />}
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
          ) : manage && item.on ? (
            <Button size="sm" loading={busy} onClick={() => turn(false)}>
              {t.turnOff}
            </Button>
          ) : (
            manage && (
              <Button
                size="sm"
                variant="primary"
                loading={busy}
                disabled={item.status === "refused"}
                aria-label={`${t.turnOn}: ${name}`}
                onClick={() => turn(true)}
              >
                {t.turnOn}
              </Button>
            )
          )}
        </div>
      </div>
      {job && <Following id={job} onDone={installed} onFailed={failed} />}
      {options && <EffectOptions item={item} name={name} onClose={() => setOptions(false)} onSaved={refresh} />}
    </article>
  );
}

/** Follows the job that installs an effect, without showing it: it takes a second or two. */
function Following({ id, onDone, onFailed }: { id: string; onDone: () => void; onFailed: (text: string) => void }) {
  const { data: job } = useJob(id);
  const told = useRef(false);
  useEffect(() => {
    if (told.current || (job?.status !== "success" && job?.status !== "failed")) return;
    told.current = true;
    if (job.status === "success") onDone();
    else onFailed(job.error ?? "");
  }, [job, onDone, onFailed]);
  return null;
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
      await api.patch(`/visual-effects/${item.id}`, { show, strength: amount });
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
