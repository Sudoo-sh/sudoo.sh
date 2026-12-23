import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AppReleases, Instance } from "@/api/types";

const state = { data: undefined as AppReleases[] | undefined, error: null as unknown };
vi.mock("@tanstack/react-query", () => ({ useQuery: () => ({ data: state.data, error: state.error }) }));
vi.mock("@/i18n", () => ({ useT: (dict: { en: unknown }) => dict.en, getLocale: () => "en" }));
vi.mock("@/components/app/overlay", () => ({
  Modal: ({ children, footer }: { children: ReactNode; footer: ReactNode }) => (
    <div>
      {children}
      {footer}
    </div>
  ),
}));
vi.mock("@/components/app/select", () => ({
  SelectBox: ({ children, disabled }: { children: ReactNode; disabled?: boolean }) => (
    <select disabled={disabled}>{children}</select>
  ),
}));

import words from "@/i18n/instance";
import { ReleasesDialog } from "./ReleasesDialog";

const t = words.en.releases;
const draw = (stage = "development") =>
  renderToStaticMarkup(
    <ReleasesDialog instance={{ name: "books", stage } as Instance} onClose={() => {}} onRun={() => {}} />,
  ).replaceAll("&#x27;", "'");
const app = (more: Partial<AppReleases>): AppReleases => ({
  name: "erpnext",
  ref: "v16.64.0",
  releases: [],
  problem: null,
  ...more,
});

beforeEach(() => {
  state.data = undefined;
  state.error = null;
});

describe("Choose another release", () => {
  it("offers the newer releases of each app, and nothing to run before one is chosen", () => {
    state.data = [app({ name: "frappe", ref: "v16.66.0", releases: ["v16.68.0", "v16.67.1"] })];
    const drawn = draw();
    expect(drawn.match(/value="v[^"]+"/g)).toEqual(['value="v16.68.0"', 'value="v16.67.1"']);
    expect(drawn).toMatch(new RegExp(`<button[^>]*disabled=""[^>]*>.*${t.run}`));
    expect(drawn).toContain(t.noWayBack);
  });
  it("says that an app is at its newest release, or that its releases could not be read", () => {
    state.data = [app({})];
    expect(draw()).toContain(t.newest);
    state.data = [app({ problem: "It did not answer." })];
    expect(draw()).toContain(t.unread);
    expect(draw()).not.toContain(t.newest);
  });
  it("says so when every app follows a branch", () => {
    state.data = [];
    expect(draw()).toContain(t.none);
  });
  it("warns before the production instance is changed", () => {
    state.data = [app({})];
    expect(draw("production")).toContain(t.production);
    expect(draw("staging")).not.toContain(t.production);
  });
});
