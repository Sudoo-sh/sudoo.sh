// The Colours tab of the Plugins page: the installed colour plugins and those the marketplace offers, each with a small
// picture in dark and in light, and one button to turn it on. It is only a description, so the panel never restarts.

import { useState } from "react";
import { Link } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { Palette, SlidersHorizontal } from "lucide-react";
import { api, errorText } from "@/api/client";
import { useColourPlugins, useSession } from "@/api/queries";
import type { ColoursItem, Job } from "@/api/types";
import { Button, Callout, Empty, Field, Skeleton, Status } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { useColours } from "@/components/Colours";
import { PublisherBadge } from "@/components/Marketplace";
import { usePluginWork, WorkButton } from "@/components/PluginWork";
import { useCan } from "@/components/Session";
import { Input } from "@/components/ui/input";
import { useLocale, useT } from "@/i18n";
import dict from "@/i18n/colours";
import common from "@/i18n/common";
import { OWN, palette, panelAccent, THEMES, type Colours, type Theme } from "@/lib/colours";
import { pathPart } from "@/lib/path-part";

const DOT: Record<string, string> = {
  showing: "online",
  off: "stopped",
  not_allowed: "paused",
  refused: "failed",
  behind: "paused",
};

export function ColoursTab() {
  const { data, isPending, error } = useColourPlugins();
  const t = useT(dict).page;
  const manage = useCan()("settings.manage");
  if (isPending)
    return (
      <div className="plugin-grid">
        <Skeleton height={280} />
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
            <ColoursPlugin key={item.id} item={item} manage={manage} />
          ))}
        </div>
      ) : (
        <div className="card">
          <Empty icon={<Palette />} title={t.none}>
            {t.noneText}
          </Empty>
        </div>
      )}
    </div>
  );
}

/** Half of the small picture: the top of a page in one theme, with a card, two lines of text and the main button. */
function Half({ theme, colours, strength }: { theme: Theme; colours: Colours; strength: number }) {
  const { data: session } = useSession();
  const seen = strength > 0 ? palette(theme, colours, strength, session?.brand_color).colours : {};
  const own = OWN[theme];
  const ground = seen.bg ?? own.bg;
  return (
    <div
      className="colour-half"
      style={{
        background: seen.glow
          ? `radial-gradient(ellipse 90% 130px at 50% 0, ${seen.glow}, transparent), ${ground}`
          : ground,
      }}
    >
      <div
        className="colour-sample"
        style={{ background: seen.surface ?? own.surface, borderColor: seen.raised ?? own.raised }}
      >
        <i style={{ background: seen.text ?? own.text }} />
        <i style={{ background: seen["text-3"] ?? own["text-3"] }} />
        <b style={{ background: seen.fill ?? seen.brand ?? panelAccent(theme, session?.brand_color) }} />
      </div>
    </div>
  );
}

function ColoursPlugin({ item, manage }: { item: ColoursItem; manage: boolean }) {
  const locale = useLocale();
  const t = useT(dict).page;
  const [options, setOptions] = useState(false);
  const { choice } = useColours();
  const { start, turn } = usePluginWork();
  const name = item.name[locale];
  const subject = { id: item.id, name, type: "colours" };
  const press = () => {
    if (item.installed) void turn(subject, !item.on);
    else void start(subject, "turned_on", () => api.post<Job>("/plugins", { id: item.id, turn_on: true }));
  };
  const status = item.status === "showing" && choice === "off" ? t.offForYou : t.status[item.status];
  return (
    <article className="card effect-card" data-plugin-card={item.id}>
      {item.colours ? (
        <div className="colour-stage" aria-hidden="true">
          {THEMES.map((theme) => (
            <Half key={theme} theme={theme} colours={item.colours!} strength={item[theme]} />
          ))}
        </div>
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
        {item.colours?.description && <p className="small muted">{item.colours.description[locale]}</p>}
        {/* a line of its own, also while it is empty: the buttons stand in the same place on every card */}
        <div className="effect-status">
          {item.installed && <Status status={DOT[item.status] ?? "unknown"} label={status} />}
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
      {options && <Options item={item} name={name} onClose={() => setOptions(false)} />}
    </article>
  );
}

const fits = (value: string) => /^\d{1,3}$/.test(value) && Number(value) <= 150;

function Options({ item, name, onClose }: { item: ColoursItem; name: string; onClose: () => void }) {
  const client = useQueryClient();
  const t = useT(dict).options;
  const c = useT(common).common;
  const toast = useToast();
  const [strength, setStrength] = useState({ dark: String(item.dark), light: String(item.light) });
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      await api.patch(`/colours/${pathPart(item.id)}`, {
        dark: Number(strength.dark),
        light: Number(strength.light),
      });
      await client.invalidateQueries();
      toast("success", t.saved);
      onClose();
    } catch (problem) {
      toast("error", t.notChanged, errorText(problem));
      setSaving(false);
    }
  };
  return (
    <Modal
      title={t.title(name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            loading={saving}
            disabled={!fits(strength.dark) || !fits(strength.light)}
            onClick={save}
          >
            {t.save}
          </Button>
        </>
      }
    >
      <div className="stack">
        {THEMES.map((theme) => (
          <Field key={theme} label={t[theme]} hint={t.hint}>
            <Input
              type="number"
              dir="ltr"
              min={0}
              max={150}
              step={5}
              value={strength[theme]}
              onChange={(event) => setStrength({ ...strength, [theme]: event.target.value })}
            />
          </Field>
        ))}
      </div>
    </Modal>
  );
}
