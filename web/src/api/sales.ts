// Selling (src/sudoo/web/v1/sales.py, orders.py, demo_requests.py, subscriptions.py, suggestions.py): the types the
// API answers with and the queries of the Orders, Demos, Subscriptions and Suggestions pages, and of the client
// portal's Subscriptions and Book a demo pages. What each person may read is decided by the server; these pages
// show what it sends.

import { useQuery } from "@tanstack/react-query";
import { api, call } from "./client";

export type GateState = "on" | "grace" | "read_only" | "off";
export type LayerKind = "finance" | "technical";
export interface Layer {
  id: string;
  name: string;
  kind: LayerKind;
  members: string[];
}
export interface Specialist {
  name: string;
  hours: string;
}
export interface SalesOverview {
  gate: { state: GateState; until: string | null };
  show_selling?: boolean;
  /** nothing new can be sold: Odoo is switched off for new instances (ODOO_ENABLED); whether the store knows it */
  on_hold?: { store_told: boolean } | null;
  me: { layers: { id: string; name: string; kind: LayerKind }[]; specialist: boolean; lead: boolean };
  timezone: string;
  demo_instances: boolean;
  suggestions: boolean;
  layers?: Layer[];
  specialists?: Specialist[];
  default_hours?: string;
  leads?: string[];
}

export type OrderStatus =
  | "pending"
  | "returned"
  | "approved"
  | "waiting_capacity"
  | "installing"
  | "installed"
  | "install_failed"
  | "completed"
  | "cancelled";
export type Term = "monthly" | "yearly" | "2y" | "lifetime";
export interface OrderStep {
  layer: string;
  layer_name: string;
  kind: LayerKind | "";
  action: "submitted" | "skipped" | "approved" | "returned" | "resubmitted" | "cancelled";
  by: string;
  at: string | null;
  reason: string;
}
export interface TimelineStep {
  id: string;
  name: string;
  state: "pending" | "running" | "done" | "failed" | "skipped";
  started_at: string | null;
  ended_at: string | null;
  running_for: number | null;
  retries: number;
  stuck: boolean;
  observed: boolean;
  detail: string;
}

/** One resource of a server in the choice of where an order's instance goes (sales/placement.py). */
export interface PlacementResource {
  resource: "memory" | "cpu" | "disk" | "instances";
  now: number | null;
  after: number;
  threshold: number;
  warn: boolean;
  over: boolean;
}
export interface PlacementServer {
  id: string;
  name: string;
  region: string;
  suggested: boolean;
  /** false: the server's agent has not given figures; nothing is judged and none is shown */
  available: boolean;
  resources: PlacementResource[];
  warn: boolean;
  over: boolean;
}
export interface Placement {
  mode: "approver_chooses" | "automatic" | "suggest_only";
  can_choose: boolean;
  chosen: { server: string; name: string; by: string; overridden: boolean } | null;
  full_action?: "warn" | "block";
  hard_percent?: number;
  servers?: PlacementServer[];
  suggested?: string | null;
  hidden?: { id: string; name: string; why: string }[];
  roomier?: string | null;
}

export interface Order {
  id: string;
  kind?: "new" | "renew" | "reactivate" | "update";
  renews?: string;
  view: "all" | "finance" | "technical";
  version: number;
  status: OrderStatus;
  customer: string;
  customer_name: string;
  /** the buyer's e-mail from the store; only in the whole view (staff), when the store sent one */
  customer_email?: string;
  solution: string;
  created_by: string;
  created_at: string | null;
  source: string;
  steps: OrderStep[];
  waiting_for: { id: string; name: string; kind: LayerKind } | null;
  can_decide: boolean;
  subscription?: string | null;
  // the panel's subscription the hub's store knows the order by: the one it made, or the one it renews or updates
  panel_subscription: string | null;
  // a free trial of the store: the end of its last day
  trial_ends_at?: string | null;
  // the Product's version sold (an Odoo version); for an update, the version it moves to
  product_version?: string;
  // the technical part (technical layers and orders.manage)
  modules?: string[];
  project?: string;
  branch?: string;
  product?: string;
  instance?: string;
  // making the production instance (sales/provision.py): why it waits for capacity, since when, how often it was tried
  provision?: {
    instance?: string;
    reason?: string;
    since?: string | null;
    tries?: number;
    last?: string | null;
    failures?: number;
    attention?: boolean;
  };
  // the timed steps (sales/timeline.py); only the technical and full views
  timeline?: TimelineStep[];
  poll_seconds?: number | null;
  // where the instance goes, once chosen (the technical and full views)
  placement?: { server: string; name: string; by: string; overridden: boolean } | null;
  // the commercial part (finance layers and orders.manage)
  finance?: {
    amount: string;
    currency: string;
    term: Term;
    updates: "stay" | "follow";
    payment: string;
    reference: string;
    options?: string[];
    trial_days?: number;
  };
}

