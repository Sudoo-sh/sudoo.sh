// @vitest-environment jsdom
// A secret to copy is dots until the person asks to see it.

import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.mock("@/i18n", async (original) => ({
  ...(await original<typeof import("@/i18n")>()),
  useT: (dictionary: { en: unknown }) => dictionary.en,
}));
import { CopyField } from "./basics";

const copied: string[] = [];
let allowed = true;
const press = (name: string) => act(async () => void fireEvent.click(screen.getByRole("button", { name })));
const text = () => document.body.textContent;
beforeEach(() => {
  copied.length = 0;
  allowed = true;
  const writeText = async (value: string) => {
    if (!allowed) throw new Error("not allowed");
    copied.push(value);
  };
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
});
afterEach(cleanup);

it("hides a secret, copies it while hidden, and shows and hides it", async () => {
  render(<CopyField value="made-up" secret />);
  expect(text()).toContain("Hidden");
  await press("Copy");
  expect(copied).toEqual(["made-up"]);
  expect(text()).not.toContain("made-up");
  await press("Show the value");
  expect(text()).toContain("made-up");
  await press("Hide the value");
  expect(text()).not.toContain("made-up");
});

it("hides it again when it comes back, and a new value too", async () => {
  const { rerender } = render(<CopyField value="first" secret />);
  await press("Show the value");
  rerender(<CopyField value="second" secret />);
  expect(text()).not.toContain("second");
  rerender(<p />);
  rerender(<CopyField value="first" secret />);
  expect(text()).not.toContain("first");
});

it("shows it when the browser does not let the page copy", async () => {
  allowed = false;
  render(<CopyField value="made-up" secret />);
  await press("Copy");
  expect(text()).toContain("made-up");
});

it("shows what is no secret", () => {
  render(<CopyField value="https://example.com" />);
  expect(text()).toContain("https://example.com");
  expect(screen.queryByRole("button", { name: "Show the value" })).toBeNull();
});
