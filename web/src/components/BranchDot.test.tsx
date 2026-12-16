// The dot before each branch in a project's branch list (components/BranchDot.tsx): which state each mix of instances
// shows, and the name it reads out and shows on hover, in English and Arabic. Run with `npm test`.

// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Instance } from "@/api/types";
import { setLocale } from "@/i18n";
import { BranchDot, BranchDotLegend, branchState } from "./BranchDot";

const instance = (status: Instance["status"], more: Partial<Instance> = {}): Instance =>
  ({
    name: `i-${status}`,
    status,
    gateway_error: null,
    update_failure: null,
    current_job: null,
    expired_at: null,
    ...more,
  }) as Instance;
const failure = (rolled_back: boolean) => ({ message: "x", failed_at: null, rolled_back, job: null });

afterEach(() => {
  cleanup();
  act(() => setLocale("en", false));
});

describe("branchState", () => {
  it.each([
    [[instance("online")], "running", "running"],
    [[instance("paused")], "paused", "paused"],
    [[instance("switched_off")], "off", "switchedOff"],
    [[instance("stopped")], "off", "stopped"],
    [[instance("creating")], "working", "creating"],
    [[instance("starting")], "working", "starting"],
    [[instance("busy")], "working", "working"],
    [[instance("unknown")], "checking", "checking"],
    [[instance("unreachable")], "failed", "unreachable"],
    [[instance("online", { gateway_error: "502" })], "failed", "gatewayError"],
    [[instance("online", { update_failure: failure(false) })], "failed", "buildFailed"],
    [[instance("paused", { update_failure: failure(true) })], "failed", "buildFailedRolledBack"],
    [[], "none", "none"],
  ] as const)("%j looks %s", (members, look, reason) => {
    expect(branchState([...members])).toMatchObject({ look, reason });
  });

  it("is not a failure while the panel has not checked the instance yet", () => {
    // before: an instance not checked yet (status "unknown") was shown red, like a failure
    expect(branchState([instance("unknown")]).look).not.toBe("failed");
  });

  it("puts the most telling instance first", () => {
    expect(branchState([instance("paused"), instance("online")]).reason).toBe("running");
    expect(branchState([instance("switched_off"), instance("paused")]).reason).toBe("paused");
    expect(branchState([instance("online"), instance("busy")]).reason).toBe("working");
    expect(branchState([instance("online"), instance("online", { update_failure: failure(false) })]).reason).toBe(
      "buildFailed",
    );
  });

  it("names the job running on the instance", () => {
    const busy = instance("busy", {
      current_job: { id: "j", action: "Get latest code", status: "running", progress_percent: null, steps: [] },
    });
    expect(branchState([busy])).toEqual({ look: "working", reason: "working", action: "Get latest code" });
  });

  it("says an instance waiting for deletion is there, not that the branch has none", () => {
    const ended = instance("switched_off", { expired_at: "2026-12-10T00:00:00Z" });
    expect(branchState([], [ended])).toMatchObject({ look: "expired", reason: "expired" });
  });

  it("never says 'No instance yet' while the instances are still being read", () => {
    expect(branchState([], [], false).reason).toBe("checking");
  });
});

describe("BranchDot", () => {
  it("has its state as its name and tooltip, in English", () => {
    render(<BranchDot state={branchState([instance("paused")])} />);
    const dot = screen.getByRole("img", { name: "Paused — starts when opened" });
    expect(dot.getAttribute("title")).toBe("Paused — starts when opened");
    expect(dot.dataset.look).toBe("paused");
  });

  it("reads out the job running", () => {
    render(<BranchDot state={{ look: "working", reason: "working", action: "Get latest code" }} />);
    expect(screen.getByRole("img", { name: "Working: Get latest code" })).toBeTruthy();
  });

  it.each([
    [[instance("online")], "تعمل"],
    [[instance("paused")], "متوقفة مؤقتًا — تعمل عند فتحها"],
    [[instance("switched_off")], "مطفأة"],
    [[instance("online", { update_failure: failure(false) })], "فشل آخر بناء"],
    [[], "لا بيئة بعد"],
  ] as const)("in Arabic, %j reads %s", (members, name) => {
    act(() => setLocale("ar", false));
    render(<BranchDot state={branchState([...members])} />);
    expect(screen.getByRole("img", { name })).toBeTruthy();
  });

  it("each state has a name of its own in both languages", () => {
    const states = [
      [instance("online")],
      [instance("paused")],
      [instance("switched_off")],
      [instance("creating")],
      [instance("online", { update_failure: failure(false) })],
      [],
    ];
    for (const locale of ["en", "ar"] as const) {
      act(() => setLocale(locale, false));
      const { container, unmount } = render(
        <>
          {states.map((members, i) => (
            <BranchDot key={i} state={branchState(members)} />
          ))}
        </>,
      );
      const names = [...container.querySelectorAll("[role=img]")].map((d) => d.getAttribute("aria-label"));
      expect(new Set(names).size).toBe(states.length);
      expect(names.every(Boolean)).toBe(true);
      unmount();
    }
  });
});

describe("BranchDotLegend", () => {
  it("explains every look, its dots hidden from screen readers", () => {
    const { container } = render(<BranchDotLegend />);
    expect(screen.getByText("What the dots mean")).toBeTruthy();
    const looks = [...container.querySelectorAll(".ws-dot")].map((d) => (d as HTMLElement).dataset.look);
    expect(looks).toEqual(["running", "working", "paused", "off", "expired", "checking", "failed", "none"]);
    expect([...container.querySelectorAll(".ws-dot")].every((d) => d.getAttribute("aria-hidden") === "true")).toBe(
      true,
    );
    expect(screen.getByText("No instance yet")).toBeTruthy();
  });
});
