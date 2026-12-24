// Visual effects in the panel's frame: the effect that shows (its code is fetched only then), the two entries of the
// account menu, and the card in My account.

import { lazy, Suspense } from "react";
import { EyeOff, Pause, Play, Snowflake } from "lucide-react";
import { useReducedMotion } from "@/lib/motion";
import { useVisualEffect, type EffectChoice } from "@/lib/visual-effects";
import { useT } from "@/i18n";
import dict from "@/i18n/visual-effects";
import { Segmented, Switch } from "./app/basics";
import { MenuItem, MenuSeparator, useToast } from "./app/overlay";
import { Quiet } from "./app/Quiet";

const VisualEffect = lazy(() => import("@/visual-effects/VisualEffect"));

/** The effect that is turned on, over the page; nothing at all when there is none or the person turned it off. */
export function VisualEffects() {
  const { showing, choice, playable, play, ready } = useVisualEffect();
  const reduced = useReducedMotion();
  if (!showing || !ready || choice === "off") return null;
  return (
    <Quiet>
      <Suspense fallback={null}>
        <VisualEffect
          key={showing.id}
          revision={`${showing.id}@${showing.revision}`}
          still={reduced || choice === "paused"}
          play={playable && play}
        />
      </Suspense>
    </Quiet>
  );
}

/** In the account menu, only while an effect shows: pause it or let it move again, and turn it off. */
export function VisualEffectsMenu({ close }: { close: () => void }) {
  const { showing, choice, setChoice, ready } = useVisualEffect();
  const reduced = useReducedMotion();
  const toast = useToast();
  const t = useT(dict).menu;
  if (!showing || !ready || choice === "off") return null;
  const choose = (next: EffectChoice) => () => {
    close();
    setChoice(next);
    if (next === "off") toast("info", t.turnedOff, t.turnedOffText);
  };
  return (
    <>
      <MenuSeparator />
      {!reduced && ( // with less motion asked for, nothing moves already
        <MenuItem onSelect={choose(choice === "paused" ? "on" : "paused")}>
          {choice === "paused" ? <Play /> : <Pause />} {choice === "paused" ? t.resume : t.pause}
        </MenuItem>
      )}
      <MenuItem onSelect={choose("off")}>
        <EyeOff /> {t.turnOff}
      </MenuItem>
    </>
  );
}

/** My account: the same choice, kept for the person on every browser. Shown while the panel has an effect on. */
export function VisualEffectsCard() {
  const { showing, choice, setChoice, playable, play, setPlay, ready } = useVisualEffect();
  const reduced = useReducedMotion();
  const t = useT(dict).account;
  if (!showing) return null;
  return (
    <section className="card">
      <div className="card-head">
        <Snowflake size={18} />
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <div role="group" aria-label={t.title}>
          <Segmented<EffectChoice>
            value={choice}
            onChange={setChoice}
            options={(["on", "paused", "off"] as const).map((value) => ({
              value,
              label: t.choices[value],
              disabled: !ready,
            }))}
          />
        </div>
        {reduced && choice !== "off" && <p className="small muted">{t.reduced}</p>}
        {playable && choice !== "off" && (
          <Switch
            checked={play}
            onChange={setPlay}
            label={t.play}
            hint={reduced || choice === "paused" ? t.playStill : t.playHint}
            disabled={!ready || reduced || choice === "paused"}
          />
        )}
      </div>
    </section>
  );
}
