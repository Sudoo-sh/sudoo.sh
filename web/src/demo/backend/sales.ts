// Selling in the demo (src/sudoo/sales/, web/v1/orders.py, demo_requests.py, subscriptions.py, suggestions.py):
// orders at each step of the approval chain, demo requests waiting and booked, subscriptions active, ending and ended,
// and a Suggestions board. Sara is in the finance layer and a demo specialist: as an administrator she sees every
// order; with a role without orders.manage (Developer, Viewer) she sees the finance part of the finance layer's
// orders only, as the server cuts it. Maya (the client portal) is the head of two customers' subscriptions.

import type { Permission } from "@/api/types";
import type {
  ClientSubscription,
  DemoRequest,
  Layer,
  Order,
  OrderStep,
  PlacementResource,
  PlacementServer,
  TimelineStep,
  Specialist,
  Subscription,
  Suggestion,
} from "@/api/sales";
import { CLIENT_ME, closedIn, describeSwitch } from "./access";
import { products } from "./catalog";
import { created, none, ok, route } from "./api";
import { branchNames, projects, shutOut, stageOf } from "./projects";
import { ME, record, roleInfo, session, setting, users } from "./state";
import { DAY, HOUR, MINUTE, OPENED, Problem, hex, iso } from "./util";

const can = (permission: Permission) => roleInfo(session.role).permissions.includes(permission);
const zone = () => String(setting("timezone") ?? "UTC");
const nameOf = (user: string) => users.find((u) => u.name === user)?.display_name ?? user;

const layers: Layer[] = [
  { id: "finance", name: "Finance", kind: "finance", members: ["omar", ME] },
  { id: "technical", name: "Tech lead", kind: "technical", members: ["karim", "lena"] },
];
const specialists: Specialist[] = [
  { name: ME, hours: "" },
  { name: "karim", hours: "sun-thu 09:00-13:00" },
];
const leads: string[] = ["karim"];
export const brand = { name: "Plum Partners", logo: false, logo_url: null as string | null };

/** The servers of the demo and the figures their agents "reported" (resource: now, after this instance). */
const DEMO_SERVERS: { id: string; name: string; region: string; figures: Record<string, [number, number]> | null }[] = [
  { id: "main", name: "Frankfurt 1", region: "eu-central", figures: { memory: [52, 61], cpu: [30, 36], disk: [44, 47], instances: [40, 50] } },
  { id: "eu2", name: "Frankfurt 2", region: "eu-central", figures: { memory: [78, 86], cpu: [55, 61], disk: [62, 64], instances: [70, 80] } },
  { id: "dub1", name: "Dubai 1", region: "me-central", figures: null },
]; // prettier-ignore
const warnPercent = () => Number(setting("orders_placement_warn_percent") ?? 80);
const hardPercent = () => Number(setting("orders_placement_hard_percent") ?? 100);
const fullAction = () => (setting("orders_placement_full_action") === "block" ? "block" : "warn");

function placementServers(): PlacementServer[] {
  return DEMO_SERVERS.map((s, index) => {
    const resources = Object.entries(s.figures ?? {}).map(([resource, [now, after]]) => ({
      resource: resource as PlacementResource["resource"],
      now,
      after,
      threshold: warnPercent(),
      warn: after > warnPercent(),
      over: after > hardPercent(),
    }));
    return {
      id: s.id, name: s.name, region: s.region, suggested: index === 0, available: resources.length > 0, resources,
      warn: resources.some((r) => r.warn), over: resources.some((r) => r.over),
    };
  });
} // prettier-ignore

type DemoOrder = Omit<Order, "view" | "waiting_for" | "can_decide" | "panel_subscription"> & { layer: number | null };
const orders: DemoOrder[] = [];
const requests: DemoRequest[] = [];
/** What the demo is of in words (sales/demos.py label): the solution, else the Product, else "Odoo". */
const label = (r: { solution: string; product?: string }) => r.solution.trim() || r.product || "Odoo";
const subscriptions: Subscription[] = [];
const suggestions: (Omit<Suggestion, "votes" | "voted" | "mine" | "by_name"> & { voters: string[] })[] = [];

function step(layer: Layer | null, action: OrderStep["action"], by: string, at: number, reason = ""): OrderStep {
  return {
    layer: layer?.id ?? "",
    layer_name: layer?.name ?? "",
    kind: layer?.kind ?? "",
    action,
    by,
    at: iso(at),
    reason,
  };
}

