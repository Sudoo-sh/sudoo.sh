// A page tour opens by itself on a first visit without taking the keyboard focus: it is announced politely, F6 moves
// focus into it and back, and a dialog that closes while the tour waits gives focus back to its own opener.

// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, useNavigate, type NavigateFunction } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { askTour, PANEL_TOUR_ID, PROJECTS_TOUR } from "@/lib/tour";

const tours = { seen: [PANEL_TOUR_ID], tips: true, enabled: true };
vi.mock("./Session", () => ({ useMe: () => ({ user: "amal", tours }) }));
vi.mock("@/api/client", () => ({ api: { get: async () => ({ tours }) } }));
vi.mock("./app/overlay", () => ({ useToast: () => () => {} }));
const saveTours = vi.hoisted(() => vi.fn(async () => true));
vi.mock("./useTours", () => ({ useSaveTours: () => saveTours }));
vi.mock("./app/effects", () => ({
  LearnMore: ({ children, onClick }: { children: React.ReactNode; onClick: () => void }) => (
    <a href="#learn" onClick={onClick}>
      {children}
    </a>
  ),
}));

import { Tour } from "./Tour";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

let root: Root;
let page: HTMLElement;
let opener: HTMLButtonElement;

beforeEach(() => {
  vi.useFakeTimers();
  // jsdom lays nothing out: every element counts as drawn on the screen
  Element.prototype.scrollIntoView ??= () => {};
  vi.spyOn(HTMLElement.prototype, "getClientRects").mockReturnValue([new DOMRect(0, 0, 10, 10)] as never);
  page = document.createElement("div");
  page.innerHTML = '<button id="opener">Open a dialog</button><div data-tour="projects-new">New</div>';
  document.body.appendChild(page);
  opener = page.querySelector("#opener")!;
  root = createRoot(page.appendChild(document.createElement("div")));
});
afterEach(() => {
  act(() => root.unmount());
  document.body.innerHTML = "";
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const popover = () => document.querySelector<HTMLElement>("[data-tour-popover]");
const press = (key: string) =>
  act(async () => {
    document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
  });

let navigate: NavigateFunction;
function Navigator() {
  navigate = useNavigate();
  return null;
}
const wait = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
const go = (to: string, replace = false) => act(async () => navigate(to, { replace }));

function visit(address: string) {
  act(() =>
    root.render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[address]}>
          <Navigator />
          <Tour def={PROJECTS_TOUR} />
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  );
}

async function openTour() {
  opener.focus();
  visit("/projects");
  await wait(1300);
  expect(popover()).not.toBeNull();
}

describe("a page tour and the keyboard focus", () => {
  it("opens without moving the focus, and says so politely", async () => {
    await openTour();
    expect(document.activeElement).toBe(opener);
    const status = document.querySelector('[role="status"]');
    expect(status?.getAttribute("aria-live")).toBe("polite");
    expect(status?.textContent).toContain("F6");
  });

  it("is reached with F6 and left with F6 again, back where the focus was", async () => {
    await openTour();
    await press("F6");
    expect(popover()!.contains(document.activeElement)).toBe(true);
    await press("F6");
    expect(document.activeElement).toBe(opener);
  });

  it("gives the focus back when it closes from inside, and leaves it alone otherwise", async () => {
    await openTour();
    await press("F6");
    await press("Escape");
    expect(popover()).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it("does not take the focus when a dialog closes: the dialog's opener keeps it", async () => {
    await openTour();
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.appendChild(dialog);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(popover()).toBeNull(); // the tour waits while a dialog is open
    dialog.remove();
    opener.focus(); // what a dialog does as it closes: focus back to the control that opened it
    await act(async () => {
      await vi.advanceTimersByTimeAsync(50);
    });
    expect(popover()).not.toBeNull();
    expect(document.activeElement).toBe(opener);
  });
});

describe("a page tour and a link to one place of the page", () => {
  beforeEach(() => saveTours.mockClear());

  it.each(["/settings?tab=instances&focus=odoo_admin_password", "/projects/acme#submodule-projects"])(
    "does not start by itself at %s, and is not marked as seen",
    async (address) => {
      visit(address);
      await wait(20_000);
      expect(popover()).toBeNull();
      expect(saveTours).not.toHaveBeenCalled();
    },
  );

  it("stays away for the whole visit when the page takes the place out of the address", async () => {
    visit("/settings?tab=instances&focus=odoo_admin_password");
    await wait(500);
    await go("/settings?tab=instances", true);
    await wait(20_000);
    expect(popover()).toBeNull();
  });

  it("does not start when a button of the page leads to a place before the tour began", async () => {
    visit("/settings");
    await wait(500);
    await go("/settings?tab=instances&focus=odoo_admin_password");
    await go("/settings?tab=instances", true);
    await wait(20_000);
    expect(popover()).toBeNull();
  });

  it("starts at the next ordinary visit", async () => {
    visit("/projects/acme#submodule-projects");
    await wait(5000);
    await go("/projects/nile");
    await wait(1300);
    expect(popover()).not.toBeNull();
  });

  it("starts as usual at an address that only chooses a tab", async () => {
    visit("/settings?tab=instances");
    await wait(1300);
    expect(popover()).not.toBeNull();
  });

  it("still starts when the person asks for it", async () => {
    visit("/settings?tab=instances&focus=odoo_admin_password");
    await wait(5000);
    await act(async () => askTour(PROJECTS_TOUR.id));
    await wait(50);
    expect(popover()).not.toBeNull();
  });
});
