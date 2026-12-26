// The Resources section of an instance's Settings tab checks its values as they are typed, as a project's Resources
// section does, and a change the server refuses closes the Apply question. The page runs against the demo backend.

// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

const { chart } = vi.hoisted(() => ({ chart: () => <div /> }));
vi.mock("@/components/charts/LiveChart", () => ({ LiveChart: chart }));
vi.mock("@/components/charts/Sparkline", () => ({ Sparkline: chart }));
vi.mock("@/components/charts/Bars", () => ({ Bars: chart }));
vi.mock("@/components/charts/Ring", () => ({ Ring: chart }));

import { keys } from "@/api/queries";
import type { Instance, InstanceResources, RightSize, Role } from "@/api/types";
import { RightSizeNote } from "@/components/ResourcesCard";
import { answer } from "@/demo/backend/api";
import { setOwn } from "@/demo/backend/resources";
import { instances, seedAll, session } from "@/demo/backend/state";
import { day } from "@/lib/format";
import type { OdooInstance } from "@/lib/runs";
import { seedProjects } from "@/demo/backend/projects";
import { RequireSession } from "@/components/Session";
import { startDemo } from "@/test/demo-page";
import { InstanceView } from "@/pages/Instance";

beforeAll(startDemo);

let root: Root;
let host: HTMLElement;

beforeEach(() => {
  seedAll();
  seedProjects();
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  document.body.innerHTML = "";
});

const wait = (ms = 25) =>
  act(async () => {
    await new Promise((resolve) => setTimeout(resolve, ms));
  });

async function until<T>(find: () => T | null | undefined): Promise<T> {
  for (let round = 0; round < 200; round++) {
    const found = find();
    if (found) return found;
    await wait();
  }
  throw new Error("not found");
}

async function show(name: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  await act(async () => {
    root.render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[`/i/${name}/settings`]}>
          <Routes>
            <Route element={<RequireSession />}>
              <Route path="*" element={<InstanceView name={name} tab="settings" />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  });
  return client;
}

async function idle(stage: Instance["stage"]) {
  const list = (await answer("GET", "/instances", new URLSearchParams(), undefined)).body as { data: Instance[] };
  return list.data.find((i) => i.odoo && i.stage === stage && i.status === "online" && !i.current_job)!.name;
}

const field = (knob: string) => document.getElementById(`resource-${knob}`) as HTMLInputElement | null;
const applyButton = () =>
  [...document.querySelectorAll<HTMLButtonElement>(".resources-card .card-foot button")].find(
    (b) => b.textContent?.trim() === "Apply",
  )!;
const dialog = () => document.querySelector<HTMLElement>('[data-slot="dialog-content"]');

