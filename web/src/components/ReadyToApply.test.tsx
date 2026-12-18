import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { InstanceDeploy, SwitchRecord } from "@/api/types";

vi.mock("@/i18n", async () => {
  const dict = (await import("@/i18n/seamless")).default;
  return { useT: () => dict.en };
});
vi.mock("@/lib/format", () => ({ dateTime: () => "18 Dec 2026, 22:00", duration: (s: number) => `${s} s` }));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));
vi.mock("@/components/CommitHash", () => ({ CommitHash: ({ sha }: { sha: string }) => <code>{sha}</code> }));
const state = { data: undefined as Partial<InstanceDeploy> | undefined };
vi.mock("@tanstack/react-query", () => ({
  useQuery: () => ({ data: state.data }),
  useMutation: () => ({ mutate: () => {}, isPending: false }),
  useQueryClient: () => ({ invalidateQueries: async () => {} }),
}));

import { ReadyToApply } from "./ReadyToApply";
import { SwitchSteps } from "./SwitchSteps";

const pending = {
  target: "f3c9a17",
  previous: "1a2b3c4",
  modules: ["sale_extra", "stock_extra"],
  estimate_seconds: 420,
  estimate_minutes: 7,
  rehearsed_at: 1,
  apply_at: null,
  scheduled_by: null,
  job: "abc",
};
const card = (canApply = true, busy = false) =>
  renderToStaticMarkup(<ReadyToApply name="shop-main" production canApply={canApply} busy={busy} />);

describe("ReadyToApply", () => {
  beforeEach(() => {
    state.data = undefined;
  });

  it("shows nothing while no upgrade waits", () => {
    state.data = { pending_upgrade: null };
    expect(card()).toBe("");
  });

  it("says how long the upgrade takes, what it upgrades, and offers Apply now and Apply at", () => {
    state.data = { pending_upgrade: pending };
    const out = card();
    expect(out).toContain("Ready to apply (~7 min)");
    expect(out).toContain("sale_extra, stock_extra");
    expect(out).toContain("1a2b3c4");
    expect(out).toContain("Apply now");
    expect(out).toContain("Apply at…");
    expect(out).not.toContain("Cancel the time");
  });

  it("has the cards' inner padding, like the deploy queue's waiting card", () => {
    state.data = { pending_upgrade: pending };
    const classes = (/^<section class="([^"]*)"/.exec(card())?.[1] ?? "").split(" ");
    expect(classes).toEqual(expect.arrayContaining(["card", "pad", "ready-to-apply"]));
  });

  it("shows the chosen time with a way to cancel it", () => {
    state.data = { pending_upgrade: { ...pending, apply_at: 1_800_000_000, scheduled_by: "admin" } };
    const out = card();
    expect(out).toContain("Scheduled for 18 Dec 2026, 22:00");
    expect(out).toContain("Cancel the time");
  });

  it("offers no button to someone who may not update the instance", () => {
    state.data = { pending_upgrade: pending };
    const out = card(false);
    expect(out).toContain("Ready to apply");
    expect(out).not.toContain("Apply now");
  });
});

const upgrade = (statuses: Record<string, string>, extra: Partial<SwitchRecord> = {}): SwitchRecord => ({
  mode: "rehearse_then_hold",
  phase: null,
  phases: ["preparing", "rehearsing", "approval", "holding", "upgrading", "done"].map((id) => ({
    id: id as SwitchRecord["phases"][number]["id"],
    status: (statuses[id] ?? "pending") as SwitchRecord["phases"][number]["status"],
    started_at: null,
    finished_at: null,
  })),
  downtime_seconds: null,
  fallback_reason: null,
  estimate_seconds: null,
  ...extra,
});

describe("SwitchSteps for an upgrade", () => {
  it("shows Rehearsing, Waiting for approval, Holding visitors, Upgrading and Done", () => {
    const out = renderToStaticMarkup(
      <SwitchSteps
        record={upgrade({ preparing: "done", rehearsing: "done", approval: "waiting" }, { estimate_seconds: 420 })}
      />,
    );
    for (const label of ["Rehearsing", "Waiting for approval", "Holding visitors", "Upgrading", "Done"])
      expect(out).toContain(label);
    expect(out).not.toContain("Preparing");
    expect(out).toContain('data-status="waiting"');
    expect(out).toContain("The rehearsal took about 7 min");
  });

  it("leaves out the approval step nobody was asked for, and says how long visitors were held", () => {
    const out = renderToStaticMarkup(
      <SwitchSteps
        record={upgrade(
          {
            preparing: "done",
            rehearsing: "done",
            approval: "skipped",
            holding: "done",
            upgrading: "done",
            done: "done",
          },
          { downtime_seconds: 42 },
        )}
      />,
    );
    expect(out).not.toContain("Waiting for approval");
    expect(out).toContain("Visitors were held 42 s");
  });

  it("shows the rehearsal as running while the new version is prepared", () => {
    const out = renderToStaticMarkup(<SwitchSteps record={upgrade({ preparing: "running" })} />);
    expect(out).toMatch(/data-status="running"[^>]*>.*?Rehearsing/);
  });
});
