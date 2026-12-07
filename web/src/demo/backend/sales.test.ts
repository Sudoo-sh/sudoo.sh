import { beforeAll, beforeEach, describe, expect, it } from "vitest";
import type { ClientSubscription, Order, Suggestion } from "@/api/sales";

/** Selling in the demo mirrors the server's least privilege (src/sudoo/sales/orders.py): an administrator reads every
 *  order whole; a finance layer's member without orders.manage reads the payment and terms only, never the modules
 *  or the branch, and answers only for their own layer, once, at the version they saw. The client portal shows the
 *  head of the customer company the whole subscription and the others a short notice. */

let answer: typeof import("./api").answer;
let session: typeof import("./state").session;
let seedSales: typeof import("./sales").seedSales;

beforeAll(async () => {
  (globalThis as { document?: unknown }).document ??= { cookie: "", documentElement: { lang: "", dir: "" } };
  ({ answer } = await import("./api"));
  ({ session } = await import("./state"));
  ({ seedSales } = await import("./sales"));
  (await import("./state")).seedAll();
});

beforeEach(() => {
  seedSales();
  session.role = "admin";
});

const call = (method: string, path: string, body?: Record<string, unknown>) =>
  answer(method, path, new URLSearchParams(), body);
const data = async <T>(method: string, path: string, body?: Record<string, unknown>) =>
  ((await call(method, path, body)).body as { data: T }).data;

describe("demo orders", () => {
  it("shows an administrator every order whole", async () => {
    const orders = await data<Order[]>("GET", "/orders");
    expect(orders.length).toBe(7);
    expect(orders.every((order) => order.view === "all" && order.finance && order.modules)).toBe(true);
  });

  it("has the store's trial past finance and its paid update, each naming the panel's subscription", async () => {
    const orders = await data<Order[]>("GET", "/orders");
    const trial = orders.find((order) => order.finance?.payment === "trial")!;
    expect(trial.waiting_for?.kind).toBe("technical");
    expect(trial.trial_ends_at).toBeTruthy();
    expect(trial.steps.map((s) => s.action)).toEqual(["submitted", "skipped"]);
    const update = orders.find((order) => order.kind === "update")!;
    expect(update.product_version).toBe("20.0");
    expect(orders.every((order) => "panel_subscription" in order)).toBe(true);
    session.role = "developer"; // a finance member: the trial is not for them
    const mine = await data<Order[]>("GET", "/orders");
    expect(mine.some((order) => order.id === trial.id)).toBe(false);
  });

  it("enters an order of a Product with the Product's modules", async () => {
    const made = await data<Order>("POST", "/orders", {
      customer_name: "Gaza Sweets",
      solution: "Retail POS",
      product: "retail-pos",
      modules: [],
      project: "acme-retail",
      branch: "main",
      finance: { amount: "100", currency: "USD", term: "monthly" },
    });
    expect(made.modules).toEqual(["retail_pos", "retail_loyalty", "retail_vouchers"]);
  });

  it("shows a finance member the terms only, never the technical part", async () => {
    session.role = "developer"; // no orders.manage: Sara counts as a member of the finance layer
    const orders = await data<Order[]>("GET", "/orders");
    expect(orders.length).toBeGreaterThan(0);
    for (const order of orders) {
      expect(order.view).toBe("finance");
      expect(order.finance).toBeDefined();
      expect(order.modules).toBeUndefined();
      expect(order.branch).toBeUndefined();
    }
  });

  it("lets a member answer only their own layer, once, at the version they saw", async () => {
    session.role = "developer";
    const orders = await data<Order[]>("GET", "/orders");
    const waiting = orders.find((order) => order.waiting_for?.kind === "finance")!;
    const technical = orders.find((order) => order.waiting_for?.kind === "technical")!;
    expect((await call("POST", `/orders/${technical.id}/approve`, {})).status).toBe(403);
    expect((await call("POST", `/orders/${waiting.id}/approve`, { version: waiting.version + 1 })).status).toBe(409);
    expect((await call("POST", `/orders/${waiting.id}/return`, {})).status).toBe(400);
    const approved = await data<Order>("POST", `/orders/${waiting.id}/approve`, { version: waiting.version });
    expect(approved.waiting_for?.kind).toBe("technical");
    expect((await call("POST", `/orders/${waiting.id}/approve`, {})).status).toBe(403);
  });
});