export type DemoStatus = "new" | "scheduled" | "done" | "cancelled";
export interface DemoRequest {
  id: string;
  name: string;
  email: string;
  company: string;
  language: "en" | "ar";
  solution: string;
  product: string;
  /** what the demo is of in words: the solution, else the Product, branch or "Odoo" */
  label?: string;
  note: string;
  preferred: string;
  status: DemoStatus;
  source: "client" | "panel" | "api";
  assignee: string | null;
  assignee_name: string | null;
  assignees?: string[];
  assignee_names?: string[];
  start: string | null;
  end: string | null;
  minutes: number | null;
  instance: string | null;
  created_at: string | null;
  history: { action: string; by: string; at: string | null; reason: string }[];
}
export interface DemoMeta {
  manage: boolean;
  timezone: string;
  minutes: number;
  slot_minutes: number;
  days_ahead: number;
  specialists: string[];
  demo_instances: boolean;
  demo_sources?: DemoSources;
}
export type DemoSource = "none" | "product" | "branch" | "plain";
/** What the booking dialog offers: the sources DEMO_SOURCES allows, the versions, editions and the projects (with a
 *  repository, visible to the caller, where they may create instances) */
export interface DemoSources {
  sources: Exclude<DemoSource, "none">[];
  versions: string[];
  editions: ("community" | "enterprise")[];
  projects: { id: string; name: string | null; version: string | null }[];
}
export interface Slot {
  start: string;
  free: { name: string; display_name: string }[];
}

export type SubscriptionStatus = "active" | "ending" | "ended" | "reactivating" | "cancelled";
export interface Subscription {
  id: string;
  order: string | null;
  customer: string;
  customer_name: string;
  project: string;
  branch: string;
  instance: string | null;
  solution: string;
  modules: string[];
  term: Term;
  status: SubscriptionStatus;
  starts_at: string | null;
  ends_at: string | null;
  ends_on: string | null;
  days_left: number | null;
  reminders: string[];
  end: { done?: string[]; error?: string; attempts?: number; claimed_at?: string | null; finished_at?: string | null };
  reactivate_until: string | null;
  history: { action: string; by: string; at: string | null; reason: string; order: string | null }[];
  reactivation: { by: string; at: string | null; reason: string; error: string } | null;
}
export interface ClientSubscription {
  id: string;
  head: boolean;
  solution: string;
  status: SubscriptionStatus;
  ended: boolean;
  customer_name?: string;
  project?: string;
  branch?: string;
  term?: Term;
  starts_at?: string | null;
  ends_at?: string | null;
  ended_at?: string | null;
  reactivate_until?: string | null;
}
export interface ClientDemoRequest {
  id: string;
  solution: string;
  label?: string;
  note: string;
  preferred: string;
  status: DemoStatus;
  created_at: string | null;
  start: string | null;
  minutes: number | null;
  assignee_name: string | null;
}

export type SuggestionStatus = "new" | "planned" | "done" | "declined";
export type SuggestionKind = "feature" | "product" | "starter_data" | "other";
export interface Suggestion {
  id: string;
  title: string;
  body: string;
  kind: SuggestionKind;
  by: string;
  by_name: string;
  by_picture_url?: string | null;
  at: string | null;
  status: SuggestionStatus;
  reply: { text: string; by: string; by_name: string; by_picture_url?: string | null; at: string | null } | null;
  votes: number;
  voted: boolean;
  mine: boolean;
  comments: {
    id: string;
    by: string;
    by_name: string;
    by_picture_url?: string | null;
    at: string | null;
    text: string;
  }[];
}

export const salesKeys = {
  overview: ["sales"] as const,
  orders: ["orders"] as const,
  order: (id: string) => ["orders", id] as const,
  demos: ["demo-requests"] as const,
  slots: (day: string, minutes: number) => ["demo-requests", "slots", day, minutes] as const,
  subscriptions: ["subscriptions"] as const,
  suggestions: ["suggestions"] as const,
  brand: ["company", "brand"] as const,
  clientSubscriptions: ["client", "subscriptions"] as const,
  clientDemos: ["client", "demo-requests"] as const,
};

const enc = encodeURIComponent;

export const useSales = () =>
  useQuery({ queryKey: salesKeys.overview, queryFn: () => api.get<SalesOverview>("/sales") });

export const usePeople = (enabled: boolean) =>
  useQuery({
    queryKey: ["sales", "people"],
    queryFn: () => api.get<{ name: string; display_name: string; role: string }[]>("/sales/people"),
    enabled,
  });

