import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/i18n", () => ({
  useT: (d: { en: unknown }) => d.en,
  words: (d: { en: unknown }) => d.en,
  intlTag: () => "en",
  getLocale: () => "en",
}));

import { Loading, MarkSpinner } from "@/components/app/basics";

describe("Loading", () => {
  it("shows one mark as the region's status, in the space the content will fill", () => {
    const html = renderToStaticMarkup(<Loading height={240} label="Loading builds" />);
    expect(html.match(/role="status"/g)).toHaveLength(1);
    expect(html).toContain('aria-label="Loading builds"');
    expect(html).toContain('class="spinner"');
    expect(html).toContain("min-height:240px");
  });

  it("says Loading when no label is given", () => {
    expect(renderToStaticMarkup(<Loading />)).toContain('aria-label="Loading"');
  });

  it("keeps the small mark in a badge or a button out of what is read", () => {
    const html = renderToStaticMarkup(<MarkSpinner />);
    expect(html).toContain('aria-hidden="true"');
    expect(html).not.toContain('role="status"');
  });
});
