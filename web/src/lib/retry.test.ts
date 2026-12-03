import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/client";
import { shouldRetry } from "./retry";

vi.mock("@/i18n", async () => {
  const common = (await import("@/i18n/common")).default;
  return { words: () => common.en, useT: () => common.en };
});

describe("trying a failed read again", () => {
  it("tries again when the connection dropped or the server failed, twice", () => {
    expect(shouldRetry(0, new ApiError(0, "offline"))).toBe(true);
    expect(shouldRetry(1, new ApiError(503, "busy"))).toBe(true);
    expect(shouldRetry(2, new ApiError(0, "offline"))).toBe(false);
  });
  it("does not try again when the answer was no", () => {
    expect(shouldRetry(0, new ApiError(403, "no"))).toBe(false);
    expect(shouldRetry(0, new ApiError(404, "gone"))).toBe(false);
  });
});
