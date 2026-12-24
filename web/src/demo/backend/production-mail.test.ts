import { describe, expect, it } from "vitest";
import type { OdooInstance as Instance } from "@/lib/runs";
import { allow, block, checkPress, mailState, sendQueue } from "./production-mail";

const prod = { name: "demo-prod-mail", stage: "production" } as Instance;
const staging = { name: "demo-stage-mail", stage: "staging" } as Instance;

describe("demo production outgoing mail switch", () => {
  it("shows the status line figures of a production instance only", () => {
    const found = mailState(prod, true);
    expect(found).toMatchObject({ available: true, production: true, blocked: false, readable: true });
    expect(found.active_servers).toBeGreaterThan(0);
    expect(found.stale_hours).toBe(24);
    expect(found.alert_hours).toBe(4);
    expect(mailState(staging, true)).toEqual({ available: true, production: false });
  });

  it("refuses a press without the typed name or a reason, and outside production", () => {
    expect(() => checkPress(prod, { confirm_name: "demo", reason: "x" })).toThrow(/Type/);
    expect(() => checkPress(prod, { confirm_name: "demo-prod-mail", reason: " " })).toThrow(/Say why/);
    expect(() => checkPress(staging, { confirm_name: "demo-stage-mail", reason: "x" })).toThrow(/production/);
    expect(() => checkPress(prod, { confirm_name: "demo-prod-mail", reason: "x" })).not.toThrow();
  });

  it("blocks, refuses the queue while blocked, and allows back exactly what it switched off", () => {
    const servers = mailState(prod, true).active_servers!;
    const off = block(prod, "sara", "Migration");
    expect(Object.values(off.switched_off!)[0]).toHaveLength(servers);
    expect(mailState(prod, true)).toMatchObject({ blocked: true, blocked_by: "sara", active_servers: 0 });
    expect(() => block(prod, "sara", "again")).toThrow(/already/);
    expect(() => sendQueue(prod)).toThrow(/blocked/);
    const on = allow(prod, false);
    expect(Object.values(on.switched_on!)[0]).toHaveLength(servers);
    expect(mailState(prod, true)).toMatchObject({ blocked: false, active_servers: servers });
    expect(() => allow(prod, false)).toThrow(/not blocked/);
    expect(sendQueue(prod).databases).toEqual(["demo_prod_mail"]);
    expect(mailState(prod, true).waiting).toBe(0);
  });
});
