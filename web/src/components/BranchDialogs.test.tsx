// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ProjectBranch, ProjectDetail, ProjectMeta } from "@/api/types";
import { StageDialog } from "./BranchDialogs";

vi.mock("@/components/Toast", async (original) => ({ ...(await original<object>()), useToast: () => () => {} }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("moving a branch to another stage", () => {
  it.each([
    ["feature/x", "/api/v1/projects/shop/branches/feature/x/stage"],
    ["fix#12", "/api/v1/projects/shop/branches/fix%2312/stage"],
    ["a/%2e%2e/b", "/api/v1/projects/shop/branches/a/%252e%252e/b/stage"],
  ])("asks for the stage of %s", async (name, path) => {
    const fetch = vi.fn(async (_url: string, _init: RequestInit) => Response.json({ data: {} }));
    vi.stubGlobal("fetch", fetch);
    render(
      <MemoryRouter>
        <QueryClientProvider client={new QueryClient()}>
          <StageDialog
            project={{ id: "shop", branches_list: [] } as unknown as ProjectDetail}
            meta={{} as ProjectMeta}
            branch={{ name, stage: "development", instances: [] } as unknown as ProjectBranch}
            stage="staging"
            onClose={() => {}}
          />
        </QueryClientProvider>
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Change stage" }));
    await vi.waitFor(() => expect(fetch).toHaveBeenCalled());
    const [url, init] = fetch.mock.calls.at(-1)!;
    expect(init.method).toBe("PUT");
    expect(new URL(url, "https://panel.test").pathname).toBe(path);
  });
});
