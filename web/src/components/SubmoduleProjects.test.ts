import { describe, expect, it, vi } from "vitest";

vi.mock("@/api/queries", () => ({ keys: {}, useProjects: () => ({}) }));
vi.mock("@/api/client", () => ({ api: {}, errorText: (e: unknown) => String(e) }));
vi.mock("@/i18n", () => ({ useT: () => ({}) }));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));

import { nextList } from "./SubmoduleProjects";

describe("projects allowed as submodules", () => {
  it("keeps the projects the reader cannot see when the picked ones are saved", () => {
    const current = [
      { id: "car-rent", hidden: false },
      { id: "secret", hidden: true },
    ];
    expect(nextList(current, ["shop"])).toEqual(["shop", "secret"]);
    expect(nextList(current, [])).toEqual(["secret"]);
    expect(nextList([], ["a", "a"])).toEqual(["a"]);
  });
});