/** Types `value` into the field as a person would (React reads the native setter's value on input). */
async function type(input: HTMLInputElement, value: string) {
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
    setter.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

describe("an instance's Resources section", () => {
  it("says workers above the maximum are refused while typing, and keeps Apply off", async () => {
    await show(await idle("development"));
    const workers = await until(() => field("odoo_workers"));
    await type(workers, "50");
    await wait();
    expect(workers.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById("resource-odoo_workers-problem")?.textContent).toContain("At most 8 workers");
    expect(applyButton().disabled).toBe(true);
    await type(workers, "4");
    await wait();
    expect(workers.getAttribute("aria-invalid")).toBeNull();
    expect(applyButton().disabled).toBe(false);
  });

  it("reads GB as memory, and says at once when memory does not read", async () => {
    await show(await idle("development"));
    const memory = await until(() => field("odoo_memory_limit"));
    await type(memory, "2GB");
    await wait(450);
    expect(memory.getAttribute("aria-invalid")).toBeNull();
    expect(memory.parentElement?.textContent).toContain("2.0 GB");
    await type(memory, "lots");
    await wait();
    expect(memory.getAttribute("aria-invalid")).toBe("true");
    expect(applyButton().disabled).toBe(true);
  });

  it("shows the server's own refusal as it is typed (checked a moment after the last keystroke)", async () => {
    await show(await idle("development"));
    const soft = await until(() => field("odoo_limit_memory_soft_mb"));
    const hard = field("odoo_limit_memory_hard_mb")!;
    await type(soft, "900");
    await type(hard, "800");
    await until(() => document.querySelector(".resources-card")?.textContent?.includes("soft memory limit per worker"));
    expect(applyButton().disabled).toBe(true);
  });

  it("closes the Apply question when the change is refused", async () => {
    const name = await idle("development");
    await show(name);
    const workers = await until(() => field("odoo_workers"));
    await type(workers, "2");
    await wait(450);
    // the instance becomes busy after the form was checked: the change is refused when it is applied
    await answer("POST", `/instances/${name}/actions/restart`, new URLSearchParams(), {});
    await act(async () => applyButton().click());
    const asked = await until(dialog);
    const confirm = [...asked.querySelectorAll<HTMLButtonElement>("button")].find(
      (b) => b.textContent?.trim() === "Apply",
    )!;
    await act(async () => confirm.click());
    await wait(50);
    expect(dialog()).toBeNull();
  });
});

describe("whether the limits fit, in an instance's Resources section", () => {
  const advice = () => document.querySelector<HTMLElement>(".resources-fit");
  const button = (within: HTMLElement, text: string) =>
    [...within.querySelectorAll<HTMLButtonElement>("button")].find((b) => b.textContent?.trim() === text)!;
  const own = async (name: string) =>
    (
      (await answer("GET", `/instances/${name}/resources`, new URLSearchParams(), undefined)).body as {
        data: InstanceResources;
      }
    ).data.own.odoo_memory_limit;
  const sign = (role: Role) => (session.role = role);
  afterEach(() => sign("admin"));

  it("says a limit is far too high, with the peak and the period, and opens the question with the value", async () => {
    const name = await idle("production");
    await show(name);
    const card = await until(advice);
    expect(card.textContent).toContain("far above what was used");
    expect(card.textContent).toContain("Limit 6.0 GB, highest use 1.9 GB in the last 21 days");
    expect(card.textContent).toContain("50% more");
    await act(async () => button(card, "Review the change").click());
    const asked = await until(dialog);
    expect(asked.textContent).toContain("Odoo memory: from 6.0 GB to 3.0 GB");
    expect(asked.textContent).toContain("This is a production instance");
    expect(field("odoo_memory_limit")!.value).toBe("3072m");
    expect(field("odoo_limit_time_real")!.value).toBe("300"); // the other limits stay
    expect(await own(name)).toBe("6g"); // nothing was sent
    await act(async () => button(asked, "Cancel").click());
    expect(field("odoo_memory_limit")!.value).toBe("6g");
    expect(await own(name)).toBe("6g");
  });

  it("applies the value only when the person confirms, and then measures again", async () => {
    const name = await idle("staging");
    await show(name);
    const card = await until(advice);
    expect(card.textContent).toContain("nearly reached");
    await act(async () => button(card, "Review the change").click());
    await act(async () => button(dialog()!, "Apply").click());
    await until(() => (dialog() ? null : true));
    expect(await own(name)).toBe("1792m");
  });

  /** What the server says next about the instance's limits, as a refresh of the page's data brings it. */
  const answers = (client: QueryClient, name: string, change: (fit: RightSize) => Partial<RightSize>) =>
    act(async () => {
      client.setQueryData<InstanceResources>(keys.resources(name), (data) => ({
        ...data!,
        right_size: { ...data!.right_size!, ...change(data!.right_size!) },
      }));
      await new Promise((resolve) => setTimeout(resolve, 25));
    });

  it("offers no change the server cannot hold, and says why", async () => {
    const name = await idle("production");
    const client = await show(name);
    await until(advice);
    await answers(client, name, () => ({ refusal: "This server has no room for it." }));
    expect(advice()!.textContent).toContain("This server has no room for it.");
    expect(button(advice()!, "Review the change")).toBeUndefined();
  });

  it("says of a processor limit what the busiest five minutes were", async () => {
    const name = await idle("production");
    const client = await show(name);
    await until(advice);
    await answers(client, name, () => ({
      advice: [{ knob: "odoo_cpu_limit", direction: "raise", limit: 2, peak: 1.9, value: 2.5 }],
    }));
    const said = advice()!.textContent;
    expect(said).toContain("Limit 2 cores, busiest five minutes 1.9 cores");
    expect(said).toContain("look here again some days after a change");
  });

  it("puts the note on the Settings tab of an ERPNext instance", async () => {
    const list = (await answer("GET", "/instances", new URLSearchParams(), undefined)).body as { data: Instance[] };
    await show(list.data.find((i) => !i.odoo)!.name);
    await until(() => document.body.textContent?.includes("There is no advice for ERPNext instances yet."));
  });

  it("says from which date there can be advice, until there are enough days", async () => {
    const name = await idle("staging");
    setOwn(instances.get(name) as OdooInstance, { odoo_memory_limit: "2g" }); // changed just now
    await show(name);
    const card = await until(advice);
    expect(card.textContent).toContain(`Advice from ${day(Date.now() / 1000 + 7 * 86400)} at the earliest`);
    expect(card.textContent).toContain("it needs 7 days of measurements");
    expect(button(card, "Review the change")).toBeUndefined();
  });

  it("says plainly that there is no advice for ERPNext yet, and nothing to those who would not get it", async () => {
    const note = async (right_size: Partial<RightSize> | null) => {
      const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
      client.setQueryData(keys.resources("books"), { right_size });
      host = document.createElement("div");
      document.body.appendChild(host);
      root = createRoot(host);
      await act(async () =>
        root.render(
          <QueryClientProvider client={client}>
            <RightSizeNote name="books" />
          </QueryClientProvider>,
        ),
      );
      return host.textContent;
    };
    expect(await note({ reason: "not_adjustable" })).toContain("There is no advice for ERPNext instances yet.");
    act(() => root.unmount());
    host.remove();
    expect(await note(null)).toBe("");
  });

  it("waits while the form has changes of its own", async () => {
    await show(await idle("production"));
    const card = await until(advice);
    await type(field("odoo_workers")!, "2");
    expect(button(card, "Review the change").disabled).toBe(true);
    expect(card.textContent).toContain("Apply or discard the changes in the form first.");
  });

  it("shows nothing without a limit", async () => {
    await show(await idle("development"));
    await until(() => field("odoo_workers"));
    expect(advice()).toBeNull();
  });

  it("shows it to nobody who may not change resources", async () => {
    const name = await idle("development");
    setOwn(instances.get(name) as OdooInstance, { odoo_memory_limit: "2g" }); // something to say: collecting
    await show(name);
    await until(advice);
    act(() => root.unmount());
    host.remove();
    sign("developer"); // operates development instances, and may not change their resources
    await show(name);
    await until(() => field("odoo_workers"));
    expect(advice()).toBeNull();
  });

  // last: it applies a value to production, which the demo keeps for the rest of this file
  it("lists in the question what it will send, though newer advice arrives while it is open", async () => {
    const name = await idle("production");
    const client = await show(name);
    const card = await until(advice);
    await act(async () => button(card, "Review the change").click());
    await until(dialog);
    await answers(client, name, (fit) => ({ advice: [{ ...fit.advice[0]!, value: "5120m" }] }));
    expect(dialog()!.textContent).toContain("Odoo memory: from 6.0 GB to 3.0 GB");
    await act(async () => button(dialog()!, "Apply").click());
    await until(() => (dialog() ? null : true));
    expect(await own(name)).toBe("3072m");
  });
});
