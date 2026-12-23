// @vitest-environment jsdom
// Asking while a person does something on GitHub: one question at a time, not while the page is hidden, not for ever.

import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useWaiting } from "./waiting";

let hidden = false;
const see = (now: boolean) =>
  act(async () => {
    hidden = !now;
    document.dispatchEvent(new Event("visibilitychange"));
  });
const pass = (seconds: number) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));

beforeEach(() => {
  vi.useFakeTimers();
  hidden = false;
  Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("asks every few seconds and stops after its time; Check now starts it again", async () => {
  const ask = vi.fn(async () => undefined);
  const { result } = renderHook(() => useWaiting(true, ask, 5, 1));
  await pass(5);
  expect(ask).toHaveBeenCalledTimes(1);
  await pass(300);
  expect(ask).toHaveBeenCalledTimes(12);
  expect(result.current.stopped).toBe(true);
  await act(async () => result.current.checkNow());
  expect(ask).toHaveBeenCalledTimes(13);
  expect(result.current.stopped).toBe(false);
  await pass(5);
  expect(ask).toHaveBeenCalledTimes(14);
});

it("never asks while the page is hidden, and at once when it is seen again", async () => {
  const ask = vi.fn(async () => undefined);
  renderHook(() => useWaiting(true, ask, 5, 15));
  await see(false);
  await pass(120);
  expect(ask).not.toHaveBeenCalled();
  await see(true);
  expect(ask).toHaveBeenCalledTimes(1);
});

it("waits for an answer before the next question, and goes on after a failure", async () => {
  let answer: (() => void) | undefined;
  const ask = vi.fn(() => new Promise<void>((_, fail) => (answer = () => fail(new Error("no")))));
  renderHook(() => useWaiting(true, ask, 5, 15));
  await pass(60);
  expect(ask).toHaveBeenCalledTimes(1);
  await act(async () => answer?.());
  await pass(5);
  expect(ask).toHaveBeenCalledTimes(2);
});

it("asks nothing by itself with 0 seconds, when it is not needed, or after the page is closed", async () => {
  const ask = vi.fn(async () => undefined);
  const { result } = renderHook(() => useWaiting(true, ask, 0, 15));
  renderHook(() => useWaiting(false, ask, 5, 15));
  renderHook(() => useWaiting(true, ask, 5, 15)).unmount();
  await pass(120);
  expect(ask).not.toHaveBeenCalled();
  await act(async () => result.current.checkNow());
  expect(ask).toHaveBeenCalledTimes(1);
});
