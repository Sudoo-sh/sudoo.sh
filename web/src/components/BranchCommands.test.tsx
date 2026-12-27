// @vitest-environment jsdom
// The tabs of a branch's commands on a narrow screen: they do not scroll, the ones that do not fit are under More. jsdom
// lays nothing out, so a small fake layout stands in (every tab as wide as the others).

import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectBranch, ProjectDetail } from "@/api/types";
import { BranchCommands } from "./BranchCommands";

vi.mock("@/pages/Instance", () => ({ SubmoduleDialog: () => null, useRun: () => ({ mutate: () => undefined }) }));

const fake = { control: 600, more: 80, tab: 100 };

beforeEach(() => {
  sessionStorage.clear();
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return { width: this.hasAttribute("data-tab-link") ? fake.tab : 0 } as DOMRect;
  });
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(function (this: HTMLElement) {
    if (this.classList.contains("bc")) return fake.control;
    if (!this.classList.contains("bc-tabs-row")) return 0;
    return fake.control - 4 - (document.querySelector(".bc-more") ? fake.more : 0);
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  fake.control = 600;
});

const branch = { name: "dev", stage: "development", on_github: true } as ProjectBranch;
const project = { repository: { url: "https://github.com/acme/shop" }, branches_list: [branch] } as ProjectDetail;

// without an instance there are Clone, Fork, Merge, Submodule and Delete
const draw = () =>
  render(
    <BranchCommands
      project={project}
      branch={branch}
      instance={undefined}
      can={() => false}
      shellLink={null}
      onDialog={() => undefined}
      onJob={() => undefined}
    />,
  );
const texts = (selector: string) => [...document.querySelectorAll(selector)].map((el) => el.textContent!.trim());
const inSight = () => texts("[role=tab]:not([data-out])");
const openMore = () => act(() => void fireEvent.keyDown(document.querySelector(".menu-anchor")!, { key: "Enter" }));

describe("a branch's commands", () => {
  it("are all in the row, without More, when they fit", () => {
    draw();
    expect(inSight()).toEqual(["Clone", "Fork", "Merge", "Submodule", "Delete"]);
    expect(document.querySelector(".bc-more")).toBeNull();
  });

  it("that do not fit are under More; one chosen there takes the last place in the row", () => {
    fake.control = 390;
    draw();
    expect(inSight()).toEqual(["Clone", "Fork", "Merge"]);
    openMore();
    expect(texts("[role=menuitem]")).toEqual(["Submodule", "Delete"]);
    act(() => void fireEvent.click(document.querySelectorAll("[role=menuitem]")[1]!));
    expect(inSight()).toEqual(["Clone", "Fork", "Delete"]);
    expect(texts(".bc-field code")).toEqual(["git push origin --delete dev"]);
  });

  it("are reached with the arrow keys too, also the ones under More", () => {
    fake.control = 390;
    draw();
    act(() => void fireEvent.keyDown(document.querySelector("[role=tablist]")!, { key: "End" }));
    expect(inSight()).toEqual(["Clone", "Fork", "Delete"]);
    expect(document.activeElement?.textContent).toBe("Delete");
  });
});
