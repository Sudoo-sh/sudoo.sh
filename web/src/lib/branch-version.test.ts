import { expect, it } from "vitest";
import { versionOfBranch } from "./branch-version.ts";

const offered = ["16.0", "17.0", "18.0", "19.0", "20.0"];

it.each([
  ["19.0", "19.0"],
  ["19.0-fix-taxes", "19.0"],
  ["staging/18.0_sales", "18.0"],
  ["main", undefined],
  ["", undefined],
  ["15.0", undefined],
  ["saas-19.10", undefined],
  ["release-2.19.0", undefined],
  ["migrate-19.0-to-20.0", undefined],
])("the branch %s stands for %s", (branch, version) => {
  expect(versionOfBranch(branch, offered)).toBe(version);
});
