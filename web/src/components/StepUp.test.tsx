import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

const account = { factors: [] as { name: string; enrolled: boolean }[], hasPassword: true as boolean | undefined };

vi.mock("@/i18n", async () => {
  const credential = (await import("@/i18n/credential")).default;
  const common = (await import("@/i18n/common")).default;
  return {
    useT: (d: unknown) => (d === common ? common.en : credential.en),
    words: (d: unknown) => (d === common ? common.en : credential.en),
  };
});
vi.mock("@/api/queries", () => ({
  useAccount: () => ({ data: { second_factors: account.factors, has_password: account.hasPassword } }),
}));
vi.mock("@/api/client", () => {
  class ApiError extends Error {
    constructor(
      readonly status: number,
      readonly detail: string,
    ) {
      super(detail);
    }
  }
  return {
    ApiError,
    api: { post: vi.fn() },
    errorText: (e: unknown) => (e instanceof ApiError ? e.detail : String(e)),
  };
});
vi.mock("./app/overlay", () => ({
  Modal: ({ title, description, children }: { title: string; description: string; children: React.ReactNode }) => (
    <div role="dialog">
      <h2>{title}</h2>
      <p>{description}</p>
      {children}
    </div>
  ),
}));

import { ApiError } from "@/api/client";
import { StepUpDialog, failure } from "./StepUp";

describe("StepUpDialog", () => {
  it("says to set up an authenticator, and asks for nothing, when no factor is enrolled", () => {
    account.factors = [{ name: "totp", enrolled: false }];
    const html = renderToStaticMarkup(<StepUpDialog onClose={() => {}} onDone={() => {}} />);
    expect(html).toContain("Set up an authenticator to view instance passwords");
    expect(html).not.toContain('type="password"');
  });

  it("says the account has no password, and asks for nothing, even when a factor is enrolled", () => {
    account.factors = [{ name: "totp", enrolled: true }];
    account.hasPassword = false;
    const html = renderToStaticMarkup(<StepUpDialog onClose={() => {}} onDone={() => {}} />);
    account.hasPassword = true;
    expect(html).toContain("signs in without a password");
    expect(html).not.toContain('type="password"');
    expect(html).not.toContain("Confirm</button>");
  });

  it("asks for the password in a password field and a code with the one-time-code hint", () => {
    account.factors = [{ name: "totp", enrolled: true }];
    const html = renderToStaticMarkup(<StepUpDialog onClose={() => {}} onDone={() => {}} />);
    expect(html).toContain('type="password"');
    expect(html).toContain('autoComplete="current-password"');
    expect(html).toContain('autoComplete="one-time-code"');
    expect(html).not.toMatch(/<input[^>]*value="[^"]+"/); // nothing is pre-filled
  });

  it("puts a wrong password and a wrong code beside their own fields, in the dictionary's words", () => {
    const words = { wrong: "W", wrongPassword: "P", wrongCode: "C" };
    expect(failure(new ApiError(400, "The password is not correct."), words)).toEqual({ field: "password", text: "P" });
    expect(failure(new ApiError(400, "The code is not correct, or it has expired."), words)).toEqual({
      field: "code",
      text: "C",
    });
  });

  it("gives an unknown 400 the general line, and keeps the server's text for throttling and other answers", () => {
    const words = { wrong: "W", wrongPassword: "P", wrongCode: "C" };
    expect(failure(new ApiError(400, "something else"), words)).toEqual({ field: "form", text: "W" });
    expect(failure(new ApiError(429, "Too many wrong passwords. Try again in 15 minutes."), words)).toEqual({
      field: "form",
      text: "Too many wrong passwords. Try again in 15 minutes.",
    });
  });
});
