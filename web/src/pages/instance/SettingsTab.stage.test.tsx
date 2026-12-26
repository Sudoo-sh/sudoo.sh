// @vitest-environment jsdom
// The stage on an instance's Settings tab: only for those who may manage its project, as moving its branch is.

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const allowed = vi.hoisted(() => ({ current: [] as string[] }));
vi.mock("./permissions", () => ({ useCanIn: () => (permission: string) => allowed.current.includes(permission) }));
vi.mock("@/components/ResourcesCard", () => ({ ResourcesCard: () => null, RightSizeNote: () => null }));
vi.mock("@/components/AccessRules", () => ({ AccessRulesCard: () => null }));
vi.mock("@/components/ProductionMail", () => ({ ProductionMailCard: () => null }));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => undefined }));
vi.mock("@/components/app/select", () => ({
  SelectBox: ({ value, disabled }: { value: unknown; disabled?: boolean }) => (
    <button disabled={disabled}>{`choice ${String(value)}`}</button>
  ),
}));

import { type Instance } from "@/api/types";
import { setLocale } from "@/i18n";
import { SettingsTab } from "./SettingsTab";

const instance = {
  name: "shop",
  stage: "staging",
  settings: { auto_update: false, auto_upgrade: false, auto_pause: false, delete_after_days: 30 },
} as unknown as Instance;

const show = (...permissions: string[]) => {
  allowed.current = permissions;
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SettingsTab instance={instance} plain={false} />
    </QueryClientProvider>,
  );
  return screen.getByRole("button", { name: "choice staging" }) as HTMLButtonElement;
};

describe("the stage of an instance", () => {
  beforeEach(() => setLocale("en", false));
  afterEach(cleanup);

  it("can be changed by those who may manage the project", () => {
    expect(show("instances.operate", "projects.manage").disabled).toBe(false);
    expect(screen.queryByText(/cannot change the stage/)).toBeNull();
  });

  it("is shown with the reason to everybody else", () => {
    expect(show("instances.operate").disabled).toBe(true);
    expect(screen.getByText(/cannot change the stage/)).toBeTruthy();
  });

  it("says so in Arabic too", () => {
    setLocale("ar", false);
    show("instances.operate");
    expect(screen.getByText(/تغيير مرحلة هذه البيئة/)).toBeTruthy();
  });
});