describe("demo client portal", () => {
  it("shows the head the ended subscription and the others a notice", async () => {
    session.role = "client";
    const items = await data<ClientSubscription[]>("GET", "/client/subscriptions");
    const head = items.filter((item) => item.head);
    const others = items.filter((item) => !item.head);
    expect(head.some((item) => item.ended && item.ends_at)).toBe(true);
    expect(others.length).toBeGreaterThan(0);
    for (const item of others) expect(Object.keys(item).sort()).toEqual(["ended", "head", "id", "solution", "status"]);
    expect((await call("GET", "/suggestions")).status).toBe(403);
  });
});

describe("demo suggestions", () => {
  it("counts one vote per person", async () => {
    const [first] = await data<Suggestion[]>("GET", "/suggestions");
    const on = await data<Suggestion>("POST", `/suggestions/${first!.id}/vote`, { on: true });
    const again = await data<Suggestion>("POST", `/suggestions/${first!.id}/vote`, { on: true });
    expect(again.votes).toBe(on.votes);
    const off = await data<Suggestion>("POST", `/suggestions/${first!.id}/vote`, { on: false });
    expect(off.votes).toBe(on.votes - 1);
  });
});

describe("demo bookings", () => {
  const book = async (extra: Record<string, unknown>) => {
    const [first] = await data<{ id: string; label: string }[]>("GET", "/demo-requests");
    return call("POST", `/demo-requests/${first!.id}/schedule`, {
      assignees: ["karim"],
      start: new Date(Date.now() + 40 * 86_400_000).toISOString(),
      minutes: 60,
      ...extra,
    });
  };

  it("offers the sources and names every request, with or without a solution", async () => {
    (await import("./projects")).seedProjects();
    const answerBody = (await call("GET", "/demo-requests")).body as {
      data: { label: string }[];
      meta: { demo_sources: { sources: string[]; projects: { id: string }[] } };
    };
    expect(answerBody.meta.demo_sources.sources).toEqual(["product", "branch", "plain"]);
    expect(answerBody.meta.demo_sources.projects.length).toBeGreaterThan(0);
    expect(answerBody.data.every((request) => request.label.length > 0)).toBe(true);
    const made = await data<{ id: string }>("POST", "/demo-requests", { name: "Lena", email: "lena@example.com" });
    const listed = await data<{ id: string; label: string }[]>("GET", "/demo-requests");
    expect(listed.find((request) => request.id === made.id)?.label).toBe("Odoo");
  });

  it("refuses a branch demo without a project and makes a plain demo", async () => {
    expect((await book({ demo_source: "branch", project: "nope", branch: "main" })).status).toBe(404);
    expect((await book({ demo_source: "plain", version: "19.0" })).status).toBe(200);
  });

  it("does not offer a shut project and refuses a demo from it or from a closed branch", async () => {
    (await import("./projects")).seedProjects();
    (await import("./clients")).seedClients(); // re-seeding the projects drops the client access: seed it again
    const answerBody = (await call("GET", "/demo-requests")).body as {
      meta: { demo_sources: { projects: { id: string }[] } };
    };
    const offered = answerBody.meta.demo_sources.projects.map((p) => p.id);
    expect(offered).toContain("acme-retail");
    expect(offered).not.toContain("zahra-clinic"); // closed by its client: shut to the demo's person
    const shut = await book({ demo_source: "branch", project: "zahra-clinic", branch: "main" });
    expect(shut.status).toBe(403);
    expect(String((shut.body as { detail?: string }).detail)).toContain("closed by its client");
    const held = await book({ demo_source: "branch", project: "acme-retail", branch: "main" });
    expect(held.status).toBe(409); // the branch main is closed by the client
    expect(String((held.body as { detail?: string }).detail)).toContain("locked or closed");
  });
});
