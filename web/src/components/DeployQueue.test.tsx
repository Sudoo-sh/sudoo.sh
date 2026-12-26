import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { InstanceDeploy, QueuedDeploy } from "@/api/types";

vi.mock("@/i18n", async () => {
  const dict = (await import("@/i18n/deploy-queue")).default;
  return { useT: (words: { en: unknown }) => (words === dict ? dict.en : words.en) };
});
vi.mock("@/lib/format", () => ({
  dateTime: () => "18 Dec 2026, 22:00",
  bytes: (n: number) => `${(n / 2 ** 30).toFixed(1)} GB`,
  duration: (s: number) => `${s} s`,
}));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));
vi.mock("react-router", () => ({ Link: ({ children }: { children: unknown }) => <a>{children as never}</a> }));
const state = {
  deploy: undefined as Partial<InstanceDeploy> | undefined,
  list: undefined as QueuedDeploy[] | undefined,
  role: "admin",
};
vi.mock("@tanstack/react-query", () => ({
  useQuery: () => ({ data: state.deploy }),
  useMutation: () => ({ mutate: () => {}, isPending: false }),
  useQueryClient: () => ({ invalidateQueries: async () => {} }),
}));
vi.mock("@/api/queries", () => ({
  keys: { instance: (name: string) => ["instances", name] },
  useDeployQueue: () => ({ data: state.list }),
}));
vi.mock("./Session", () => ({ useMe: () => ({ role: state.role }) }));
vi.mock("./StageTag", () => ({ StageTag: ({ stage }: { stage: string }) => <span>{stage}</span> }));

import { DeployQueued, DeployQueueList, WaitingUpdates } from "./DeployQueue";

import dictionary from "@/i18n/deploy-queue";

const GB = 2 ** 30;
const item = (over: Partial<QueuedDeploy> = {}): QueuedDeploy => ({
  id: "dq1",
  kind: "deploy",
  instance: "shop-main",
  stage: "production",
  user: "system",
  position: 2,
  created_at: 1,
  since: "2026-12-18T20:00:00Z",
  updated_at: null,
  reason: "room",
  needed_bytes: 2.4 * GB,
  free_bytes: 1.1 * GB,
  pushes: 1,
  when_full: "wait",
  when_full_source: "server",
  restart_at: null,
  restart_now: false,
  status: "Waiting for room on the server (position 2)",
  ...over,
});
const card = (canUpdate = true) =>
  renderToStaticMarkup(<DeployQueued name="shop-main" production canUpdate={canUpdate} busy={false} />);

describe("DeployQueued", () => {
  beforeEach(() => {
    state.deploy = undefined;
    state.list = undefined;
    state.role = "admin";
  });

  it("shows nothing while no update waits", () => {
    state.deploy = { queue: null };
    expect(card()).toBe("");
  });

  it("says the update waits for room, its place and the memory needed against what is free", () => {
    state.deploy = { queue: item() };
    const out = card();
    expect(out).toContain("Waiting for room on the server");
    expect(out).toContain("Position 2 in the deploy queue");
    expect(out).toContain("The new version needs 2.4 GB of memory; 1.1 GB is free.");
    expect(out).toContain("It waits until there is room.");
  });

  it("offers Update now with a restart and Cancel to those who may update", () => {
    state.deploy = { queue: item() };
    expect(card()).toContain("Update now with a restart");
    expect(card()).toContain("Cancel");
    expect(card(false)).not.toContain("Update now with a restart");
  });

  it("says when a staging update falls back to a restart, and how many pushes it holds", () => {
    state.deploy = {
      queue: item({ stage: "staging", when_full: "wait_then_restart", restart_at: "2026-12-18T21:00:00Z", pushes: 3 }),
    };
    const out = card();
    expect(out).toContain("If there is still no room at 18 Dec 2026, 22:00, it updates with a restart.");
    expect(out).toContain("3 pushes");
  });

  it("names a busy instance as the reason", () => {
    state.deploy = { queue: item({ reason: "busy", needed_bytes: null, free_bytes: null }) };
    expect(card()).toContain("Another job is running on this instance");
  });
});

