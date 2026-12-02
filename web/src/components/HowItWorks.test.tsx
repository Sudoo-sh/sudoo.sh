import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

// the words read the chosen language from the page when they load: no page here
vi.mock("@/i18n", async () => {
  const auth = (await import("@/i18n/auth")).default;
  return { useT: () => auth.en, words: () => auth.en };
});
const media = { reduced: false, narrow: false };
vi.mock("@/lib/motion", () => ({ useReducedMotion: () => media.reduced }));
vi.mock("@/lib/media", () => ({ NARROW: "narrow", useMedia: () => media.narrow }));

import HowItWorks, { nextStep, STORY_STEPS } from "./HowItWorks";

const render = (company?: { name: string | null; logo_url: string | null }) =>
  renderToStaticMarkup(<HowItWorks company={company} />);

describe("HowItWorks, the sign-in page's story", () => {
  beforeEach(() => {
    media.reduced = false;
    media.narrow = false;
  });

  it("plays the four steps in turn, the first one shown first, each one a button that shows it", () => {
    const html = render();
    expect(html).toContain('data-motion="play"');
    expect(html).toContain('data-step="0"');
    expect(html.match(/<button/g)).toHaveLength(STORY_STEPS);
    expect(html).toContain('aria-current="step"');
    expect(html).toContain("Push to a branch");
    expect(html).toContain("Live after a backup");
    expect(html).toContain("story-timer");
    expect([0, 1, 2, 3].map(nextStep)).toEqual([1, 2, 3, 0]);
  });

  it("stands still with reduced motion: every step shown, nothing to press, no timer", () => {
    media.reduced = true;
    const html = render();
    expect(html).toContain('data-motion="static"');
    expect(html).toContain(`data-step="${STORY_STEPS - 1}"`);
    expect(html).not.toContain("<button");
    expect(html).not.toContain("story-timer");
    expect(html.match(/data-state="done"/g)).toHaveLength(STORY_STEPS);
  });

  it("stands still on a narrow screen too (a strip under the form)", () => {
    media.narrow = true;
    expect(render()).toContain('data-motion="static"');
  });

  it("keeps the ground still, and stops every animation of the story in the stylesheet with reduced motion", () => {
    const css = readFileSync(new URL("../styles/_story.scss", import.meta.url), "utf8");
    const ground = css.slice(
      css.indexOf(".auth-mesh {"),
      css.indexOf("// ---------------------------------------------------------------- the form's card"),
    );
    expect(ground).not.toContain("animation");
    const reduced = css.slice(css.indexOf("@media (prefers-reduced-motion: reduce)"));
    expect(reduced).toMatch(/animation: none !important;\s*transition: none !important;/);
    for (const part of [".auth-panel .auth-card", ".auth-story *"]) expect(reduced).toContain(part);
  });

  it("shows the company's own name and logo when the panel has them, else Sudoo.sh", () => {
    expect(render()).toContain("Sudoo.sh");
    const html = render({ name: "Plum Partners", logo_url: "/api/v1/company/logo?v=1" });
    expect(html).toContain("Plum Partners");
    expect(html).toContain('src="/api/v1/company/logo?v=1"');
    expect(html).toContain("Runs on Sudoo.sh");
  });

  it("draws nothing that reaches outside the page (no external pictures or scripts)", () => {
    expect(render()).not.toMatch(/https?:\/\//);
  });
});