export function seedSales() {
  orders.length = requests.length = subscriptions.length = suggestions.length = 0;
  const [finance, technical] = layers as [Layer, Layer];
  const order = (
    customer_name: string,
    solution: string,
    status: Order["status"],
    layer: number | null,
    steps: OrderStep[],
    extra: Partial<DemoOrder> = {},
  ): DemoOrder => ({
    id: hex(12),
    version: steps.length,
    status,
    layer,
    customer: "",
    customer_name,
    solution,
    created_by: ME,
    created_at: steps[0]?.at ?? null,
    source: "panel",
    steps,
    modules: ["sale_custom", "stock_custom"],
    project: "acme-retail",
    branch: "main",
    product: "",
    finance: {
      amount: "1200",
      currency: "USD",
      term: "yearly",
      updates: "follow",
      payment: "Bank transfer",
      reference: "INV-2026-114",
    },
    ...extra,
  });
  orders.push(
    order("Acme Trading", "Retail Starter", "pending", 0, [step(finance, "submitted", ME, OPENED - 3 * HOUR)], {
      customer: CLIENT_ME,
      customer_email: "huda@acme-trading.example",
    }),
    // a free trial the store pushed: nothing for finance to approve, straight to the technical layer
    order(
      "Gaza Sweets",
      "Retail & POS",
      "pending",
      1,
      [
        step(technical, "submitted", "api:store", OPENED - 2 * HOUR),
        {
          ...step(null, "skipped", "system", OPENED - 2 * HOUR, "A free trial: nothing for finance to approve."),
          kind: "finance",
        },
      ],
      {
        source: "api",
        created_by: "api:store",
        product: "retail-pos",
        product_version: "19.0",
        modules: ["retail_pos", "retail_loyalty", "retail_vouchers"],
        project: "acme-retail",
        trial_ends_at: iso(OPENED + 13 * DAY),
        finance: {
          amount: "0",
          currency: "USD",
          term: "monthly",
          updates: "follow",
          payment: "trial",
          reference: "so_7f3a",
          options: ["priority-support"],
          trial_days: 14,
        },
      },
    ),
    // a paid update the store pushed: the customer moves to the Product's newer version
    order("Cedar Hotels", "Retail & POS", "pending", 0, [step(finance, "submitted", "api:store", OPENED - HOUR)], {
      kind: "update",
      source: "api",
      created_by: "api:store",
      product: "retail-pos",
      product_version: "20.0",
      modules: ["retail_pos", "retail_loyalty", "retail_vouchers"],
      project: "cedar-hotels",
      finance: {
        amount: "450",
        currency: "USD",
        term: "yearly",
        updates: "stay",
        payment: "paddle",
        reference: "so_8c21",
        options: ["priority-support", "setup"],
      },
    }),
    order(
      "Nile Logistics",
      "Warehouse Plus",
      "pending",
      1,
      [step(finance, "submitted", ME, OPENED - 2 * DAY), step(finance, "approved", "omar", OPENED - DAY)],
      {
        project: "nile-logistics",
        modules: ["stock_barcode_custom", "fleet_routes"],
        finance: {
          amount: "3400",
          currency: "USD",
          term: "2y",
          updates: "stay",
          payment: "Card, paid",
          reference: "INV-2026-109",
        },
      },
    ),
    order(
      "Zahra Clinic",
      "Clinic Appointments",
      "returned",
      null,
      [
        step(finance, "submitted", ME, OPENED - 4 * DAY),
        step(
          finance,
          "returned",
          "omar",
          OPENED - 3 * DAY,
          "The bank transfer has not arrived yet. Send it again once it has.",
        ),
      ],
      {
        project: "zahra-clinic",
        modules: ["clinic_appointments"],
        finance: {
          amount: "90",
          currency: "USD",
          term: "monthly",
          updates: "follow",
          payment: "Bank transfer",
          reference: "INV-2026-101",
        },
      },
    ),
    // approved, and the panel could not make the production instance yet: it waits for room
    order(
      "Bright Dental",
      "Clinic Appointments",
      "waiting_capacity",
      null,
      [
        step(finance, "submitted", "api:store", OPENED - 5 * HOUR),
        step(finance, "approved", "omar", OPENED - 4 * HOUR),
        step(technical, "approved", "karim", OPENED - 3 * HOUR),
      ],
      {
        project: "bright-dental",
        modules: ["clinic_appointments"],
        provision: {
          instance: "",
          reason: "The server has its maximum of 12 instances.",
          since: iso(OPENED - 3 * HOUR),
          tries: 4,
          last: iso(OPENED - 20 * MINUTE),
        },
        finance: {
          amount: "90",
          currency: "USD",
          term: "monthly",
          updates: "follow",
          payment: "Bank transfer",
          reference: "INV-2026-117",
        },
      },
    ),
    order(
      "Cedar Hotels",
      "Hotel Front Desk",
      "installed",
      null,
      [
        step(finance, "submitted", ME, OPENED - 20 * DAY),
        step(finance, "approved", "omar", OPENED - 19 * DAY),
        step(technical, "approved", "karim", OPENED - 18 * DAY),
      ],
      {
        project: "cedar-hotels",
        instance: "cedar-prod",
        modules: ["hotel_front_desk"],
        finance: {
          amount: "2400",
          currency: "USD",
          term: "yearly",
          updates: "follow",
          payment: "Card, paid",
          reference: "INV-2026-088",
        },
      },
    ),
  );

  const request = (
    name: string,
    company: string,
    solution: string,
    status: DemoRequest["status"],
    extra: Partial<DemoRequest> = {},
  ): DemoRequest => ({
    id: hex(12),
    name,
    email: `${name.split(" ")[0]!.toLowerCase()}@${company.split(" ")[0]!.toLowerCase()}.example`,
    company,
    language: "en",
    solution,
    product: "",
    note: "",
    preferred: "",
    status,
    source: "client",
    assignee: null,
    assignee_name: null,
    start: null,
    end: null,
    minutes: null,
    instance: null,
    created_at: iso(OPENED - 5 * HOUR),
    history: [],
    ...extra,
  });
  const nextDay = (days: number, hour: number) => {
    const day = new Date(OPENED + days * DAY);
    day.setUTCHours(hour, 0, 0, 0);
    return day.getTime();
  };
  const booked = (at: number, who: string) => ({
    assignee: who,
    assignees: [who],
    assignee_name: nameOf(who),
    start: iso(at),
    end: iso(at + HOUR),
    minutes: 60,
  });
  requests.push(
    request("Huda Ali", "Gaza Sweets", "Retail & POS", "new", {
      product: "retail-pos",
      preferred: "Sunday or Monday morning",
      note: "Point of sale and stock",
    }),
    request("Tariq Mansour", "Mansour Pharmacy", "Clinic Appointments", "new", {
      preferred: "Any afternoon",
      source: "api",
      language: "ar",
    }),
    request("Lena Weber", "Weber Logistics", "Retail & POS", "scheduled", {
      ...booked(nextDay(1, 7), "karim"),
      product: "retail-pos",
      instance: "demo-retail-pos",
    }),
    request("Rami Saad", "Saad Hotels", "Hotel Front Desk", "scheduled", booked(nextDay(3, 9), ME)),
    request("Noor Haddad", "Haddad Trading", "Retail Starter", "done", {
      ...booked(nextDay(-4, 8), ME),
      source: "panel",
    }),
  );

  const subscription = (
    customer_name: string,
    solution: string,
    project: string,
    endsIn: number | null,
    status: Subscription["status"],
    extra: Partial<Subscription> = {},
  ): Subscription => {
    const ends = endsIn == null ? null : endOfDay(OPENED + endsIn * DAY);
    return {
      id: hex(12),
      order: null,
      customer: "",
      customer_name,
      project,
      branch: "main",
      instance: `${project.split("-")[0]}-prod`,
      solution,
      modules: ["sale_custom"],
      term: "yearly",
      status,
      starts_at: iso(OPENED - 300 * DAY),
      ends_at: iso(ends),
      ends_on: ends == null ? null : dayIn(ends),
      days_left: ends == null || status !== "active" ? null : (ends - Date.now()) / DAY,
      reminders: [],
      end: {},
      reactivate_until: status === "ended" && ends != null ? iso(ends + 30 * DAY) : null,
      history: [],
      reactivation: null,
      ...extra,
    };
  };
  subscriptions.push(
    subscription("Acme Trading", "Retail Starter", "acme-retail", 3, "active", {
      customer: CLIENT_ME,
      reminders: ["7", "3.5"],
    }),
    subscription("Cedar Hotels", "Hotel Front Desk", "cedar-hotels", 64, "active", { term: "yearly" }),
    subscription("Zahra Clinic", "Clinic Appointments", "zahra-clinic", -2, "ended", {
      customer: CLIENT_ME,
      term: "monthly",
      end: { done: ["backup", "uninstall"], finished_at: iso(OPENED - 2 * DAY + 10 * MINUTE) },
    }),
    subscription("Acme Trading", "Loyalty Cards", "acme-retail", -1, "ended", {
      customer: "acme-owner",
      end: { done: ["backup", "uninstall"], finished_at: iso(OPENED - DAY) },
    }),
    subscription("Nile Logistics", "Warehouse Plus", "nile-logistics", null, "active", { term: "lifetime" }),
  );

  suggestions.push(
    {
      id: hex(12),
      title: "A Product for dental clinics",
      body: "Appointments, patient files and reminders by SMS. Three customers asked for it this month.",
      kind: "product",
      by: "karim",
      at: iso(OPENED - 6 * DAY),
      status: "planned",
      reply: {
        text: "Planned for next quarter, starting from Clinic Appointments.",
        by: "sara",
        by_name: "Sara Nassar",
        at: iso(OPENED - 2 * DAY),
      },
      voters: ["karim", "lena", "omar", "ines"],
      comments: [
        {
          id: hex(6),
          by: "lena",
          by_name: nameOf("lena"),
          at: iso(OPENED - 5 * DAY),
          text: "Zahra Clinic would buy it at once.",
        },
      ],
    },
    {
      id: hex(12),
      title: "Starter data with a full year of sales for demos",
      body: "Our demos look empty in the reports. A year of invoices and stock moves would help.",
      kind: "starter_data",
      by: "lena",
      at: iso(OPENED - 3 * DAY),
      status: "new",
      reply: null,
      voters: ["lena", "sara"],
      comments: [],
    },
    {
      id: hex(12),
      title: "Show the customer's subscriptions on the project page",
      body: "",
      kind: "feature",
      by: "omar",
      at: iso(OPENED - 9 * DAY),
      status: "done",
      reply: {
        text: "Done: the Subscriptions page lists them per project.",
        by: "karim",
        by_name: nameOf("karim"),
        at: iso(OPENED - DAY),
      },
      voters: ["omar"],
      comments: [],
    },
  );
}

