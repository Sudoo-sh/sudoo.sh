// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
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

  it("offers what gets it out, to who may, and says what each does", () => {
    const found = { ...base, state: "stuck" as const, ways: ["end_program", "start_clean", "new"] };
    const onWay = vi.fn();
    render(<NotAnswering found={found} onWay={onWay} />);
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "End that program",
      "Stop the installation",
    ]);
    fireEvent.click(screen.getByText("Stop the installation"));
    expect(onWay.mock.calls[0]![0]).toBe("start_clean");
    expect(onWay.mock.calls[0]![1].text).toMatch(/not finished/);
    cleanup();
    render(<NotAnswering found={{ ...found, progress: null }} onWay={onWay} />);
    expect(screen.getByText("Stop it and start it again")).toBeTruthy();
    cleanup();
    render(<NotAnswering found={found} />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows nothing while it only starts", () => {
    const { container } = render(<NotAnswering found={{ ...base, state: "looking", progress: null }} />);
    expect(container.innerHTML).toBe("");
  });
});
