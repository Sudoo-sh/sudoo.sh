import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { OdooshSsh as View, ProjectDetail } from "@/api/types";

vi.mock("@/i18n", () => ({ useT: (w: { en: unknown }) => w.en }));
const state = { view: undefined as View | undefined, manage: true };
vi.mock("@tanstack/react-query", () => ({ useQuery: () => ({ data: state.view, isPending: false }) }));
vi.mock("@/api/queries", () => ({ useCall: () => ({ mutate: () => {}, isPending: false }) }));
vi.mock("@/components/Shell", () => ({
  useCan: () => (right: string) => right !== "projects.manage" || state.manage,
}));
vi.mock("@/components/app/overlay", () => ({ useToast: () => () => {} }));

import { OdooshSsh, canPull } from "./OdooshSsh";

const view = (over: Partial<View> = {}): View => ({
  enabled: true,
  notice_accepted: false,
  public_key: null,
  panel_ip: null,
  commands: ["tar -czf - <filestore>"],
  branches: {},
  ...over,
});
const project = { id: "acme", branches_list: [{ name: "dev" }, { name: "main" }] } as unknown as ProjectDetail;
const render = () => renderToStaticMarkup(<OdooshSsh project={project} />);

describe("OdooshSsh", () => {
  it("renders nothing while the route is off", () => {
    state.view = view({ enabled: false });
    expect(render()).toBe("");
    state.view = undefined;
    expect(render()).toBe("");
  });

  it("asks for the notice first and lists the fixed commands", () => {
    state.view = view();
    const html = render();
    expect(html).toContain("Before you use it");
    expect(html).toContain("I understand");
    expect(html).toContain("tar -czf - &lt;filestore&gt;");
    expect(html).not.toContain("Make the key");
  });

  it("offers the key after the notice, then the branch addresses once there is a public key", () => {
    state.view = view({ notice_accepted: true });
    expect(render()).toContain("Make the key");
    state.view = view({
      notice_accepted: true,
      public_key: "ssh-ed25519 AAAA acme",
      panel_ip: "203.0.113.5",
      branches: { dev: { address: "1@acme.example", fingerprint: null, tested: null } },
    });
    const html = render();
    expect(html).toContain("ssh-ed25519 AAAA acme");
    expect(html).toContain("203.0.113.5");
    expect(html).toContain("odoosh-ssh-branches");
    expect(html).toContain("Test connection");
    expect(html).toContain("Not tested yet");
  });

  it("hides the buttons that change anything for a role without projects.manage", () => {
    state.manage = false;
    state.view = view();
    expect(render()).not.toContain("I understand");
    state.manage = true;
  });

  it("canPull needs the notice, a key and an address for that branch", () => {
    const ready = view({
      notice_accepted: true,
      public_key: "k",
      branches: { dev: { address: "a", fingerprint: null, tested: null } },
    });
    expect(canPull(ready, "dev")).toBe(true);
    expect(canPull(ready, "main")).toBe(false);
    expect(canPull(view({ ...ready, notice_accepted: false }), "dev")).toBe(false);
    expect(canPull(undefined, "dev")).toBe(false);
  });
});
