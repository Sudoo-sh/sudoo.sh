import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { BuildFixOffer } from "@/api/types";

const lang = { current: "en" as "en" | "ar" };
vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/build-fix")).default;
  return { useT: () => words[lang.current], words: () => words[lang.current], getLocale: () => lang.current };
});
vi.mock("./Session", () => ({ useCan: () => () => true }));
vi.mock("@/api/queries", () => ({ useCall: () => ({ mutate: () => {}, isPending: false }) }));
vi.mock("@/api/client", () => ({ api: {}, errorText: (e: unknown) => String(e) }));

import { BuildFixView, diffLineClass, permissionNames } from "./BuildFix";

const offer: BuildFixOffer = {
  fix: {
    id: "python_requirement",
    title: "server title",
    explanation: "server explanation",
    captured: { package: "PyYAML", module: "yaml" },
    files: [
      {
        path: "requirements.txt",
        before: "requests\n",
        after: "requests\nPyYAML\n",
        diff: "--- a/requirements.txt\n+++ b/requirements.txt\n@@ -1 +1,2 @@\n requests\n+PyYAML\n",
      },
    ],
    patch: "--- a/requirements.txt\n",
  },
  reason: null,
  pull_requests: { enabled: false, allowed: false, missing: [] },
  pull: null,
};

const render = (found: BuildFixOffer, mayOpen = true) =>
  renderToStaticMarkup(<BuildFixView offer={found} mayOpen={mayOpen} onOpen={() => {}} opening={false} />);

beforeEach(() => {
  lang.current = "en";
});

describe("BuildFix", () => {
  it("shows the change in the reader's language, with the diff and the patch to copy", () => {
    const html = render(offer);
    expect(html).toContain("Add the Python library to requirements.txt");
    expect(html).not.toContain("server title");
    expect(html).toContain('class="fix-add">+PyYAML');
    expect(html).toContain("Copy the patch");
    expect(html).toContain("git apply");
    expect(html).not.toContain("Open a pull request");
    lang.current = "ar";
    expect(render(offer)).toContain("إضافة مكتبة Python");
  });

  it("offers the pull request only when it is on, allowed and the person may", () => {
    const open = { ...offer, pull_requests: { enabled: true, allowed: true, missing: [] } };
    expect(render(open)).toContain("Open a pull request with this fix");
    expect(render(open, false)).not.toContain("Open a pull request with this fix");
    const lacking = {
      ...offer,
      pull_requests: { enabled: true, allowed: false, missing: ["contents", "pull_requests"] },
    };
    const html = render(lacking);
    expect(html).not.toContain("Open a pull request with this fix");
    expect(html).toContain("Contents: write and Pull requests: write");
  });

  it("links the pull request once it is open", () => {
    const html = render({
      ...offer,
      pull: { number: 12, url: "https://github.com/a/b/pull/12", branch: "sudoo/fix-1" },
    });
    expect(html).toContain("Pull request #12");
    expect(html).toContain('href="https://github.com/a/b/pull/12"');
    expect(html).not.toContain("Open a pull request with this fix");
  });

  it("shows nothing without a fix", () => {
    expect(render({ ...offer, fix: null, reason: "none" })).toBe("");
  });

  it("colours the lines of a diff", () => {
    expect(diffLineClass("+++ b/x")).toBe("fix-file");
    expect(diffLineClass("--- a/x")).toBe("fix-file");
    expect(diffLineClass("+added")).toBe("fix-add");
    expect(diffLineClass("-removed")).toBe("fix-del");
    expect(diffLineClass("@@ -1 +1 @@")).toBe("fix-hunk");
    expect(diffLineClass(" kept")).toBeUndefined();
    expect(permissionNames(["contents"], "and")).toBe("Contents: write");
    expect(permissionNames(["contents", "pull_requests", "workflows"], "and")).toBe(
      "Contents: write, Pull requests: write and Workflows: write",
    );
    expect(permissionNames([], "and")).toBe("");
  });
});
