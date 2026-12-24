// Visual effects in the demo (src/sudoo/visual_effects/): Winter and Autumn leaves in the marketplace, installed and
// turned on as on a real panel. Nothing shows until the visitor turns one on.

import type { InstalledPlugin, VisualEffectItem } from "@/api/types";
import type { CurrentEffect, Effect } from "@/visual-effects/types";
import autumn from "./effects/autumn.json";
import winter from "./effects/winter.json";
import { plugins } from "./state";

export const EFFECTS: Record<string, Effect> = {
  "com.sudoo.effects-winter": winter as Effect,
  "com.sudoo.effects-autumn": autumn as Effect,
};
export const VERSIONS: Record<string, string> = {
  "com.sudoo.effects-winter": "1.1.0",
  "com.sudoo.effects-autumn": "1.0.0",
};

interface Choice {
  show: "dates" | "always";
  strength?: number;
  turnedOnAt: number;
}
const choices = new Map<string, Choice>();
const choice = (id: string): Choice => choices.get(id) ?? { show: "dates", turnedOnAt: 0 };

type Read = (key: string) => unknown;

/** Whether `day` ("MM-DD") is within the effect's dates, which may run over the new year. */
export function inSeason(dates: Effect["dates"], day: string): boolean {
  if (!dates) return true;
  const { from, to } = dates;
  return from <= to ? from <= day && day <= to : day >= from || day <= to;
}

const today = () => {
  const now = new Date();
  return `${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
};
const inTurn = (id: string) => choice(id).show === "always" || inSeason(EFFECTS[id]?.dates, today());
const strengthOf = (id: string, read: Read) => choice(id).strength ?? Number(read("visual_effects_strength") ?? 100);

export function turnedOn(id: string) {
  if (EFFECTS[id]) choices.set(id, { ...choice(id), turnedOnAt: Date.now() });
}

function shown(read: Read): InstalledPlugin | null {
  if (read("visual_effects") === false) return null;
  const on = plugins.filter((plugin) => EFFECTS[plugin.id] && plugin.enabled && inTurn(plugin.id));
  return on.sort((a, b) => choice(b.id).turnedOnAt - choice(a.id).turnedOnAt)[0] ?? null;
}

export function effectSummary(read: Read) {
  const plugin = shown(read);
  return {
    showing: plugin && {
      id: plugin.id,
      revision: `${plugin.version}-${strengthOf(plugin.id, read)}`,
      play:
        read("visual_effects_play") !== false &&
        Object.values(EFFECTS[plugin.id]!.play ?? {}).some((allowed) => allowed),
    },
    default: read("visual_effects_default") !== false,
  };
}

export function currentEffect(read: Read): CurrentEffect | null {
  const plugin = shown(read);
  if (!plugin) return null;
  const strength = strengthOf(plugin.id, read);
  return {
    id: plugin.id,
    revision: `${plugin.version}-${strength}`,
    effect: EFFECTS[plugin.id]!,
    images: {},
    strength,
    limits: {
      particles: Number(read("visual_effects_max_particles") ?? 220),
      frame_ms: Number(read("visual_effects_frame_ms") ?? 4),
      min_fps: Number(read("visual_effects_min_fps") ?? 30),
      snow: Number(read("visual_effects_max_snow") ?? 34),
      balls: Number(read("visual_effects_max_balls") ?? 14),
      grains: Number(read("visual_effects_max_grains") ?? 700),
    },
  };
}

export function effectItems(read: Read): VisualEffectItem[] {
  const showing = shown(read)?.id;
  return Object.entries(EFFECTS)
    .map(([id, effect]): VisualEffectItem => {
      const plugin = plugins.find((p) => p.id === id);
      const status = !plugin
        ? "available"
        : !plugin.enabled
          ? "off"
          : read("visual_effects") === false
            ? "not_allowed"
            : showing === id
              ? "showing"
              : inTurn(id)
                ? "behind"
                : "out_of_season";
      return {
        id,
        name: effect.name,
        version: plugin?.version ?? VERSIONS[id] ?? "1.0.0",
        publisher: { name: "Sudoo.sh", slug: "sudoo", verified: true, official: true },
        tier: "free",
        installed: !!plugin,
        on: !!plugin?.enabled,
        status,
        show: choice(id).show,
        strength: strengthOf(id, read),
        effect,
        images: {},
      };
    })
    .sort((a, b) => Number(b.installed) - Number(a.installed) || a.name.en.localeCompare(b.name.en));
}

export function configureEffect(id: string, body: Record<string, unknown>, read: Read): VisualEffectItem | null {
  if (!plugins.some((plugin) => plugin.id === id && EFFECTS[id])) return null;
  const next = { ...choice(id) };
  if (body.show === "dates" || body.show === "always") next.show = body.show;
  if (typeof body.strength === "number") next.strength = body.strength;
  choices.set(id, next);
  return effectItems(read).find((item) => item.id === id) ?? null;
}
