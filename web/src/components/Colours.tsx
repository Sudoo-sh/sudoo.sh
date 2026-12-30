// A colour plugin in the panel's frame (docs/PLUGINS.md section 11): its colours on the page, and each person's own
// switch in My account. The colours themselves are worked out in lib/colours.ts.

import { useLayoutEffect } from "react";
import { Palette } from "lucide-react";
import { useSession } from "@/api/queries";
import { useLocale, useT } from "@/i18n";
import dict from "@/i18n/colours";
import { applyColours } from "@/lib/colours";
import { oneOf, usePreference, usePreferencesReady } from "@/lib/preferences";
import { Switch } from "./app/basics";

/** The colour plugin that is turned on, and whether this person wants to see it. */
export function useColours() {
  const { data: session } = useSession();
  const panel = session?.colours ?? null; // missing from older panels, null for clients
  const [choice, setChoice] = usePreference<"on" | "off">(
    "colours",
    panel?.default === false ? "off" : "on",
    oneOf<"on" | "off">(["on", "off"]),
  );
  return { showing: panel?.showing ?? null, choice, setChoice, ready: usePreferencesReady() };
}

/** Puts the colours on the page while someone is signed in, once their own choice is known. Draws nothing. */
export function PanelColours() {
  const { data: session } = useSession();
  const { showing, choice, ready } = useColours();
  const wanted = ready && choice === "on" ? showing : null;
  const brand = session?.brand_color;
  // by its content: the session is read again and again, and most times nothing changed
  const key = wanted && JSON.stringify(wanted);
  useLayoutEffect(() => {
    applyColours(wanted, brand);
    return () => applyColours(null);
  }, [key, brand]);
  return null;
}

/** My account: the person's own choice, on every browser. Shown while the panel has a colour plugin on. */
export function ColoursCard() {
  const { showing, choice, setChoice, ready } = useColours();
  const locale = useLocale();
  const t = useT(dict).account;
  if (!showing) return null;
  return (
    <section className="card">
      <div className="card-head">
        <Palette size={18} />
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <Switch
          checked={choice === "on"}
          onChange={(on) => setChoice(on ? "on" : "off")}
          label={t.use(showing.colours.name[locale])}
          hint={t.hint}
          disabled={!ready}
        />
      </div>
    </section>
  );
}
