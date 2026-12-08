import { describe, expect, it } from "vitest";
import type { Order } from "@/api/sales";
import { counts, matches, stageOf, tileOf } from "./orderQueue";

const order = (more: Partial<Order>): Order =>
  ({
    id: "o1",
    customer_name: "Bright Dental",
    customer: "huda",
    solution: "Clinic Appointments",
    status: "pending",
    ...more,
  }) as Order;

describe("the order queue", () => {
  it("places an order on a tile from its status and the panel's own note", () => {
    expect(tileOf(order({ status: "pending" }))).toBe("waiting");
    expect(tileOf(order({ status: "waiting_capacity" }))).toBe("provisioning");
    expect(tileOf(order({ status: "installed" }))).toBe("ready");
    expect(tileOf(order({ status: "returned" }))).toBe("attention");
    expect(tileOf(order({ status: "install_failed" }))).toBe("attention");
    expect(tileOf(order({ status: "waiting_capacity", provision: { attention: true } }))).toBe("attention");
    expect(tileOf(order({ status: "cancelled" }))).toBeNull();
  });

  it("counts each tile", () => {
    const list = [
      order({}),
      order({ status: "approved" }),
      order({ status: "installing" }),
      order({ status: "cancelled" }),
    ];
    expect(counts(list)).toEqual({ waiting: 1, provisioning: 2, ready: 0, attention: 0 });
  });

  it("searches the customer, the account, the Solution and the id, every word", () => {
    expect(matches(order({}), "bright clinic")).toBe(true);
    expect(matches(order({}), "HUDA")).toBe(true);
    expect(matches(order({}), "o1")).toBe(true);
    expect(matches(order({ customer_email: "huda@bright.example" }), "huda@bright")).toBe(true);
    expect(matches(order({}), "huda@bright")).toBe(false);
    expect(matches(order({}), "bright hotel")).toBe(false);
    expect(matches(order({}), "  ")).toBe(true);
  });

  it("finds the stage of the lifecycle bar", () => {
    expect(stageOf(order({ status: "pending" }))).toBe("ordered");
    expect(stageOf(order({ status: "waiting_capacity" }))).toBe("approved");
    expect(stageOf(order({ status: "install_failed" }))).toBe("provisioned");
    expect(stageOf(order({ status: "installed" }))).toBe("ready");
    expect(stageOf(order({ status: "cancelled" }))).toBeNull();
  });
});
