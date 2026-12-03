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

  it("shows the project's logo beside its name on the project page, and no banner there", () => {
    const page = readFileSync(new URL("../pages/Projects.tsx", import.meta.url), "utf8");
    expect(page).toMatch(/className="project-title"[^]*?<ProjectIcon project=\{project\} size="lg" \/>/);
    expect(page).not.toContain("<ProjectBanner");
    expect(page).not.toContain("project-cover");
  });

  it("keeps the banner on the project cards", () => {
    const list = readFileSync(new URL("./ProjectList.tsx", import.meta.url), "utf8");
    expect(list).toContain("<ProjectBanner project={project} />");
  });
});
