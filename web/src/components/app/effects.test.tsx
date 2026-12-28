// The extra effects' components (components/app/effects.tsx), as people meet them: what is read out, what changes
// and when, and the plain version when the panel's effects are off or the device asks for reduced motion.
// Run with `npm test`.

// @vitest-environment jsdom
import { act, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { applyEffects } from "@/lib/effects";
import {
  CardStack,
  LearnMore,
  PageTitle,
  PlusMenu,
  PLUS_CLOSE_DELAY,
  PLUS_OPEN_DELAY,
  RollingNumber,
  SkeletonReveal,
  StepIn,
  TextReveal,
  TextSwap,
  useClearDissolve,
  useDone,
} from "./effects";
import { MemoryRouter } from "react-router";

(globalThis as Record<string, unknown>).IS_REACT_ACT_ENVIRONMENT = true;

function preferReducedMotion(reduce: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: reduce && query.includes("reduce"),
    addEventListener: () => {},
    removeEventListener: () => {},
  })) as unknown as typeof window.matchMedia;
}

let root: Root;
let host: HTMLElement;
beforeEach(() => {
  preferReducedMotion(false);
  applyEffects(undefined);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  Element.prototype.animate = (() => ({
    finished: Promise.resolve(),
    cancel() {},
    addEventListener() {},
  })) as unknown as Element["animate"];
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.useRealTimers();
});

const draw = (node: React.ReactNode) => act(() => root.render(<MemoryRouter>{node}</MemoryRouter>));

describe("TextSwap", () => {
  it("keeps the old label on its way out while the new one comes in, then lets it go", () => {
    vi.useFakeTimers();
    draw(<TextSwap text="Restart" />);
    draw(<TextSwap text="Restarting…" />);
    const parts = [...host.querySelectorAll(".text-swap-item")];
    expect(parts.map((p) => [p.textContent, p.getAttribute("data-state")])).toEqual([
      ["Restart", "leaving"],
      ["Restarting…", "entering"],
    ]);
    // only the new one is read out
    expect(parts[0]!.getAttribute("aria-hidden")).toBe("true");
    act(() => vi.advanceTimersByTime(400));
    expect(host.querySelectorAll(".text-swap-item")).toHaveLength(1);
    expect(host.textContent).toContain("Restarting…");
  });

  it("keeps room for its longest label, so the button around it never changes size", () => {
    draw(<TextSwap text="Restart" reserve={["Restart", "Restarting…", "Restarted"]} />);
    const sizers = [...host.querySelectorAll(".text-swap-sizer")].map((s) => s.textContent);
    expect(sizers).toEqual(["Restart", "Restarting…", "Restarted"]);
    expect(host.querySelector(".text-swap-sizer")!.getAttribute("aria-hidden")).toBe("true");
  });

  it("changes the label at once with reduced motion", () => {
    preferReducedMotion(true);
    draw(<TextSwap text="Restart" />);
    draw(<TextSwap text="Restarted" />);
    expect([...host.querySelectorAll(".text-swap-item")].map((p) => p.textContent)).toEqual(["Restarted"]);
  });
});

describe("useDone", () => {
  function Probe({ id, ok }: { id: string | null; ok: boolean }) {
    return <b>{useDone(id, ok, 1000) ? "done" : "idle"}</b>;
  }

  it("says done for a moment when a new success arrives, then goes back", () => {
    vi.useFakeTimers();
    draw(<Probe id={null} ok={false} />);
    expect(host.textContent).toBe("idle");
    draw(<Probe id="job-1" ok />);
    expect(host.textContent).toBe("done");
    act(() => vi.advanceTimersByTime(1001));
    expect(host.textContent).toBe("idle");
  });

  it("never says done for a failure", () => {
    draw(<Probe id="job-2" ok={false} />);
    expect(host.textContent).toBe("idle");
  });

  it("does not say done again for the same outcome", () => {
    vi.useFakeTimers();
    draw(<Probe id="job-3" ok />);
    act(() => vi.advanceTimersByTime(1001));
    draw(<Probe id="job-3" ok />);
    expect(host.textContent).toBe("idle");
  });
});