function offset(at: number): number {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      timeZone: zone(),
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    })
      .formatToParts(new Date(at))
      .map((p) => [p.type, p.value]),
  );
  const n = (key: string) => Number(parts[key] ?? 0);
  return Date.UTC(n("year"), n("month") - 1, n("day"), n("hour"), n("minute"), n("second")) - at;
}
/** The last second of the day `at` falls on, in the demo's time zone (the panel's round_end). */
function endOfDay(at: number): number {
  const local = new Date(at + offset(at));
  const next = Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate() + 1);
  return next - offset(next) - 1000;
}
const dayIn = (at: number) => new Date(at + offset(at)).toISOString().slice(0, 10);

// ---------------------------------------------------------------- overview and settings

function myLayers() {
  return layers.filter((layer) => layer.members.includes(ME));
}

route("GET", "/sales", () => {
  if (session.role === "client") throw new Problem(403, "Client accounts use the client portal only.");
  return ok({
    gate: { state: "on", until: null },
    show_selling: setting("sales_enabled") !== false,
    on_hold: setting("odoo_enabled") === false ? { store_told: true } : null,
    me: {
      layers: myLayers().map(({ id, name, kind }) => ({ id, name, kind })),
      specialist: specialists.some((s) => s.name === ME),
      lead: leads.includes(ME) || can("suggestions.manage"),
    },
    timezone: zone(),
    demo_instances: true,
    suggestions: true,
    ...(can("orders.manage") ? { layers } : {}),
    ...(can("demos.manage") ? { specialists, default_hours: "mon-fri 09:00-17:00" } : {}),
    ...(can("suggestions.manage") ? { leads } : {}),
  });
});
route("PUT", "/sales/layers", ({ body }) => {
  if (!can("orders.manage")) throw new Problem(403, "Your role cannot change the approval layers.");
  const given = body.layers as Layer[];
  const kinds = given.map((layer) => layer.kind);
  if (
    !kinds.includes("finance") ||
    !kinds.includes("technical") ||
    kinds.lastIndexOf("finance") > kinds.indexOf("technical")
  )
    throw new Problem(400, "Every finance layer comes before every technical layer: payment first, then installation.");
  layers.splice(0, layers.length, ...given);
  record(ME, "order layers changed");
  return ok(layers);
});
route("PUT", "/sales/specialists", ({ body }) => {
  if (!can("demos.manage")) throw new Problem(403, "Your role cannot change the specialists.");
  specialists.splice(0, specialists.length, ...(body.specialists as Specialist[]));
  record(ME, "demo specialists changed");
  return ok(specialists);
});
route("PUT", "/sales/leads", ({ body }) => {
  leads.splice(0, leads.length, ...(body.leads as string[]));
  return ok(leads);
});
route("GET", "/company/brand", () => ok(brand));
route("PUT", "/company/brand", ({ body }) => {
  if (typeof body.name === "string") brand.name = body.name;
  if (typeof body.logo === "string") {
    brand.logo = true;
    brand.logo_url = `data:image/png;base64,${body.logo}`;
  }
  if (body.remove_logo) Object.assign(brand, { logo: false, logo_url: null });
  return ok(brand);
});

