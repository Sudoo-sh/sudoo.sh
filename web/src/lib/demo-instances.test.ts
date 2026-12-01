import { describe, expect, it } from "vitest";
import type { DemoRequest } from "@/api/sales";
import type { Instance } from "@/api/types";
import { demoInstanceRows } from "./demo-instances";

const request = (id: string, instance: string | null, start: string | null) =>
  ({ id, name: id, company: "", instance, product: "retail-pos", start, solution: "Retail POS" }) as DemoRequest;
const instance = (name: string) => ({ name, status: "paused" }) as Instance;

describe("the demo instances of the Demos page", () => {
  it("lists the requests' instances, newest booking first, then the other demo-* instances, each once", () => {
    const rows = demoInstanceRows(
      [
        request("a", "demo-one", "2026-12-01T09:00:00Z"),
        request("b", "demo-two", "2026-12-02T09:00:00Z"),
        request("c", null, null),
        request("d", "demo-two", null),
      ],
      [instance("demo-one"), instance("demo-two"), instance("demo-crm"), instance("acme-main")],
    );
    expect(rows.map((r) => r.name)).toEqual(["demo-two", "demo-one", "demo-crm"]);
    expect(rows[2]!.request).toBeNull();
    expect(rows[2]!.product).toBe("crm");
  });

  it("keeps a request's instance that was deleted, without its details", () => {
    const rows = demoInstanceRows([request("a", "demo-gone", null)], []);
    expect(rows).toEqual([{ name: "demo-gone", instance: null, request: expect.anything(), product: "retail-pos" }]);
  });
});
