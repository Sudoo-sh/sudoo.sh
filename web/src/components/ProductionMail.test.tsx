// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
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
    const html = render({
      ...base,
      blocked: true,
      blocked_by: "ada",
      reason: "Migration",
      alert: true,
      blocked_at: Date.now() / 1000 - 5 * 3600,
    });
    expect(html).toContain("Outgoing mail: blocked");
    expect(html).toContain('data-tone="negative"');
    expect(html).toContain("5 hours ago");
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

// ---------------------------------------------------------------- the dialogs

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

function mount(state: ProductionMailState) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
  }));
  const sent: { path: string; body: Record<string, unknown> }[] = [];
  const reads: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    // the refetch after a press (GET) is not a press
    if (init?.method === "POST") sent.push({ path: String(input), body: JSON.parse(String(init.body ?? "{}")) });
    else reads.push(String(input));
    return new Response(JSON.stringify({ data: { ...state, result: { mismatches: [], discarded: 0 } } }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
  client.setQueryData(productionMailKey(instance.name), state);
  const host = document.createElement("div");
  document.body.appendChild(host);
  act(() => {
    createRoot(host).render(
      <QueryClientProvider client={client}>
        <ProductionMailCard instance={instance} />
      </QueryClientProvider>,
    );
  });
  return Object.assign(sent, { reads });
}

const button = (label: string) =>
  [...document.querySelectorAll("button")].filter((b) => b.textContent?.trim() === label).pop()!;

function type(element: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto = element instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
  act(() => {
    Object.getOwnPropertyDescriptor(proto, "value")!.set!.call(element, value);
    element.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

async function press(label: string) {
  await act(async () => {
    button(label).click();
  });
}

describe("the dialogs of the outgoing mail switch", () => {
  it("Block asks for a reason and the typed name before it sends", async () => {
    const sent = mount(base);
    await press("Block");
    expect(document.body.textContent).toContain("Block outgoing mail of shop?");
    expect(document.body.textContent).toContain("people who click Send in Odoo see no error");
    const confirm = button("Block");
    expect(confirm.disabled).toBe(true);
    expect(document.body.textContent).not.toMatch(/are waiting|No e-mail is waiting/); // the queue is for Allow and Send
    type(document.querySelector("textarea")!, "   ");
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, "shop");
    expect(button("Block").disabled).toBe(true); // a reason of spaces is no reason
    type(document.querySelector("textarea")!, "  Data migration ");
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, "");
    expect(button("Block").disabled).toBe(true);
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, "sho");
    expect(button("Block").disabled).toBe(true);
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, " shop ");
    expect(button("Block").disabled).toBe(false);
    await press("Block");
    expect([...sent]).toEqual([
      {
        path: "/api/v1/instances/shop/production-mail",
        body: { confirm_name: "shop", reason: "Data migration", blocked: true },
      },
    ]);
    expect(sent.reads).toEqual(["/api/v1/instances/shop/production-mail"]); // the card is read again
    expect(document.body.textContent).not.toContain("Block outgoing mail of shop?"); // and the dialog closes
  });

  it("Allow shows the oldest waiting e-mail and offers to discard stale ones, off unless chosen", async () => {
    const sent = mount({ ...base, blocked: true, stale_waiting: 3, oldest_waiting: Date.now() / 1000 - 2 * 86400 });
    await press("Allow");
    const text = document.body.textContent ?? "";
    expect(text).toContain("Allow outgoing mail of shop again?");
    expect(text).toContain("5 e-mails are waiting; the oldest is from 2 days ago.");
    expect(text).toContain("Discard 3 waiting e-mails older than 24 hours");
    type(document.querySelector("textarea")!, "Done");
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, "shop");
    await press("Allow");
    expect(sent[0]?.body).toEqual({ confirm_name: "shop", reason: "Done", blocked: false, discard_stale: false });
  });

  it("Allow sends the discard when it is chosen", async () => {
    const sent = mount({ ...base, blocked: true, stale_waiting: 3 });
    await press("Allow");
    await act(async () => {
      (document.querySelector('[role="switch"]') as HTMLElement).click();
    });
    type(document.querySelector("textarea")!, "Done");
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, "shop");
    await press("Allow");
    expect(sent[0]?.body.discard_stale).toBe(true);
  });

  it("Allow with nothing stale offers no discard, and says when nothing waits", async () => {
    mount({ ...base, blocked: true, waiting: 0, stale_waiting: 0 });
    await press("Allow");
    expect(document.body.textContent).toContain("No e-mail is waiting in the queue.");
    expect(document.body.textContent).not.toContain("Discard");
  });

  it("Send the queue now is its own confirmation, to the queue address", async () => {
    const sent = mount(base);
    await press("Send the queue now");
    expect(document.body.textContent).toContain("Send the mail queue of shop now?");
    expect(document.body.textContent).toContain("real recipients");
    type(document.querySelector("textarea")!, "Flush");
    type(document.querySelector('input[dir="ltr"]') as HTMLInputElement, "shop");
    await press("Send the queue now");
    expect([...sent]).toEqual([
      {
        path: "/api/v1/instances/shop/production-mail/send-queue",
        body: { confirm_name: "shop", reason: "Flush", confirm_send: true },
      },
    ]);
  });
});