// ---------------------------------------------------------------- orders

// the timed steps of an order (a stand-in for sales/timeline.py): only what the demo order record holds
function demoTimeline(order: DemoOrder): TimelineStep[] {
  const at = (s?: { at: string | null }) => s?.at ?? null;
  const item = (id: string, name: string, state: TimelineStep["state"], start: string | null, end: string | null, more: Partial<TimelineStep> = {}): TimelineStep => ({
    id, name, state, started_at: start, ended_at: end, running_for: null, retries: 0, stuck: false, observed: true, detail: "", ...more,
  }); // prettier-ignore
  const first = order.steps[0];
  const list: TimelineStep[] = [item("order_received", "Order received", "done", at(first), at(first))];
  let waiting = true;
  for (const layer of layers) {
    const done = order.steps.find((s) => s.layer === layer.id && s.action === "approved");
    if (done) list.push(item(`approval_${layer.id}`, `Approval: ${layer.name}`, "done", at(done), at(done)));
    else {
      const running = waiting && order.layer != null && layers[order.layer]?.id === layer.id;
      list.push(item(`approval_${layer.id}`, `Approval: ${layer.name}`, running ? "running" : "pending", null, null));
      if (running) waiting = false;
    }
  }
  const approved = order.steps.filter((s) => s.action === "approved").length >= layers.length;
  const status: string = order.status;
  const wait = status === "waiting_capacity";
  const made = status === "installing" || status === "installed" || status === "completed";
  const since = order.provision?.since ?? null;
  list.push(
    item("capacity_server", "Capacity and server chosen", wait ? "running" : approved ? "done" : "pending", since, null, {
      retries: order.provision?.tries ?? 0,
      detail: order.provision?.reason ?? "",
      running_for: wait && since ? Math.max(Math.round((Date.now() - Date.parse(since)) / 1000), 0) : null,
      stuck: wait,
    }),
    item("instance_created", "Instance and database created", made ? "done" : "pending", null, null),
    item("build_install", "First build and module install", status === "installing" ? "running" : made && status !== "installing" ? "done" : "pending", null, null),
    item("dns_https", "DNS and HTTPS", made && status !== "installing" ? "done" : "pending", null, null, { observed: false }),
    item("access_link", "Access link ready", made && status !== "installing" ? "done" : "pending", null, null, { observed: false }),
  ); // prettier-ignore
  return list;
}

function view(order: DemoOrder): Order | null {
  const current = order.layer != null ? layers[order.layer] : undefined;
  const base = {
    ...order,
    panel_subscription: order.subscription ?? (order.kind && order.kind !== "new" ? (order.renews ?? null) : null),
    waiting_for: current ? { id: current.id, name: current.name, kind: current.kind } : null,
    can_decide:
      Boolean(current?.members.includes(ME)) && !order.steps.some((s) => s.action === "approved" && s.by === ME),
  };
  const timed = {
    timeline: demoTimeline(order),
    poll_seconds: ["approved", "waiting_capacity", "installing"].includes(order.status) ? 10 : null,
  };
  if (can("orders.manage")) return { ...base, ...timed, view: "all" };
  const mine = myLayers().filter(
    (layer) => layer.id === current?.id || order.steps.some((s) => s.layer === layer.id && s.action !== "submitted"),
  );
  if (!mine.length) return null;
  const kinds = new Set(mine.map((layer) => layer.kind));
  const shown: Order = { ...base, view: kinds.size === 2 ? "all" : kinds.has("finance") ? "finance" : "technical" };
  if (!kinds.has("technical"))
    for (const key of ["modules", "project", "branch", "instance", "product"] as const) delete shown[key];
  if (!kinds.has("finance")) delete shown.finance;
  if (kinds.has("technical")) Object.assign(shown, timed);
  shown.steps = order.steps.map((s) => (s.kind && !kinds.has(s.kind) ? { ...s, reason: "" } : s));
  return shown;
}
const findOrder = (id: string) => {
  const found = orders.find((order) => order.id === id);
  const shown = found && view(found);
  if (!found || !shown) throw new Problem(404, "There is no such order.");
  return found;
};

