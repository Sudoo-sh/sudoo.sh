import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { ProjectBanner } from "./ProjectArt";

const uploaded = { name: "Odoo Demos", images: { icon: null, banner: "/pictures/demos-banner.png" } };
const drawn = { name: "Odoo Demos", images: { icon: null, banner: null } };

describe("the project page's banner", () => {
  it("shows an uploaded banner whole, over a blurred copy of itself that fills the sides", () => {
    const html = renderToStaticMarkup(<ProjectBanner project={uploaded as never} whole />);
    expect(html).toMatch(/^<span class="pa-banner-frame">/);
    expect(html).toContain('class="pa-banner-backdrop" src="/pictures/demos-banner.png"');
    expect(html).toContain('class="pa-banner" data-fit="whole" src="/pictures/demos-banner.png"');
  });

  it("keeps the plain cropped banner on the cards, and the drawn banner when there is no upload", () => {
    const card = renderToStaticMarkup(<ProjectBanner project={uploaded as never} />);
    expect(card).not.toContain("pa-banner-frame");
    expect(card).not.toContain("data-fit");
    const art = renderToStaticMarkup(<ProjectBanner project={drawn as never} whole />);
    expect(art).toContain('class="pa-banner pa-drawn"');
  });

  it("uses the project page with the whole banner", () => {
    const page = readFileSync(new URL("../pages/Projects.tsx", import.meta.url), "utf8");
    expect(page).toMatch(/className="project-cover"[^]*?<ProjectBanner project=\{project\} whole \/>/);
  });

  it("frames the cover at the banner's 4:1 shape (1600x400), capped in height, and never crops the picture", () => {
    const css = readFileSync(new URL("../styles/_project-list.scss", import.meta.url), "utf8");
    const cover = css.slice(css.indexOf(".project-cover {"), css.indexOf(".pictures-row {"));
    expect(cover).toContain("aspect-ratio: 4 / 1;");
    expect(cover).toContain("max-height: 260px;");
    expect(cover).not.toMatch(/\n\s+height: \d+px;/);
    expect(cover).toMatch(/\.pa-banner\[data-fit="whole"\] \{\s*position: relative;\s*object-fit: contain;/);
  });
});
