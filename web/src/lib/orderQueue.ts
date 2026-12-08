// The staff order queue (pages/Orders.tsx, components/OrderQueue.tsx): which tile an order belongs to, the search over
// the orders, and the stage of the lifecycle bar. Pure, so it is tested alone (orderQueue.test.ts). Nothing here
// invents a fact: an order is placed from its status and the panel's own provision note.

import type { Order } from "@/api/sales";

export type Tile = "waiting" | "provisioning" | "ready" | "attention";
export const TILES: Tile[] = ["waiting", "provisioning", "ready", "attention"];

/** The tile of an order, or null when it is on none (cancelled). */
export function tileOf(order: Order): Tile | null {
  if (order.provision?.attention) return "attention";
  switch (order.status) {
    case "pending":
      return "waiting";
    case "approved":
    case "installing":
    case "waiting_capacity":
      return "provisioning";
    case "installed":
    case "completed":
      return "ready";
    case "returned":
    case "install_failed":
      return "attention";
    default:
      return null;
  }
}

/** How many orders each tile holds. */
export function counts(orders: readonly Order[]): Record<Tile, number> {
  const out: Record<Tile, number> = { waiting: 0, provisioning: 0, ready: 0, attention: 0 };
  for (const order of orders) {
    const tile = tileOf(order);
    if (tile) out[tile] += 1;
  }
  return out;
}

/** Whether an order matches what was typed: the customer, the customer's account or e-mail, the Solution or the order id. */
export function matches(order: Order, query: string): boolean {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = [order.customer_name, order.customer, order.customer_email ?? "", order.solution, order.id]
    .join(" ")
    .toLowerCase();
  return words.every((word) => hay.includes(word));
}

export type Stage = "ordered" | "approved" | "provisioned" | "ready";
export const STAGES: Stage[] = ["ordered", "approved", "provisioned", "ready"];

/** The last stage an order has reached (the bar shows these four, then the end of the trial when there is one). */
export function stageOf(order: Order): Stage | null {
  switch (order.status) {
    case "pending":
    case "returned":
      return "ordered";
    case "approved":
    case "waiting_capacity":
      return "approved";
    case "installing":
    case "install_failed":
      return "provisioned";
    case "installed":
    case "completed":
      return "ready";
    default:
      return null;
  }
}