route("GET", "/orders", () => {
  const shown = orders.map(view).filter((order): order is Order => order !== null);
  return ok(shown, { manage: can("orders.manage"), count: shown.length });
});
route("POST", "/orders", ({ body }) => {
  if (!can("orders.manage")) throw new Problem(403, "Your role cannot enter orders.");
  const finance = (body.finance ?? {}) as NonNullable<Order["finance"]>;
  const made: DemoOrder = {
    id: hex(12),
    version: 1,
    status: "pending",
    layer: 0,
    customer: String(body.customer ?? ""),
    customer_name: String(body.customer_name ?? ""),
    solution: String(body.solution ?? ""),
    created_by: ME,
    created_at: iso(Date.now()),
    source: "panel",
    steps: [step(layers[0]!, "submitted", ME, Date.now())],
    modules: (body.modules as string[] | undefined)?.length
      ? (body.modules as string[])
      : [...(products.get(String(body.product ?? ""))?.modules ?? [])],
    project: String(body.project ?? ""),
    branch: String(body.branch ?? "main"),
    product: String(body.product ?? ""),
    finance: {
      amount: finance.amount ?? "",
      currency: finance.currency ?? "USD",
      term: finance.term ?? "monthly",
      updates: "stay",
      payment: "",
      reference: "",
    },
  };
  orders.unshift(made);
  record(ME, "order entered", { detail: `${made.project} ${made.branch}: ${made.solution}` });
  return created(view(made));
});
route("GET", "/orders/:id", ({ params }) => ok(view(findOrder(params.id!))));
for (const action of ["approve", "return"] as const)
  route("POST", `/orders/:id/${action}`, ({ params, body }) => {
    const order = findOrder(params.id!);
    const shown = view(order)!;
    if (body.version != null && body.version !== order.version)
      throw new Problem(409, "Someone else answered this order a moment ago. Look at it again.");
    if (!shown.can_decide) throw new Problem(403, "This order waits for another layer.");
    const layer = layers[order.layer!]!;
    if (action === "approve" && body.server && order.layer! + 1 >= layers.length) {
      const where = placementServers().find((s) => s.id === body.server);
      if (!where) throw new Problem(400, "This server is not one the order may go on.");
      if (where.over && fullAction() === "block")
        throw new Problem(
          409,
          `${where.name} cannot take it: it would be above ${hardPercent()}%. Choose a server with room.`,
        );
      if (where.warn && body.override !== true)
        throw new Problem(
          409,
          `${where.name} is nearly full. Tick "place it anyway" to use it, or choose another server.`,
        );
      order.placement = { server: where.id, name: where.name, by: ME, overridden: where.warn };
      if (where.warn)
        record(ME, "order placed on a server above its warning", { detail: `${order.project}: ${where.name}` });
    }
    if (action === "return" && !String(body.reason ?? "").trim())
      throw new Problem(400, "Say why the order goes back: the reason stays in its history.");
    order.steps.push(
      step(layer, action === "approve" ? "approved" : "returned", ME, Date.now(), String(body.reason ?? "")),
    );
    order.version += 1;
    if (action === "return") Object.assign(order, { status: "returned", layer: null });
    else if (order.layer! + 1 >= layers.length)
      Object.assign(order, { status: "installed", layer: null, instance: `${order.project}-prod` });
    else order.layer! += 1;
    record(ME, `order ${action === "approve" ? "approved" : "returned"}`, {
      detail: `${order.project}: ${order.solution}`,
    });
    return ok(view(order));
  });
route("GET", "/placement/servers", () => ok(DEMO_SERVERS.map(({ id, name, region }) => ({ id, name, region }))));
route("GET", "/orders/:id/placement", ({ params }) => {
  const order = findOrder(params.id!);
  const shown = view(order);
  if (!shown || !("modules" in shown)) throw new Problem(403, "Only people who see the technical part of an order see where it goes.");
  const last = order.layer != null && order.layer + 1 >= layers.length;
  const mode = String(setting("orders_placement_mode") ?? "approver_chooses");
  return ok({
    mode,
    can_choose: mode === "approver_chooses" && shown.can_decide && last,
    chosen: order.placement ?? null,
    full_action: fullAction(),
    hard_percent: hardPercent(),
    servers: placementServers(),
    suggested: "main",
    hidden: [],
    roomier: "main",
  });
}); // prettier-ignore
route("POST", "/orders/:id/retry", ({ params }) => {
  const order = findOrder(params.id!);
  if (order.status !== "waiting_capacity" && !order.provision?.attention)
    throw new Problem(409, "Only an order that waits for capacity or needs attention can be tried again.");
  Object.assign(order, { status: "installing", provision: undefined });
  return created(view(order));
});
route("POST", "/orders/:id/resubmit", ({ params }) => {
  const order = findOrder(params.id!);
  if (order.status !== "returned") throw new Problem(409, "Only a returned order can be sent again.");
  order.steps.push(step(layers[0]!, "resubmitted", ME, Date.now()));
  Object.assign(order, { status: "pending", layer: 0, version: order.version + 1 });
  return ok(view(order));
});
route("POST", "/orders/:id/cancel", ({ params, body }) => {
  const order = findOrder(params.id!);
  order.steps.push(step(null, "cancelled", ME, Date.now(), String(body.reason ?? "")));
  Object.assign(order, { status: "cancelled", layer: null, version: order.version + 1 });
  return ok(view(order));
});

// ---------------------------------------------------------------- demo requests

