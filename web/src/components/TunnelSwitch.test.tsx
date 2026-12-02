import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { TunnelSwitch as Switch } from "@/api/types";

vi.mock("@/i18n", async () => {
  const dict = (await import("@/i18n/tunnel-switch")).default;
  const common = (await import("@/i18n/common")).default;
  return { useT: (d: unknown) => (d === common ? common.en : dict.en) };
});
vi.mock("@/lib/format", () => ({ ago: () => "" }));
vi.mock("./Session", () => ({ useCan: () => () => true }));
const state = { data: undefined as Switch | undefined };
vi.mock("@tanstack/react-query", () => ({
  useQuery: () => ({ data: state.data, isPending: !state.data }),
  useQueryClient: () => ({ setQueryData: () => {}, invalidateQueries: async () => {} }),
}));

import { TunnelSwitch } from "./TunnelSwitch";

const base: Switch = {
  step: "idle",
  exposure: "tunnel",
  token_set: true,
  token_problem: null,
  domain: "sudoo.cloud",
  domain_ok: true,
  panel: { current_address: "https://a-b.trycloudflare.com", new_address: "https://panel.sudoo.cloud" },
  instances: [
    {
      name: "acme-main",
      current_address: "https://c-d.trycloudflare.com",
      new_address: "https://main-acme.sudoo.cloud",
    },
  ],
  old_connectors: ["sudoo-connector-panel", "sudoo-connector-acme-main"],
  connector_running: false,
  can_start: true,
  can_confirm: false,
  can_cancel: false,
};
const html = (value: Partial<Switch>) => {
  state.data = { ...base, ...value };
  return renderToStaticMarkup(<TunnelSwitch />);
};

describe("TunnelSwitch", () => {
  beforeEach(() => {
    state.data = undefined;
  });

  it("shows the old and the new address side by side and only Start before the switch", () => {
    const out = html({});
    expect(out).toContain("c-d.trycloudflare.com");
    expect(out).toContain("main-acme.sudoo.cloud");
    expect(out).toContain("2 old connectors stay until you confirm.");
    expect(out).toContain(">Start<");
    expect(out).not.toContain("Confirm and remove");
  });

  it("offers Confirm and Cancel once the new connector runs", () => {
    const out = html({
      step: "started",
      can_start: false,
      can_confirm: true,
      can_cancel: true,
      connector_running: true,
    });
    expect(out).toContain("Confirm and remove the old connectors");
    expect(out).toContain("Cancel and keep the old ones");
    expect(out).not.toContain(">Start<");
  });

  it("asks for the token before Start and never shows one", () => {
    const out = html({ token_set: false, token_problem: "No tunnel token is set yet.", can_start: false });
    expect(out).toContain("Save the tunnel token first.");
    expect(out).toContain("disabled");
  });

  it("shows nothing on a server that is not on the quick tunnel", () => {
    expect(html({ exposure: "direct" })).toBe("");
  });
});