describe("an update whose code is prepared on the server first", () => {
  const apps = (over: Partial<QueuedDeploy> = {}) =>
    item({ reason: "memory", needed_bytes: 4 * GB, can_restart: false, stage: "staging", ...over });

  it("says how much memory or disk is missing, and offers no restart", () => {
    state.deploy = { queue: apps() };
    expect(card()).toContain("needs 4.0 GB of free memory; 1.1 GB is free");
    expect(card()).not.toContain("with a restart");
    expect(card()).toContain("Update now<");
    state.deploy = { queue: apps({ reason: "disk", needed_bytes: 30 * GB }) };
    expect(card()).toContain("needs 30.0 GB of free disk");
  });

  it("names no branch, because it has none", () => {
    state.list = [apps({ reason: "window" }), apps({ id: "dq2", reason: "locked" })];
    const out = renderToStaticMarkup(<WaitingUpdates instances={["shop-main"]} />);
    expect(out).toContain("The deploy window is closed");
    expect(out).toContain("The project is locked");
    expect(out).not.toContain("branch");
  });

  it("is said in Arabic too", () => {
    for (const reason of ["memory", "disk"] as const) {
      const text = dictionary.ar.reason[reason]("4 GB", "1 GB");
      expect(text).toContain("4 GB");
      expect(text).toContain("1 GB");
      expect(text).toMatch(/[\u0600-\u06ff]/);
    }
  });
});

describe("an update that waits for more pushes", () => {
  const settling = (over: Partial<QueuedDeploy> = {}) =>
    item({ reason: "settling", pushes: 3, needed_bytes: null, free_bytes: null, ...over });

  it("says so on the instance's page, with Update now instead of a restart, and nothing about room", () => {
    state.deploy = { queue: settling() };
    const out = card();
    expect(out).toContain("Waiting for more pushes");
    expect(out).toContain("3 pushes so far");
    expect(out).toContain("Update now<");
    expect(out).not.toContain("room");
    expect(out).not.toContain("with a restart");
  });

  it("shows at the top of the branch's history, for that branch's instances only", () => {
    state.list = [settling({ pushes: 1 }), settling({ id: "dq2", instance: "shop-staging" })];
    const out = renderToStaticMarkup(<WaitingUpdates instances={["shop-main"]} />);
    expect(out).toContain("Waiting for more pushes");
    expect(out).toContain("1 push so far");
    expect(out).not.toContain("shop-staging");
    expect(renderToStaticMarkup(<WaitingUpdates instances={["elsewhere"]} />)).toBe("");
  });

  it("names another reason when it does not wait for pushes", () => {
    state.list = [item({ reason: "busy", pushes: 2 })];
    const out = renderToStaticMarkup(<WaitingUpdates instances={["shop-main"]} />);
    expect(out).toContain("The next update is waiting");
    expect(out).toContain("Another job is running on this instance");
  });

  it("is said in Arabic with the right plural", () => {
    expect(dictionary.ar.soFar(1)).toBe("دفعة واحدة حتى الآن");
    expect(dictionary.ar.soFar(2)).toBe("دفعتان حتى الآن");
    expect(dictionary.ar.soFar(3)).toContain("دفعات");
    expect(dictionary.ar.soFar(11)).toContain("دفعة");
  });
});

describe("DeployQueueList", () => {
  beforeEach(() => {
    state.list = undefined;
    state.role = "admin";
  });

  it("lists the waiting updates in order for administrators", () => {
    state.list = [item({ position: 1 }), item({ id: "dq2", instance: "shop-dev", stage: "development", position: 2 })];
    const out = renderToStaticMarkup(<DeployQueueList />);
    expect(out).toContain("Deploy queue");
    expect(out.indexOf("shop-main")).toBeLessThan(out.indexOf("shop-dev"));
    expect(out).toContain("Update shop-dev now with a restart");
    expect(out).toContain("Cancel the waiting update of shop-main");
  });

  it("is not drawn for other roles, nor when nothing waits", () => {
    state.list = [item()];
    state.role = "developer";
    expect(renderToStaticMarkup(<DeployQueueList />)).toBe("");
    state.role = "super_admin";
    state.list = [];
    expect(renderToStaticMarkup(<DeployQueueList />)).toBe("");
  });
});