route("GET", "/demo-requests", () => {
  const manage = can("demos.manage");
  const shown = manage ? requests : requests.filter((r) => r.assignee === ME);
  if (!manage && !specialists.some((s) => s.name === ME)) throw new Problem(403, "Your role cannot see demo requests.");
  return ok(
    shown.map((r) => ({ ...r, label: label(r) })),
    {
      manage,
      timezone: zone(),
      minutes: 60,
      slot_minutes: 30,
      days_ahead: 30,
      specialists: specialists.map((s) => s.name),
      demo_instances: true,
      demo_sources: {
        sources: ["product", "branch", "plain"],
        versions: ["16.0", "17.0", "18.0", "19.0", "20.0"],
        editions: ["community", "enterprise"],
        projects: [...projects.values()]
          // a plain project, the Workspace's and a project shut to this person (closed by its client) are not offered
          .filter((p) => !p.plain && p.id !== "cedar-hotels" && !shutOut(p))
          .map((p) => ({ id: p.id, name: p.name, version: p.version })),
      },
    },
  );
});
route("GET", "/demo-requests/slots", ({ query }) => {
  const day = query.get("day") ?? "";
  const minutes = Number(query.get("minutes") ?? 60);
  const [y, m, d] = day.split("-").map(Number);
  const weekday = new Date(Date.UTC(y!, m! - 1, d!)).getUTCDay();
  if (weekday === 5 || weekday === 6) return ok([], { day, minutes, timezone: zone() });
  const found = [];
  for (let minute = 9 * 60; minute + minutes <= 17 * 60; minute += 30) {
    const wall = Date.UTC(y!, m! - 1, d!, Math.floor(minute / 60), minute % 60);
    const at = wall - offset(wall);
    if (at < Date.now()) continue;
    const free = specialists
      .filter((s) => (s.name === "karim" ? minute + minutes <= 13 * 60 : true))
      .filter(
        (s) =>
          !requests.some(
            (r) =>
              r.assignee === s.name &&
              r.status === "scheduled" &&
              Math.abs(Date.parse(r.start!) - at) < minutes * MINUTE,
          ),
      )
      .map((s) => ({ name: s.name, display_name: nameOf(s.name) }));
    if (free.length) found.push({ start: iso(at), free });
  }
  return ok(found, { day, minutes, timezone: zone() });
});
route("POST", "/demo-requests", ({ body }) => {
  const made: DemoRequest = {
    id: hex(12),
    name: String(body.name ?? ""),
    email: String(body.email ?? ""),
    company: String(body.company ?? ""),
    language: body.language === "ar" ? "ar" : "en",
    solution: String(body.solution ?? ""),
    product: "",
    note: String(body.note ?? ""),
    preferred: String(body.preferred ?? ""),
    status: "new",
    source: "panel",
    assignee: null,
    assignee_name: null,
    start: null,
    end: null,
    minutes: null,
    instance: null,
    created_at: iso(Date.now()),
    history: [],
  };
  requests.unshift(made);
  return created(made);
});
const findRequest = (id: string) => {
  const found = requests.find((r) => r.id === id);
  if (!found) throw new Problem(404, "There is no such request.");
  return found;
};
const assigneesOf = (r: DemoRequest) => r.assignees ?? (r.assignee ? [r.assignee] : []);
const clashOf = (name: string, start: number, end: number, other: string) =>
  requests.find(
    (r) =>
      r.id !== other &&
      r.status === "scheduled" &&
      assigneesOf(r).includes(name) &&
      start < Date.parse(r.end!) &&
      Date.parse(r.start!) < end,
  );
const clockIn = (at: number) => new Date(at + offset(at)).toISOString().slice(11, 16);

route("GET", "/demo-requests/availability", ({ query }) => {
  const start = Date.parse(query.get("start") ?? "");
  const end = Date.parse(query.get("end") ?? "");
  if (!(start < end)) throw new Problem(400, "The end must come after the start.");
  const other = query.get("request") ?? "";
  return ok(
    specialists.map((s) => {
      const found = clashOf(s.name, start, end, other);
      const local = new Date(start + offset(start));
      const minute = local.getUTCHours() * 60 + local.getUTCMinutes() + (end - start) / MINUTE;
      const hours = !found && (s.name === "karim" ? minute > 13 * 60 : minute > 17 * 60);
      return {
        name: s.name,
        display_name: nameOf(s.name),
        free: !found && !hours,
        reason: found ? `${nameOf(s.name)} is busy` : hours ? `${nameOf(s.name)} does not work then` : null,
        busy: found ? [found.start, found.end] : null,
        hours,
      };
    }),
    { timezone: zone() },
  );
});
route("POST", "/demo-requests/:id/schedule", ({ params, body }) => {
  const found = findRequest(params.id!);
  const names = (body.assignees as string[] | undefined) ?? (body.assignee ? [String(body.assignee)] : []);
  if (!names.length) throw new Problem(400, "Choose at least one specialist.");
  const at = Date.parse(String(body.start));
  const end = body.end ? Date.parse(String(body.end)) : at + Number(body.minutes ?? 60) * MINUTE;
  if (!(at < end)) throw new Problem(400, "The end must come after the start.");
  for (const name of names) {
    const other = clashOf(name, at, end, found.id);
    if (other)
      throw new Problem(
        409,
        `${nameOf(name)} is busy ${clockIn(Date.parse(other.start!))}-${clockIn(Date.parse(other.end!))}: the demo of ${label(other)} for ${other.name}.`,
      );
  }
  Object.assign(found, {
    status: "scheduled",
    assignee: names[0],
    assignees: names,
    assignee_names: names.map(nameOf),
    assignee_name: names.map(nameOf).join(", "),
    start: iso(at),
    end: iso(end),
    minutes: Math.round((end - at) / MINUTE),
  });
  const source = String(body.demo_source ?? (body.demo_instance ? "product" : "none"));
  if (!found.instance && source !== "none") {
    const short = found.id.slice(0, 8);
    if (source === "product" && found.product) found.instance = `demo-${found.product}`;
    else if (source === "branch") {
      const project = projects.get(String(body.project ?? ""));
      const branch = String(body.branch ?? "");
      if (!project || project.plain) throw new Problem(404, "Choose a project with a repository that you can see.");
      if (shutOut(project))
        throw new Problem(
          403,
          `The project ${project.id} is closed by its client: only the client and the people it lets in may open it. Ask the client for access (Request access).`,
        );
      if (!branchNames(project).includes(branch)) throw new Problem(400, "Choose a branch.");
      if (
        project.access.locks[branch] ||
        project.access.locks["*"] ||
        closedIn(project.access, branch) ||
        describeSwitch(project.access, branch)?.locked
      )
        throw new Problem(409, `${branch} of ${project.id} is locked or closed: no demo instance is made there.`);
      if (stageOf(project, branch) === "production")
        throw new Problem(409, `${branch} of ${project.id} is in production: a demo runs on another branch.`);
      found.instance = `demo-${short}`;
    } else if (source === "plain") found.instance = `demo-${short}`;
  }
  record(ME, "demo scheduled", { detail: `${label(found)} with ${names.join(", ")}` });
  return ok(found);
});
for (const action of ["done", "cancel"] as const)
  route("POST", `/demo-requests/:id/${action}`, ({ params }) => {
    const found = findRequest(params.id!);
    found.status = action === "done" ? "done" : "cancelled";
    return ok(found);
  });

