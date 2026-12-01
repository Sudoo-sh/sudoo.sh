// The demo instances the Demos page lists (components/DemoInstances.tsx): those made for booked demos (a request's
// `instance`) and any other instance named demo-<product> (products/demo.py names them so). Pure, for plain tests.

import type { DemoRequest } from "@/api/sales";
import type { Instance } from "@/api/types";

export const DEMO_PREFIX = "demo-";

export interface DemoInstanceRow {
  name: string;
  instance: Instance | null;
  request: DemoRequest | null;
  product: string | null;
}

/** The demo instances: those of the requests first (newest booking first), then the other demo-* instances. */
export function demoInstanceRows(requests: DemoRequest[], instances: Instance[]): DemoInstanceRow[] {
  const byName = new Map(instances.map((i) => [i.name, i]));
  const rows: DemoInstanceRow[] = [];
  const seen = new Set<string>();
  for (const request of [...requests].sort((a, b) => (b.start ?? "").localeCompare(a.start ?? ""))) {
    if (!request.instance || seen.has(request.instance)) continue;
    seen.add(request.instance);
    const instance = byName.get(request.instance) ?? null;
    rows.push({ name: request.instance, instance, request, product: request.product || null });
  }
  for (const instance of instances) {
    if (!instance.name.startsWith(DEMO_PREFIX) || seen.has(instance.name)) continue;
    seen.add(instance.name);
    rows.push({ name: instance.name, instance, request: null, product: instance.name.slice(DEMO_PREFIX.length) });
  }
  return rows;
}
