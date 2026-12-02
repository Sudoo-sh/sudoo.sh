// Selling's part of the menu (src/sudoo/sales/): Orders for the approval layers' members and orders.manage, Demos
// for demos.manage and the specialists, Subscriptions for subscriptions.manage; Suggestions for everyone of the
// company. Who is in which layer comes from GET /sales; the server checks everything again.

import { CalendarClock, ClipboardCheck, Lightbulb, Repeat } from "lucide-react";
import { useSales } from "@/api/sales";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { Callout } from "./app/basics";
import { NavItem } from "./Shell";
import { useCan } from "./Session";
import { dateTime } from "@/lib/format";

export function SalesNav() {
  const can = useCan();
  const t = useT(words).nav;
  const { data } = useSales();
  const orders = can("orders.manage") || Boolean(data?.me.layers.length);
  const demos = can("demos.manage") || Boolean(data?.me.specialist);
  const subscriptions = can("subscriptions.manage");
  if (!orders && !demos && !subscriptions) return null;
  return (
    <>
      <div className="nav-group">{t.group}</div>
      <nav>
        {orders && (
          <NavItem to="/orders" tour="nav-orders" icon={<ClipboardCheck />}>
            {t.orders}
          </NavItem>
        )}
        {demos && (
          <NavItem to="/demos" icon={<CalendarClock />}>
            {t.demos}
          </NavItem>
        )}
        {subscriptions && (
          <NavItem to="/subscriptions" icon={<Repeat />}>
            {t.subscriptions}
          </NavItem>
        )}
      </nav>
    </>
  );
}

/** Suggestions, in the Workspace part of the menu: everyone of the company (off with SUGGESTIONS_ENABLED). */
export function SuggestionsNav() {
  const t = useT(words).nav;
  const { data } = useSales();
  if (!data?.suggestions) return null;
  return (
    <NavItem to="/suggestions" icon={<Lightbulb />}>
      {t.suggestions}
    </NavItem>
  );
}

/** Why selling cannot change anything now, or that it soon cannot (the hub lease, sales/gate.py). */
export function SalesGate() {
  const t = useT(words).gate;
  const { data } = useSales();
  const state = data?.gate.state;
  if (!state || state === "on") return null;
  return (
    <Callout tone={state === "grace" ? "warning" : "info"}>
      {state === "grace" ? t.grace(dateTime(data.gate.until)) : t[state]}
    </Callout>
  );
}

/** Whether selling can change things now. */
export function useSellingOpen() {
  const { data } = useSales();
  return !data || data.gate.state === "on" || data.gate.state === "grace";
}