// ---------------------------------------------------------------- subscriptions

route("GET", "/subscriptions", () => {
  if (!can("subscriptions.manage")) throw new Problem(403, "Your role cannot see subscriptions.");
  return ok(subscriptions, { timezone: zone(), reminder_days: "7,3.5", end_action: "uninstall" });
});
route("PATCH", "/subscriptions/:id", ({ params, body }) => {
  const found = subscriptions.find((s) => s.id === params.id);
  if (!found) throw new Problem(404, "There is no such subscription.");
  if (body.ends_on) {
    const [y, m, d] = String(body.ends_on).split("-").map(Number);
    const ends = endOfDay(Date.UTC(y!, m! - 1, d!, 12));
    Object.assign(found, {
      ends_at: iso(ends),
      ends_on: dayIn(ends),
      days_left: (ends - Date.now()) / DAY,
      reminders: [],
    });
  } else Object.assign(found, { ends_at: null, ends_on: null, days_left: null, term: "lifetime" });
  return ok(found);
});
route("POST", "/subscriptions/:id/cancel", ({ params }) => {
  const found = subscriptions.find((s) => s.id === params.id);
  if (!found) throw new Problem(404, "There is no such subscription.");
  found.status = "cancelled";
  return ok(found);
});
route("POST", "/subscriptions", ({ body }) => {
  const ends = endOfDay(Date.now() + 30 * DAY);
  const made: Subscription = {
    id: hex(12),
    order: null,
    customer: String(body.customer ?? ""),
    customer_name: String(body.customer_name ?? ""),
    project: String(body.project ?? ""),
    branch: String(body.branch ?? "main"),
    instance: null,
    solution: String(body.solution ?? ""),
    modules: (body.modules as string[]) ?? [],
    term: "monthly",
    status: "active",
    starts_at: iso(Date.now()),
    ends_at: iso(ends),
    ends_on: dayIn(ends),
    days_left: 30,
    reminders: [],
    end: {},
    reactivate_until: null,
    history: [],
    reactivation: null,
  };
  subscriptions.unshift(made);
  return created(made);
});
const heads = new Map<string, string[]>();
const portalClients: Record<string, { name: string; display_name: string }[]> = {
  "acme-retail": [
    { name: CLIENT_ME, display_name: "Maya Rahman" },
    { name: "acme-owner", display_name: "Yusuf Darwish" },
  ],
  "zahra-clinic": [{ name: CLIENT_ME, display_name: "Maya Rahman" }],
};

