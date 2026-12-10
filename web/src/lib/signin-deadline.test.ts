import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { isTooLong, startDeadline } from "./signin-deadline";

describe("the second step's deadline", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("ends the screen when the seconds the panel gave are over, not before", () => {
    const end = vi.fn();
    startDeadline(300, end);
    vi.advanceTimersByTime(299_000);
    expect(end).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1_000);
    expect(end).toHaveBeenCalledTimes(1);
  });

  it("follows the panel's setting, not a fixed number", () => {
    const end = vi.fn();
    startDeadline(60, end);
    vi.advanceTimersByTime(60_000);
    expect(end).toHaveBeenCalledTimes(1);
  });

  it("does nothing once cancelled (leaving the page, or signing in)", () => {
    const end = vi.fn();
    const cancel = startDeadline(300, end);
    vi.advanceTimersByTime(100_000);
    cancel();
    vi.advanceTimersByTime(400_000);
    expect(end).not.toHaveBeenCalled();
  });

  it("counts nothing for an answer without the seconds (an older panel)", () => {
    const end = vi.fn();
    startDeadline(undefined, end)();
    vi.advanceTimersByTime(10_000_000);
    expect(end).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("knows the server's 'took too long' refusal and no other 401", () => {
    expect(isTooLong(401, "Signing in took too long. Enter your user name and password again.")).toBe(true);
    expect(isTooLong(401, "The code is not correct, or it has expired.")).toBe(false);
    expect(isTooLong(429, "took too long")).toBe(false);
  });
});