describe("RollingNumber", () => {
  it("reads out the whole value once, the rolling digits hidden from screen readers", () => {
    draw(<RollingNumber value={42} format={(n) => `${n}`} />);
    expect(host.querySelector(".sr-only")!.textContent).toBe("42");
    expect(host.querySelector(".roll")!.getAttribute("aria-hidden")).toBe("true");
  });

  it("rolls the digits that changed, in the direction the number went", () => {
    draw(<RollingNumber value={128} />);
    draw(<RollingNumber value={131} />);
    const rolled = [...host.querySelectorAll(".roll-digit[data-roll]")].map((d) => [
      d.textContent,
      d.getAttribute("data-roll"),
    ]);
    expect(rolled).toEqual([
      ["3", "up"],
      ["1", "up"],
    ]);
    draw(<RollingNumber value={129} />);
    expect(host.querySelector(".roll-digit[data-roll]")!.getAttribute("data-roll")).toBe("down");
  });

  it("is the plain gliding number when the effects are off", () => {
    applyEffects({ on: false });
    draw(<RollingNumber value={7} />);
    expect(host.querySelector(".roll")).toBeNull();
    expect(host.querySelector(".num")!.textContent).toBe("7");
  });
});

describe("TextReveal", () => {
  it("brings a heading in word by word while it is read out whole", () => {
    draw(<TextReveal text="Sign in to Sudoo.sh" />);
    const words = [...host.querySelectorAll(".text-reveal-word")];
    expect(words.map((w) => w.textContent)).toEqual(["Sign", "in", "to", "Sudoo.sh"]);
    expect(host.querySelector(".text-reveal > .sr-only")!.textContent).toBe("Sign in to Sudoo.sh");
    expect(host.querySelector(".text-reveal-words")!.getAttribute("aria-hidden")).toBe("true");
    expect((words[2] as HTMLElement).style.getPropertyValue("--word")).toBe("2");
  });

  it("is the plain text when the effects are off", () => {
    applyEffects({ on: false });
    draw(<TextReveal text="Welcome" />);
    expect(host.innerHTML).toBe("Welcome");
  });
});

describe("LearnMore", () => {
  it("is a link with its arrow, which turns round in Arabic", () => {
    draw(<LearnMore to="/help">Learn more</LearnMore>);
    const link = host.querySelector("a.learn-more")!;
    expect(link.getAttribute("href")).toBe("/help");
    expect(link.querySelector(".learn-more-arrow.flip-rtl")).not.toBeNull();
    expect(link.querySelector(".learn-more-arrow")!.getAttribute("aria-hidden")).toBe("true");
  });
});

describe("SkeletonReveal", () => {
  it("shows the skeleton, then reveals what came", () => {
    draw(
      <SkeletonReveal loading skeleton={<i className="sk" />}>
        <b>42</b>
      </SkeletonReveal>,
    );
    expect(host.querySelector(".sk")).not.toBeNull();
    draw(
      <SkeletonReveal loading={false} skeleton={<i className="sk" />}>
        <b>42</b>
      </SkeletonReveal>,
    );
    expect(host.querySelector(".sk")).toBeNull();
    expect(host.querySelector(".skeleton-reveal")!.textContent).toBe("42");
  });

  it("does not play the reveal for content that was already there (nothing was waited for)", () => {
    draw(
      <SkeletonReveal loading={false} skeleton={<i />}>
        <b>42</b>
      </SkeletonReveal>,
    );
    expect(host.querySelector(".skeleton-reveal")).toBeNull();
    expect(host.textContent).toBe("42");
  });
});

