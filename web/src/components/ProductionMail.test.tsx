// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { productionMailKey, type ProductionMailState } from "@/api/production-mail";
import type { Instance } from "@/api/types";
import { ProductionMailCard } from "./ProductionMail";

const instance = { name: "shop", stage: "production", url: "https://shop.example" } as Instance;
const base: ProductionMailState = {
  available: true,
  production: true,
  blocked: false,
  blocked_at: null,
  blocked_by: null,
  reason: null,
  alert: false,
  readable: true,
  active_servers: 2,
  waiting: 5,
  failed_24h: 1,
  oldest_waiting: null,
  stale_waiting: 0,
  stale_hours: 24,
  alert_hours: 4,
  cron_off: false,
  can_change: true,
  failed_path: "/odoo/action-mail.action_view_mail_mail",
};

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

function render(state: ProductionMailState, target: Instance = instance) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
  client.setQueryData(productionMailKey(target.name), state);
  const host = document.createElement("div");
  const root = createRoot(host);
  act(() => {
    root.render(
      <QueryClientProvider client={client}>
        <ProductionMailCard instance={target} />
      </QueryClientProvider>,
    );
  });
  const html = host.innerHTML;
  act(() => root.unmount());
  return html;
}

describe("ProductionMailCard (a production instance's outgoing mail)", () => {
  it("shows the status line with the servers, the queue and the failures, and the switch", () => {
    const html = render(base);
    expect(html).toContain(
      "Outgoing mail: allowed · 2 active outgoing mail servers in Odoo · 5 e-mails waiting in the queue · 1 failed in the last 24 hours",
    );
    expect(html).toContain(">Block<");
    expect(html).toContain("Send the queue now");
    expect(html).toContain("Show failed e-mails");
  });

  it("when blocked: who, why, Allow, no queue button, and the note after the alert hours", () => {
    const html = render({ ...base, blocked: true, blocked_by: "ada", reason: "Migration", alert: true });
    expect(html).toContain("Outgoing mail: blocked");
    expect(html).toContain("Blocked by ada");
    expect(html).toContain("Migration");
    expect(html).toContain(">Allow<");
    expect(html).not.toContain("Send the queue now");
    expect(html).toContain("blocked for more than 4 hours");
  });

  it("says when scheduled actions are off, and hides the queue button then", () => {
    const html = render({ ...base, cron_off: true });
    expect(html).toContain("Scheduled actions are off");
    expect(html).not.toContain("Send the queue now");
  });

  it("offers no switch to people without the right", () => {
    const html = render({ ...base, can_change: false });
    expect(html).not.toContain(">Block<");
    expect(html).not.toContain("Send the queue now");
    expect(html).toContain("Only super admins and administrators");
  });

  it("is not drawn outside production or when the panel does not offer it", () => {
    expect(render({ available: false })).toBe("");
    expect(render(base, { ...instance, stage: "staging" } as Instance)).toBe("");
  });
});