route("GET", "/sales/people", () =>
  ok(
    users.filter((u) => u.role !== "client").map((u) => ({ name: u.name, display_name: u.display_name, role: u.role })),
  ),
);
route("GET", "/sales/heads", () =>
  ok(
    Object.entries(portalClients).map(([project, clients]) => ({
      project,
      name: project.replace(/-/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
      clients: clients.map((c) => ({ ...c, head: (heads.get(project) ?? []).includes(c.name) })),
    })),
    { max: 2 },
  ),
);
route("PUT", "/sales/heads/:project", ({ params, body }) => {
  const chosen = (body.heads as string[]) ?? [];
  if (chosen.length > 2) throw new Problem(400, "A project has at most 2 company heads.");
  heads.set(params.project!, chosen);
  return ok({ project: params.project, heads: chosen });
});
route("POST", "/subscriptions/:id/renew", ({ params, body }) => {
  const found = subscriptions.find((s) => s.id === params.id);
  if (!found || found.status !== "active" || !found.ends_at)
    throw new Problem(409, "Only an active subscription is renewed.");
  if (!String(body.reason ?? "").trim()) throw new Problem(400, "Say why.");
  const months = { monthly: 1, yearly: 12, "2y": 24, lifetime: 0 }[String(body.term || found.term)] ?? 1;
  const old = new Date(Date.parse(found.ends_at) - 1000);
  const next = endOfDay(Date.UTC(old.getUTCFullYear(), old.getUTCMonth() + months, old.getUTCDate(), 12));
  Object.assign(found, {
    ends_at: iso(next),
    ends_on: dayIn(next),
    days_left: (next - Date.now()) / DAY,
    reminders: [],
  });
  found.history = [
    ...found.history,
    { action: "renewed", by: ME, at: iso(Date.now()), reason: String(body.reason), order: null },
  ];
  record(ME, "subscription renewed", { detail: `${found.project}: ${found.solution}` });
  return ok(found);
});
route("POST", "/subscriptions/:id/reactivate", ({ params, body }) => {
  const found = subscriptions.find((s) => s.id === params.id);
  if (!found || found.status !== "ended") throw new Problem(409, "Only a subscription that ended can be reactivated.");
  if (!String(body.reason ?? "").trim()) throw new Problem(400, "Say why.");
  const next = endOfDay(Date.now() + 30 * DAY);
  Object.assign(found, {
    status: "active",
    starts_at: iso(Date.now()),
    ends_at: iso(next),
    ends_on: dayIn(next),
    days_left: 30,
    end: {},
    reactivate_until: null,
  });
  found.history = [
    ...found.history,
    { action: "reactivated", by: ME, at: iso(Date.now()), reason: String(body.reason), order: null },
  ];
  record(ME, "subscription reactivated", { detail: `${found.project}: ${found.solution}` });
  return ok(found);
});

route("GET", "/client/subscriptions", () => {
  if (session.role !== "client") throw new Problem(403, "This is for client accounts, in the client portal.");
  const shown: ClientSubscription[] = subscriptions
    .filter((s) => s.project === "acme-retail" || s.project === "zahra-clinic")
    .map((s) =>
      s.customer === CLIENT_ME
        ? {
            id: s.id,
            head: true,
            solution: s.solution,
            customer_name: s.customer_name,
            project: s.project,
            branch: s.branch,
            term: s.term,
            status: s.status,
            starts_at: s.starts_at,
            ends_at: s.ends_at,
            ended: s.status === "ended",
            ended_at: s.end.finished_at ?? null,
            reactivate_until: s.reactivate_until,
          }
        : { id: s.id, head: false, solution: s.solution, status: s.status, ended: s.status === "ended" },
    );
  return ok(shown, {
    contact: { name: "Plum Partners sales", email: "sales@plum.example", phone: "+970 59 000 0000" },
    timezone: zone(),
    name: "Maya",
  });
});
route("GET", "/client/demo-requests", () =>
  ok(
    requests
      .filter((r) => r.name === "Maya")
      .map(({ id, solution, product, note, preferred, status, created_at, start, minutes, assignee_name }) => ({
        id,
        solution,
        label: label({ solution, product }),
        note,
        preferred,
        status,
        created_at,
        start,
        minutes,
        assignee_name,
      })),
    { timezone: zone(), selling: true },
  ),
);
route("POST", "/client/demo-requests", ({ body }) => {
  const made = {
    id: hex(12),
    name: "Maya",
    email: "maya@acme.example",
    company: "Acme Trading",
    language: "en" as const,
    solution: String(body.solution ?? ""),
    product: "",
    note: String(body.note ?? ""),
    preferred: String(body.preferred ?? ""),
    status: "new" as const,
    source: "client" as const,
    assignee: null,
    assignee_name: null,
    start: null,
    end: null,
    minutes: null,
    instance: null,
    created_at: iso(Date.now()),
    history: [],
  };
  requests.unshift(made);
  return created(made);
});

// ---------------------------------------------------------------- suggestions

function suggestion(item: (typeof suggestions)[number]): Suggestion {
  const { voters, ...rest } = item;
  return { ...rest, by_name: nameOf(item.by), votes: voters.length, voted: voters.includes(ME), mine: item.by === ME };
}
const findSuggestion = (id: string) => {
  const found = suggestions.find((s) => s.id === id);
  if (!found) throw new Problem(404, "There is no such suggestion.");
  return found;
};
route("GET", "/suggestions", () => {
  if (session.role === "client") throw new Problem(403, "The Suggestions board is for the company's own people.");
  const sorted = [...suggestions].sort((a, b) => b.voters.length - a.voters.length);
  return ok(sorted.map(suggestion), { lead: leads.includes(ME) || can("suggestions.manage") });
});
route("POST", "/suggestions", ({ body }) => {
  const made = {
    id: hex(12),
    title: String(body.title ?? ""),
    body: String(body.body ?? ""),
    kind: (body.kind as Suggestion["kind"]) ?? "feature",
    by: ME,
    at: iso(Date.now()),
    status: "new" as const,
    reply: null,
    voters: [ME],
    comments: [],
  };
  suggestions.unshift(made);
  return created(suggestion(made));
});
route("POST", "/suggestions/:id/vote", ({ params, body }) => {
  const found = findSuggestion(params.id!);
  found.voters = found.voters.filter((v) => v !== ME);
  if (body.on !== false) found.voters.push(ME);
  return ok(suggestion(found));
});
route("POST", "/suggestions/:id/comments", ({ params, body }) => {
  const found = findSuggestion(params.id!);
  found.comments.push({ id: hex(6), by: ME, by_name: nameOf(ME), at: iso(Date.now()), text: String(body.text ?? "") });
  return created(suggestion(found));
});
route("POST", "/suggestions/:id/status", ({ params, body }) => {
  const found = findSuggestion(params.id!);
  if (!(leads.includes(ME) || can("suggestions.manage")))
    throw new Problem(403, "Only leads set the status of a suggestion.");
  found.status = body.status as Suggestion["status"];
  found.reply = body.reply ? { text: String(body.reply), by: ME, by_name: nameOf(ME), at: iso(Date.now()) } : null;
  return ok(suggestion(found));
});
route("DELETE", "/suggestions/:id", ({ params }) => {
  const index = suggestions.findIndex((s) => s.id === params.id);
  if (index >= 0) suggestions.splice(index, 1);
  return none();
});
