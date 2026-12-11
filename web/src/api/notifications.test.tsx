import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CentreItem } from "@/lib/notify";

const sent: string[] = [];
vi.mock("./client", () => ({
  call: vi.fn(),
  api: {
    put: vi.fn(async (path: string) => void sent.push(`PUT ${path}`)),
    post: vi.fn(async (path: string) => void sent.push(`POST ${path}`)),
    del: vi.fn(async (path: string) => void sent.push(`DELETE ${path}`)),
  },
}));

import { centreQuery, NOTIFICATIONS_KEY, useCentreActions, type CentrePage } from "./notifications";

const item = (id: string, seen: boolean, more: Partial<CentreItem> = {}) =>
  ({
    id,
    seen,
    standing: false,
    source: "activity",
    severity: "success",
    kind: "build_succeeded",
    ...more,
  }) as CentreItem;

function actions(client: QueryClient) {
  let found: ReturnType<typeof useCentreActions> | null = null;
  function Probe() {
    found = useCentreActions();
    return null;
  }
  renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <Probe />
    </QueryClientProvider>,
  );
  return found!;
}

const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
const KEY = [...NOTIFICATIONS_KEY, "limit=30"];

describe("the bell's actions", () => {
  let client: QueryClient;
  beforeEach(() => {
    sent.length = 0;
    client = new QueryClient();
    client.setQueryData<CentrePage>(KEY, {
      items: [item("a", false), item("b", true), item("s", true, { standing: true, source: "alert" })],
      total: 3,
      unseen: 1,
      myProjects: [],
    });
  });
  const page = () => client.getQueryData<CentrePage>(KEY)!;

  it("marks one seen and unseen at once, then on the server", async () => {
    const { markSeen, markUnseen } = actions(client);
    markSeen("a");
    await tick();
    expect(page().items.find((i) => i.id === "a")?.seen).toBe(true);
    expect(page().unseen).toBe(0);
    markUnseen("b");
    await tick();
    expect(page().items.find((i) => i.id === "b")?.seen).toBe(false);
    expect(page().unseen).toBe(1);
    expect(sent).toEqual(["PUT /notifications/a/seen", "DELETE /notifications/b/seen"]);
  });

  it("marks everything seen", async () => {
    actions(client).markAllSeen();
    await tick();
    expect(page().items.every((i) => i.seen)).toBe(true);
    expect(sent).toEqual(["POST /notifications/seen"]);
  });

  it("deletes one, and every seen one but the standing notices", async () => {
    const { remove, removeSeen } = actions(client);
    remove("a");
    await tick();
    expect(page().items.map((i) => i.id)).toEqual(["b", "s"]);
    removeSeen();
    await tick();
    expect(page().items.map((i) => i.id)).toEqual(["s"]);
    expect(sent).toEqual(["DELETE /notifications/a", "DELETE /notifications?state=seen"]);
  });

  it("names an id safely in the address", async () => {
    actions(client).markSeen("x/../y");
    await tick();
    expect(sent).toEqual(["PUT /notifications/x%2F..%2Fy/seen"]);
  });
});

describe("the search's address", () => {
  it("leaves out empty filters", () => {
    expect(centreQuery({ q: "tax", kind: "", project: "p1", seen: "false" }, 30)).toBe(
      "q=tax&project=p1&seen=false&limit=30",
    );
    expect(centreQuery({}, 30, 60)).toBe("limit=30&offset=60");
  });
});
