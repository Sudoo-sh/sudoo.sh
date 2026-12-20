// A toast's buttons work, also while a drawer or a dialog is open under it (components/app/overlay.tsx): its close
// button closes it, its action runs, and the drawer stays open. Run with `npm test`.

// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { useEffect } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Drawer, ToastProvider, useToast, type ToastOptions } from "./overlay";

// the words read the chosen language from the page when they load: no page here
vi.mock("@/i18n", () => ({ useT: () => ({ common: { close: "Close" } }) }));

function Push({ options }: { options: ToastOptions }) {
  const toast = useToast();
  useEffect(() => toast("info", "Build of 19.0-v4 started", "Logistic", options), [toast, options]);
  return null;
}

/** A press as the browser sends it: the pointer goes down (a dialog under the toast hears it), then the click. */
function press(element: HTMLElement) {
  fireEvent.pointerDown(element);
  fireEvent.mouseDown(element);
  fireEvent.pointerUp(element);
  fireEvent.mouseUp(element);
  fireEvent.click(element);
}

const toast = () => screen.queryByText("Build of 19.0-v4 started")?.closest(".toast") ?? null;
const open = (node: HTMLElement | null) => !!node && !node.hasAttribute("data-closing");

beforeEach(() => {
  window.matchMedia = (() => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
});
afterEach(cleanup);

describe("a toast over an open drawer", () => {
  function setup(run = vi.fn()) {
    const closed = vi.fn();
    const options: ToastOptions = { action: { label: "Open the log", run } };
    render(
      <ToastProvider>
        <Drawer title="Get latest code" onClose={closed}>
          <p>The job&apos;s steps</p>
        </Drawer>
        <Push options={options} />
      </ToastProvider>,
    );
    return { run, closed };
  }

  it("closes with its close button, and the drawer stays open", async () => {
    const { closed } = setup();
    await waitFor(() => expect(open(toast() as HTMLElement)).toBe(true));
    // the drawer listens for a press outside it only from the next tick on, as in the browser
    await new Promise((resolve) => setTimeout(resolve, 0));

    // the drawer has a close button too: the toast's own
    press(closeOfToast());

    await waitFor(() => expect(open(toast() as HTMLElement | null)).toBe(false));
    expect(screen.getByText("The job's steps")).toBeTruthy();
    expect(closed).not.toHaveBeenCalled();
  });

  it("runs its action, and the drawer stays open", async () => {
    const { run, closed } = setup();
    await waitFor(() => expect(open(toast() as HTMLElement)).toBe(true));
    await new Promise((resolve) => setTimeout(resolve, 0));

    press(screen.getByText("Open the log"));

    expect(run).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(open(toast() as HTMLElement | null)).toBe(false));
    expect(screen.getByText("The job's steps")).toBeTruthy();
    expect(closed).not.toHaveBeenCalled();
  });
});

function closeOfToast() {
  return toast()!.querySelector<HTMLElement>(".toast-close")!;
}

describe("the toasts' pointer area", () => {
  // jsdom applies no style sheets: the rules themselves. An open drawer puts pointer-events: none on <body>; each
  // toast takes the pointer back, while the column around and between them lets it through to the page.
  const css = readFileSync(join(__dirname, "../../styles/_components.scss"), "utf8");
  const rule = (selector: string) =>
    css.match(new RegExp(`^${selector.replace(".", "\\.")} \\{([^}]*)`, "m"))?.[1] ?? "";

  it("lets the pointer through around the toasts", () => {
    expect(rule(".toasts")).toMatch(/pointer-events: none;/);
  });

  it("takes the pointer on each toast, whatever <body> says", () => {
    expect(rule(".toast")).toMatch(/pointer-events: auto;/);
  });
});
