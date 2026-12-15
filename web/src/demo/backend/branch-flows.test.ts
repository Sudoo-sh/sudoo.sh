// The demo's branch flows (api.ts, branch-flows.ts): the merge review with its writes off by default and never into
// production, "Use this branch for production" and the production address. Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { MergeReview, ProductionSwitchOffer, ProjectAddress, ProjectDetail } from "@/api/types";
import { answer } from "./api";
import { seedTeams } from "./access";
import { seedProjects } from "./projects";
import { seedAll, session, settings } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown, query = "") {
  const found = await answer(method, path, new URLSearchParams(query), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string };
  return { status: found.status, data: json.data, detail: json.detail };
}

const set = (key: string, value: unknown) => {
  const found = settings.find((s) => s.key === key);
  if (found) found.value = value as never;
};

beforeAll(() => {
  session.signedIn = true;
});

async function branches() {
  const project = (await call("GET", "/projects/acme-retail")).data as ProjectDetail;
  const production = project.branches_list.find((b) => b.stage === "production")!.name;
  const other = project.branches_list.find((b) => b.stage !== "production")!.name;
  return { production, other };
}

describe("branch flows", () => {
  beforeEach(() => {
    seedAll();
    seedTeams();
    seedProjects();
  });

  test("the merge review reads, and offers neither write by default", async () => {
    const { production, other } = await branches();
    const found = await call(
      "GET",
      "/projects/acme-retail/merge-review",
      undefined,
      `source=${other}&target=${production}`,
    );
    const review = found.data as MergeReview;
    expect(found.status).toBe(200);
    expect(review.production).toBe(true);
    expect(review.links.pull_request).toContain("?expand=1");
    expect(review.actions.pull_request.state).toBe("off");
    expect(review.actions.merge.state).toBe("off");
    const refused = await call("POST", "/projects/acme-retail/merge-review/merge", {
      source: other,
      target: production,
    });
    expect(refused.status).toBe(400); // confirm_production first
  });

  test("the panel never merges into production unless allowed", async () => {
    const { production, other } = await branches();
    set("branch_merge_by_panel", true);
    const review = (
      await call("GET", "/projects/acme-retail/merge-review", undefined, `source=${other}&target=${production}`)
    ).data as MergeReview;
    expect(review.actions.merge).toMatchObject({ available: false, state: "production" });
    set("branch_merge_by_panel", false);
  });

  test("use this branch for production is offered for a branch that is not production", async () => {
    const { production, other } = await branches();
    const offer = (await call("GET", `/projects/acme-retail/branches/${other}/production-switch`))
      .data as ProductionSwitchOffer;
    expect(offer.production.branch).toBe(production);
    const again = (await call("GET", `/projects/acme-retail/branches/${production}/production-switch`))
      .data as ProductionSwitchOffer;
    expect(again.reason).toBe("production_already");
    const untyped = await call("POST", `/projects/acme-retail/branches/${other}/production-switch`, {
      confirm_production: true,
    });
    expect(untyped.status).toBe(400);
  });

  test("the address can be renamed only with a named tunnel, after its checks", async () => {
    const before = (await call("GET", "/projects/acme-retail/address")).data as ProjectAddress;
    expect(before.reason).toBe("exposure");
    set("exposure", "cloudflare-tunnel");
    const named = (await call("GET", "/projects/acme-retail/address")).data as ProjectAddress;
    expect(named.supported).toBe(true);
    const bad = (await call("POST", "/projects/acme-retail/address/check", { label: "Not ok" })).data as {
      ok: boolean;
    };
    expect(bad.ok).toBe(false);
    const good = (await call("POST", "/projects/acme-retail/address/check", { label: "acme" })).data as { ok: boolean };
    expect(good.ok).toBe(true);
    set("exposure", "direct");
  });
});
