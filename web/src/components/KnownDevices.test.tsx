import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { KnownDevice } from "./KnownDevices";

vi.mock("@/i18n", () => ({ useT: (w: { en: unknown }) => w.en }));
const state = { data: undefined as { devices: KnownDevice[]; when?: string; limit?: number } | undefined };
vi.mock("@tanstack/react-query", () => ({
  useQuery: () => ({ data: state.data }),
  useQueryClient: () => ({ invalidateQueries: () => Promise.resolve() }),
}));
vi.mock("@/components/app/overlay", () => ({ useToast: () => () => {} }));

import { KnownDevices } from "./KnownDevices";

const device = (id: string, over: Partial<KnownDevice> = {}): KnownDevice => ({
  id,
  browser: "Firefox",
  system: "Linux",
  last_seen: 1_700_000_000,
  current: false,
  ...over,
});
const render = () => renderToStaticMarkup(<KnownDevices path="/account/devices" />);

describe("KnownDevices", () => {
  it("renders nothing until the list is there", () => {
    state.data = undefined;
    expect(render()).toBe("");
  });

  it("says when no device is remembered", () => {
    state.data = { devices: [] };
    const html = render();
    expect(html).toContain("No device is remembered yet.");
    expect(html).not.toContain("Forget all");
  });

  it("lists each device with Forget, marks this one and offers Forget all for more than one", () => {
    state.data = {
      devices: [device("a", { current: true }), device("b", { browser: "Chrome", system: "Windows" })],
      limit: 20,
    };
    const html = render();
    expect(html).toContain("Firefox · Linux");
    expect(html).toContain("Chrome · Windows");
    expect(html).toContain("This device");
    expect(html).toContain("Forget all");
    expect(html.match(/>Forget</g)).toHaveLength(2);
    expect(html).toContain("The last 20 devices are kept.");
  });

  it("explains that nothing changes when the panel e-mails at every sign-in", () => {
    state.data = { devices: [device("a")], when: "every" };
    expect(render()).toContain("at every sign-in");
  });
});
