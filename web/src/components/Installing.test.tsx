// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Installing } from "./Installing";

afterEach(cleanup);

it("says what is installed, and stops it for who may", () => {
  const onStop = vi.fn();
  const modules = ["sale_management", "stock"];
  render(<Installing found={{ modules, stopping: false, backup: true }} onStop={onStop} />);
  expect(screen.getByText("Installing sale_management, stock.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Stop the installation" }));
  expect(onStop).toHaveBeenCalledOnce();
  cleanup();
  render(<Installing found={{ modules, stopping: true, backup: true }} onStop={onStop} />);
  expect(screen.getByText(/being stopped/)).toBeTruthy();
  expect(screen.queryByRole("button")).toBeNull();
  cleanup();
  render(<Installing found={{ modules, stopping: false, backup: true }} />);
  expect(screen.queryByRole("button")).toBeNull();
  cleanup();
  render(<Installing found={{ modules, stopping: false, backup: false }} />);
  expect(screen.queryByText(/goes back to how it was/)).toBeNull();
  expect(screen.getByText(/No backup was taken/)).toBeTruthy();
});