export interface HeadsProject {
  project: string;
  name: string;
  clients: { name: string; display_name: string; head: boolean }[];
}
export const useHeads = () =>
  useQuery({
    queryKey: ["sales", "heads"],
    queryFn: async () => {
      const answer = await call<HeadsProject[]>("GET", "/sales/heads");
      return { projects: answer.data, max: Number((answer.meta as { max?: number } | undefined)?.max ?? 2) };
    },
  });

/** Until the panel has said what ORDERS_QUEUE_REFRESH_SECONDS is, in seconds (the setting's default). */
export const DEFAULT_QUEUE_REFRESH_SECONDS = 15;

export const useOrders = (enabled = true) =>
  useQuery({
    enabled,
    queryKey: salesKeys.orders,
    // the staff queue stays current by itself, quietly, while the page is open; how often is the setting
    // ORDERS_QUEUE_REFRESH_SECONDS, which the list answers with (until it has answered: the default)
    refetchInterval: (query) => (query.state.data?.refreshSeconds ?? DEFAULT_QUEUE_REFRESH_SECONDS) * 1000,
    queryFn: async () => {
      const answer = await call<Order[]>("GET", "/orders");
      const meta = (answer.meta ?? {}) as { manage?: boolean; refresh_seconds?: number };
      return { orders: answer.data, manage: Boolean(meta.manage), refreshSeconds: meta.refresh_seconds ?? null };
    },
  });

export const useOrder = (id: string) =>
  useQuery({
    queryKey: salesKeys.order(id),
    queryFn: () => api.get<Order>(`/orders/${enc(id)}`),
    retry: false,
    refetchInterval: (query) => {
      const seconds = query.state.data?.poll_seconds;
      return seconds ? seconds * 1000 : false;
    },
  });

export const usePlacement = (id: string, enabled: boolean) =>
  useQuery({
    enabled,
    queryKey: [...salesKeys.order(id), "placement"] as const,
    queryFn: () => api.get<Placement>(`/orders/${enc(id)}/placement`),
    retry: false,
  });

export const useDemoRequests = (enabled = true) =>
  useQuery({
    enabled,
    queryKey: salesKeys.demos,
    queryFn: async () => {
      const answer = await call<DemoRequest[]>("GET", "/demo-requests");
      return { requests: answer.data, meta: answer.meta as unknown as DemoMeta };
    },
    retry: false,
  });

export const useSlots = (day: string, minutes: number, enabled: boolean) =>
  useQuery({
    queryKey: salesKeys.slots(day, minutes),
    queryFn: () => api.get<Slot[]>(`/demo-requests/slots?day=${enc(day)}&minutes=${minutes}`),
    enabled: enabled && Boolean(day),
  });

export interface Availability {
  name: string;
  display_name: string;
  free: boolean;
  reason: string | null;
  busy: [string, string] | null;
  hours: boolean;
}
export const useAvailability = (start: string | null, end: string | null, request: string) =>
  useQuery({
    queryKey: ["demo-requests", "availability", start, end, request],
    queryFn: () =>
      api.get<Availability[]>(
        `/demo-requests/availability?start=${enc(start ?? "")}&end=${enc(end ?? "")}&request=${enc(request)}`,
      ),
    enabled: Boolean(start && end && start < end),
    placeholderData: (previous) => previous,
  });

export const useSubscriptions = () =>
  useQuery({ queryKey: salesKeys.subscriptions, queryFn: () => api.get<Subscription[]>("/subscriptions") });

export const useSuggestions = () =>
  useQuery({
    queryKey: salesKeys.suggestions,
    queryFn: async () => {
      const answer = await call<Suggestion[]>("GET", "/suggestions");
      return { items: answer.data, lead: Boolean((answer.meta as { lead?: boolean } | undefined)?.lead) };
    },
  });

export const useBrand = (enabled: boolean) =>
  useQuery({
    queryKey: salesKeys.brand,
    queryFn: () => api.get<{ name: string; logo: boolean; logo_url: string | null }>("/company/brand"),
    enabled,
  });

export interface ClientSubscriptions {
  items: ClientSubscription[];
  contact: { name: string; email: string; phone: string };
  name: string;
}
export const useClientSubscriptions = () =>
  useQuery({
    queryKey: salesKeys.clientSubscriptions,
    queryFn: async (): Promise<ClientSubscriptions> => {
      const answer = await call<ClientSubscription[]>("GET", "/client/subscriptions");
      const meta = answer.meta as unknown as { contact: ClientSubscriptions["contact"]; name: string };
      return { items: answer.data, contact: meta.contact, name: meta.name };
    },
    refetchInterval: 5 * 60_000,
  });

export const useClientDemos = () =>
  useQuery({
    queryKey: salesKeys.clientDemos,
    queryFn: async () => {
      const answer = await call<ClientDemoRequest[]>("GET", "/client/demo-requests");
      return { items: answer.data, selling: Boolean((answer.meta as { selling?: boolean } | undefined)?.selling) };
    },
  });
