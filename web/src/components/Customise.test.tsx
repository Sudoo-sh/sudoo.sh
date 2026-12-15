// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { layoutKeys } from "@/api/ui-layout";
import type { Rule } from "@/lib/ui-layout";
import { AREAS } from "@/lib/ui-layout-registry";
import { LayoutProvider, PartControls, Parts, useLayout } from "./Customise";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const hide = (target: string): Rule => ({ target, action: "hide", roles: "everyone" });

let root: Root;
let host: HTMLDivElement;

beforeEach(() => {
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
});

const sections = {
  "overview:summary": <p>summary</p>,
  "overview:projects": <p>projects</p>,
  "overview:attention": <p>attention</p>,
};

function client(rules: Rule[], document: Rule[] = rules) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  queries.setQueryData(layoutKeys.mine, { version: 3, rules, enabled: true });
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(JSON.stringify({ data: { version: 3, updated_by: "sara", updated_at: null, rules: document } }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    ),
  );
  return queries;
}

function Start() {
  const layout = useLayout();
  return (
    <button type="button" id="start" onClick={() => void layout.start()}>
      start
    </button>
  );
}

const draw = async (rules: Rule[], extra?: React.ReactNode) => {
  await act(async () =>
    root.render(
      <QueryClientProvider client={client(rules)}>
        <MemoryRouter>
          <LayoutProvider canEdit>
            <Start />
            <Parts area={AREAS.overview} parts={sections} />
            {extra}
          </LayoutProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
};

const texts = () =>
  [...host.querySelectorAll("p")].filter((p) => !p.closest(".customise-bar")).map((p) => p.textContent);

describe("sections of a page", () => {
  it("are drawn as before, unwrapped, outside a layout", async () => {
    await act(async () => root.render(<Parts area={AREAS.overview} parts={sections} />));
    expect(host.innerHTML).toBe("<p>summary</p><p>projects</p><p>attention</p>");
  });

  it("follow the layout: hidden ones left out, the others in its order", async () => {
    await draw([
      hide("overview:projects"),
      { target: "area:overview", action: "order", value: ["overview:attention"], roles: "everyone" },
    ]);
    expect(texts()).toEqual(["attention", "summary"]);
    expect(host.querySelector(".ui-part")).toBeNull();
  });

  it("show hidden ones faded with their controls in Customise mode, and the eye shows one again", async () => {
    await draw([hide("overview:projects")]);
    await act(async () => host.querySelector<HTMLButtonElement>("#start")!.click());
    expect(texts()).toEqual(["summary", "projects", "attention"]);
    const part = host.querySelector('[data-part="overview:projects"]')!;
    expect(part.hasAttribute("data-hidden")).toBe(true);
    const eye = part.querySelector<HTMLButtonElement>(".part-eye")!;
    expect(eye.getAttribute("aria-pressed")).toBe("false");
    await act(async () => eye.click());
    expect(part.hasAttribute("data-hidden")).toBe(false);
    expect(document.body.textContent).toContain("1 change not saved");
  });

  it("move with the arrow keys on the handle", async () => {
    await draw([]);
    await act(async () => host.querySelector<HTMLButtonElement>("#start")!.click());
    const handle = host.querySelector<HTMLButtonElement>('[data-part="overview:summary"] .part-handle')!;
    await act(async () => handle.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })));
    expect(texts()).toEqual(["projects", "summary", "attention"]);
    await act(async () => handle.dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true })));
    expect(texts()).toEqual(["projects", "attention", "summary"]);
  });

  it("never offer to hide or rename a protected part", async () => {
    await draw([], <PartControls area={AREAS.operations} id="menu:/activity" name="Audit log" />);
    await act(async () => host.querySelector<HTMLButtonElement>("#start")!.click());
    const controls = [...host.querySelectorAll(".part-controls")].at(-1)!;
    expect(controls.querySelector(".part-eye")).toBeNull();
    expect(controls.querySelector(".part-rename")).toBeNull();
    expect(controls.textContent).toContain("Always shown");
  });
});