describe("useClearDissolve", () => {
  function Search({ text = "odoo 19", direction }: { text?: string; direction?: "ltr" | "rtl" }) {
    const [value, setValue] = useState(text);
    const input = useClearDissolve<HTMLInputElement>(value);
    return (
      <span className="field">
        <input ref={input} value={value} style={{ direction }} onChange={(e) => setValue(e.target.value)} />
        <button onClick={() => setValue("")}>clear</button>
        <button onClick={() => setValue("odoo 1")}>back</button>
      </span>
    );
  }

  it("leaves the cleared words dissolving where they were, hidden from screen readers", () => {
    draw(<Search />);
    act(() => host.querySelectorAll("button")[0]!.click());
    const ghost = host.querySelector(".dissolve")!;
    expect(ghost.getAttribute("aria-hidden")).toBe("true");
    expect(ghost.textContent).toBe("odoo 19");
    expect(ghost.querySelectorAll(".dissolve-char")).toHaveLength(7);
    // the field's hint waits until the words have gone
    expect(host.querySelector("input")!.dataset.dissolving).toBe("");
  });

  it("keeps the cleared words in their own reading order, whatever the page's direction", () => {
    draw(<Search direction="rtl" />);
    act(() => host.querySelectorAll("button")[0]!.click());
    expect(host.querySelector<HTMLElement>(".dissolve")!.dir).toBe("ltr");
    draw(<Search key="arabic" text="مخزون المتجر" direction="ltr" />);
    act(() => host.querySelectorAll("button")[0]!.click());
    expect([...host.querySelectorAll<HTMLElement>(".dissolve")].at(-1)!.dir).toBe("rtl");
  });

  it("does nothing for one character taken away (typing, not clearing)", () => {
    draw(<Search />);
    act(() => host.querySelectorAll("button")[1]!.click());
    expect(host.querySelector(".dissolve")).toBeNull();
  });

  it("does nothing with reduced motion", () => {
    preferReducedMotion(true);
    draw(<Search />);
    act(() => host.querySelectorAll("button")[0]!.click());
    expect(host.querySelector(".dissolve")).toBeNull();
  });
});

