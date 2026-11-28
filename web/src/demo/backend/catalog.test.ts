// The demo's products and starter data (catalog.ts) through its /api/v1: the same permissions, conflicts and checks
// as the panel (web/v1/products.py, web/v1/starter_data.py). Run with `npm test`.

import { beforeAll, beforeEach, describe, expect, test, vi } from "vitest";
import type { BranchProducts, Product, StarterChoices, StarterPreview, StarterTemplate } from "@/api/products";
import { answer, switchRole } from "./api";
import { seedTeams } from "./access";
import { seedCatalog } from "./catalog";
import { seedProjects } from "./projects";
import { seedAll, session } from "./state";

vi.hoisted(() => {
  const g = globalThis as Record<string, unknown>;
  g.document ??= { cookie: "", documentElement: { lang: "en", dir: "ltr", dataset: {} } };
});

async function call(method: string, path: string, body?: unknown) {
  const found = await answer(method, path, new URLSearchParams(), body);
  const json = (found.body ?? {}) as { data?: unknown; detail?: string };
  return { status: found.status, data: json.data, detail: json.detail };
}

beforeAll(() => {
  session.signedIn = true;
});

beforeEach(() => {
  seedAll();
  seedTeams();
  seedProjects();
  seedCatalog();
  switchRole("admin");
});

describe("products", () => {
  test("an administrator defines a product; others only read", async () => {
    const made = await call("POST", "/products", {
      name: "Fleet Plus",
      repository: "acme/fleet-plus",
      modules: ["fleet_plus"],
      versions: ["19.0"],
    });
    expect(made.status).toBe(201);
    expect((made.data as Product).branches).toEqual({ "19.0": "19.0" });
    switchRole("developer");
    expect((await call("GET", "/products")).status).toBe(200);
    expect((await call("POST", "/products", { name: "X" })).status).toBe(403);
    expect((await call("PATCH", "/products/fleet-plus", { name: "Y" })).status).toBe(403);
  });

  test("a change made from an old revision is refused, so no edit is lost unseen", async () => {
    const first = await call("PATCH", "/products/retail-pos", { description: "A", revision: 1 });
    expect(first.status).toBe(200);
    const stale = await call("PATCH", "/products/retail-pos", { description: "B", revision: 1 });
    expect(stale.status).toBe(409);
    expect(stale.detail).toMatch(/meanwhile/);
  });

  test("adding a product to a branch rebuilds its instances; the scope is kept", async () => {
    const added = await call("POST", "/projects/acme-retail/branches/main/products", { product: "fleet-tracking" });
    expect(added.status).toBe(202);
    const data = added.data as BranchProducts & { jobs: { action: string }[] };
    expect(data.products.map((p) => p.id)).toContain("fleet-tracking");
    expect(data.jobs.every((j) => j.action === "Apply products")).toBe(true);
    const refused = await call("POST", "/projects/acme-retail/branches/loyalty-points/products", {
      product: "fleet-tracking",
    });
    expect(refused.status).toBe(409); // a development branch: the product is for staging and production only
    expect((await call("DELETE", "/products/retail-pos")).status).toBe(409); // still on a branch
  });

  test("a developer cannot change a branch's products", async () => {
    switchRole("developer");
    const refused = await call("POST", "/projects/acme-retail/branches/main/products", { product: "fleet-tracking" });
    expect(refused.status).toBe(403);
  });
});

describe("product statuses", () => {
  test("a draft is not added to a branch; a product on sale is not archived", async () => {
    const draft = await call("POST", "/projects/acme-retail/branches/main/products", {
      product: "hr-attendance-kiosk",
    });
    expect(draft.status).toBe(409);
    const archived = await call("PUT", "/products/retail-pos/status", { status: "archived", reason: "Old one" });
    expect(archived.status).toBe(409);
    expect(archived.detail).toMatch(/pause/);
    expect((await call("PUT", "/products/retail-pos/sales", { sales_status: "paused" })).status).toBe(400);
    const paused = await call("PUT", "/products/retail-pos/sales", { sales_status: "paused", reason: "New prices" });
    expect((paused.data as Product).sales_status).toBe("paused");
    switchRole("maintainer");
    expect((await call("PUT", "/products/retail-pos/sales", { sales_status: "on_sale" })).status).toBe(403);
  });

  test("drafts are seen only by those who define products", async () => {
    switchRole("developer");
    const listed = (await call("GET", "/products")).data as Product[];
    expect(listed.map((p) => p.id)).not.toContain("hr-attendance-kiosk");
  });
});

describe("starter data", () => {
  test("templates are checked before they are kept", async () => {
    const refused = await call("POST", "/starter-data", {
      name: "Bad",
      records: [{ model: "res.users", values: { login: "x" } }],
    });
    expect(refused.status).toBe(400);
    const checked = (await call("POST", "/starter-data/validate", { name: "", records: [] })).data as StarterPreview;
    expect(checked.ok).toBe(false);
    expect(checked.problems[0]!.where).toBe("name");
    const listed = (await call("GET", "/starter-data")).data as StarterTemplate[];
    expect(listed[0]!.id).toBe("sample");
    expect(listed.every((t) => t.ok)).toBe(true);
  });

  test("the built-in template and templates named by a rule are kept", async () => {
    expect((await call("PATCH", "/starter-data/sample", { demo: false })).status).toBe(409);
    expect((await call("DELETE", "/starter-data/retail-demo")).status).toBe(409);
    expect((await call("DELETE", "/starter-data/empty-company")).status).toBe(204);
  });

  test("a locked branch offers its template only", async () => {
    const put = await call("PUT", "/projects/acme-retail/starter-data", {
      branch: "main",
      rule: { policy: "lock", template: "empty-company", allowed: [] },
    });
    expect(put.status).toBe(200);
    const choices = (await call("GET", "/projects/acme-retail/branches/main/starter-data")).data as StarterChoices;
    expect(choices.policy).toBe("lock");
    expect(choices.source).toBe("branch");
    expect(choices.choices.map((c) => c.id)).toEqual(["empty-company"]);
    expect(
      (await call("PUT", "/projects/acme-retail/starter-data", { stage: "staging", rule: { policy: "lock" } })).status,
    ).toBe(400);
  });

  test("only the project's leads change its rules", async () => {
    switchRole("developer");
    const refused = await call("PUT", "/projects/acme-retail/starter-data", {
      stage: "development",
      rule: { policy: "always", template: "retail-demo", allowed: [] },
    });
    expect(refused.status).toBe(403);
  });
});
