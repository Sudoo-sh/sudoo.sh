// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Instance } from "@/api/types";
import { NotAnswering } from "./NotAnswering";

const base: NonNullable<Instance["not_answering"]> = {
  state: "working",
  since: new Date().toISOString(),
  moved_at: new Date().toISOString(),
  progress: { module: "accountant", number: 147, of: 199, since: new Date().toISOString() },
  cause: null,
};

afterEach(cleanup);

describe("an instance that runs and answers nobody", () => {
  it("says which module it installs, and to let it finish", () => {
    render(<NotAnswering found={base} />);
    expect(screen.getByText("Installing modules.")).toBeTruthy();
    expect(screen.getByText(/147 of 199/)).toBeTruthy();
    expect(screen.getByText(/let it finish/)).toBeTruthy();
  });

  it("says that it is stuck, why, and where", () => {
    const cause = { kind: "print", module: "accountant", file: "models/move.py", line: 12 };
    render(<NotAnswering found={{ ...base, state: "stuck", cause }} />);
    expect(screen.getByText("It is stuck: nothing moves in it.")).toBeTruthy();
    expect(screen.getByText(/does not get printed/)).toBeTruthy();
    expect(screen.getByText("accountant/models/move.py:12")).toBeTruthy();
    expect(screen.queryByText(/let it finish/)).toBeNull();
  });

  it("has words for a reason it does not know", () => {
    render(<NotAnswering found={{ ...base, state: "stuck", progress: null, cause: { kind: "new" } }} />);
    expect(screen.getByText(/could not be found/)).toBeTruthy();
  });

  it("shows nothing while it only starts", () => {
    const { container } = render(<NotAnswering found={{ ...base, state: "looking", progress: null }} />);
    expect(container.innerHTML).toBe("");
  });
});