describe("PlusMenu", () => {
  const menu = (
    <PlusMenu
      label="New"
      items={[
        { key: "instance", label: "New instance", to: "/new", icon: <i /> },
        { key: "project", label: "New project", to: "/projects/new", icon: <i /> },
      ]}
    />
  );

  it("opens into its choices and says so, and Escape closes it again", () => {
    draw(menu);
    const button = host.querySelector<HTMLButtonElement>("button.plus-menu-trigger")!;
    expect(button.getAttribute("aria-expanded")).toBe("false");
    act(() => button.click());
    expect(button.getAttribute("aria-expanded")).toBe("true");
    const links = [...host.querySelectorAll<HTMLAnchorElement>(".plus-menu-item")];
    expect(links.map((a) => [a.textContent, a.getAttribute("href"), a.tabIndex])).toEqual([
      ["New instance", "/new", 0],
      ["New project", "/projects/new", 0],
    ]);
    act(() => {
      host.querySelector(".plus-menu")!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("keeps closed choices out of the keyboard's way", () => {
    draw(menu);
    expect([...host.querySelectorAll<HTMLAnchorElement>(".plus-menu-item")].map((a) => a.tabIndex)).toEqual([-1, -1]);
  });

  /** The pointer moving from `from` onto `to`, as the browser tells it (React's enter and leave come from these). */
  function move(from: Element, to: Element, pointerType = "mouse") {
    const send = (type: string, target: Element, related: Element) => {
      const event = new MouseEvent(type, { bubbles: true, relatedTarget: related });
      Object.defineProperty(event, "pointerType", { value: pointerType });
      target.dispatchEvent(event);
    };
    act(() => {
      send("pointerout", from, to);
      send("pointerover", to, from);
    });
  }
  const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms));
  const expanded = () => host.querySelector("button.plus-menu-trigger")!.getAttribute("aria-expanded");

  it("opens when the mouse rests on it, and shows its choices", () => {
    vi.useFakeTimers();
    draw(menu);
    const button = host.querySelector<HTMLButtonElement>("button.plus-menu-trigger")!;
    move(document.body, button);
    wait(PLUS_OPEN_DELAY - 10);
    expect(expanded()).toBe("false"); // passing over it does nothing
    wait(10);
    expect(expanded()).toBe("true");
    expect(
      [...host.querySelectorAll<HTMLAnchorElement>(".plus-menu-item")].map((a) => [a.textContent, a.tabIndex]),
    ).toEqual([
      ["New instance", 0],
      ["New project", 0],
    ]);
  });

  it("stays open while the mouse moves over its choices, and closes a moment after it leaves them", () => {
    vi.useFakeTimers();
    draw(menu);
    const button = host.querySelector<HTMLButtonElement>("button.plus-menu-trigger")!;
    const [first, second] = [...host.querySelectorAll<HTMLElement>(".plus-menu-list > li")];
    move(document.body, button);
    wait(PLUS_OPEN_DELAY);
    // from the "+" up to its choices, and from one to the next through the gap (the list itself)
    move(button, first!);
    move(first!, host.querySelector(".plus-menu-list")!);
    move(host.querySelector(".plus-menu-list")!, second!);
    wait(PLUS_CLOSE_DELAY * 3);
    expect(expanded()).toBe("true");
    // off the menu for a moment and back: still open
    move(second!, document.body);
    wait(PLUS_CLOSE_DELAY - 50);
    move(document.body, second!);
    wait(PLUS_CLOSE_DELAY * 3);
    expect(expanded()).toBe("true");
    // off the menu: it closes
    move(second!, document.body);
    wait(PLUS_CLOSE_DELAY);
    expect(expanded()).toBe("false");
  });

  it("does not open under a finger that only touches it, but a tap opens and closes it", () => {
    vi.useFakeTimers();
    draw(menu);
    const button = host.querySelector<HTMLButtonElement>("button.plus-menu-trigger")!;
    move(document.body, button, "touch");
    wait(PLUS_OPEN_DELAY * 3);
    expect(expanded()).toBe("false");
    act(() => button.click());
    expect(expanded()).toBe("true");
    move(button, document.body, "touch");
    wait(PLUS_CLOSE_DELAY * 3);
    expect(expanded()).toBe("true");
    act(() => button.click());
    expect(expanded()).toBe("false");
  });
});

describe("CardStack", () => {
  it("piles the newest few, the newest on top, and reads them out in order", () => {
    draw(<CardStack label="Latest backups" items={["a", "b", "c", "d"].map((k) => ({ key: k, content: k }))} />);
    const cards = [...host.querySelectorAll(".card-stack-item")];
    expect(cards.map((c) => [c.textContent, (c as HTMLElement).style.getPropertyValue("--depth")])).toEqual([
      ["a", "0"],
      ["b", "1"],
      ["c", "2"],
    ]);
    expect(host.querySelector(".card-stack")!.getAttribute("aria-label")).toBe("Latest backups");
  });
});

const wordsIn = () => host.querySelectorAll(".text-reveal-word").length;

describe("titles", () => {
  it("are plain text again once the last word is in", () => {
    draw(<TextReveal text="Your backups" />);
    const words = host.querySelectorAll(".text-reveal-word");
    // jsdom has no AnimationEvent, so React listens for the prefixed name there
    const ended = (word: Element) =>
      act(() => void word.dispatchEvent(new Event("webkitAnimationEnd", { bubbles: true })));
    ended(words[0]!);
    expect(wordsIn()).toBe(2);
    ended(words[1]!);
    expect(host.innerHTML).toBe("Your backups");
  });

  it("of a page come in on arrival, not when the page draws itself again", () => {
    draw(<PageTitle key="loading">Backups</PageTitle>);
    expect(wordsIn()).toBe(1);
    draw(<PageTitle key="loaded">Backups</PageTitle>);
    expect(wordsIn()).toBe(0);
    draw(<PageTitle key="other">Two words</PageTitle>);
    expect(wordsIn()).toBe(2);
    draw(<PageTitle key="other">Other two words</PageTitle>);
    expect(wordsIn()).toBe(3);
  });

  it("that are more than words are left as they are", () => {
    draw(
      <PageTitle>
        <b>acme-main</b>
      </PageTitle>,
    );
    expect(host.innerHTML).toBe("<b>acme-main</b>");
  });
});

describe("StepIn", () => {
  it("comes from the side the step lies on, and the first step is simply there", () => {
    const from = () => host.querySelector(".step-in")!.getAttribute("data-from");
    const at = (step: number) => (
      <StepIn step={step} order={step}>
        {step}
      </StepIn>
    );
    draw(at(0));
    expect(from()).toBe(null);
    draw(at(1));
    expect(from()).toBe("forward");
    draw(at(0));
    expect(from()).toBe("back");
  });
});
