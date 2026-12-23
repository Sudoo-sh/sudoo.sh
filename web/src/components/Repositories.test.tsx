// "Repositories" on the Code access page: what each repository's line says, and its one next step.

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { PushRepository } from "@/api/types";

vi.mock("@/i18n", () => ({ useT: (words: { en: unknown }) => words.en }));
vi.mock("@/lib/format", () => ({ ago: () => "5 minutes ago" }));
vi.mock("@/components/app/overlay", () => ({
  Modal: () => null,
  Menu: ({ trigger, children }: { trigger: () => unknown; children: (close: () => void) => unknown }) => (
    <div>
      {trigger() as never}
      {children(() => {}) as never}
    </div>
  ),
  MenuItem: ({ children }: { children: unknown }) => <div>{children as never}</div>,
  MenuSeparator: () => <hr />,
  useToast: () => () => {},
}));
vi.mock("@/components/ConnectRepository", () => ({ ConnectRepository: () => null }));
vi.mock("@/components/app/confirm", () => ({ useConfirm: () => [async () => false, null] }));
const state = { repositories: [] as PushRepository[], addressMayChange: false };
const keys = [
  {
    repo: "acme/shop",
    spelling: "Acme/Shop",
    public_key: "ssh-ed25519 A",
    created: 1,
    github_url: "https://github.com/acme/shop/settings/keys/new",
  },
];
vi.mock("@/api/queries", () => ({
  useCall: () => ({ mutate: () => {}, isPending: false }),
  usePushMessages: () => ({ data: state, isPending: false }),
  useDeployKeys: () => ({ data: state.repositories[0]?.connected_by === "deploy-key" ? keys : [] }),
}));

import { Repositories } from "./Repositories";

const entry = (more: Partial<PushRepository>): PushRepository => ({
  repo: "acme/shop",
  name: "Acme/Shop",
  set_up: true,
  address: "https://panel.example.com/hooks/push/1",
  address_changed: false,
  state: "waiting",
  via: null,
  last_push: null,
  last_refused: null,
  missed: null,
  setup: null,
  connected_by: "deploy-key",
  app_tells: false,
  check_minutes: 2,
  page_url: "https://github.com/acme/shop/settings/hooks",
  status: "connected",
  problem: null,
  ...more,
});
const shown = (more: Partial<PushRepository>, addressMayChange = false) => {
  Object.assign(state, { repositories: [entry(more)], addressMayChange });
  return renderToStaticMarkup(<Repositories opened={null} onOpen={() => {}} />);
};

describe("Repositories", () => {
  it("offers to connect one that is not", () => {
    const html = shown({ set_up: false, state: "off", address: null, connected_by: "public", status: "unfinished" });
    expect(html).toContain("Not connected");
    expect(html).toContain("Connect it");
    expect(html).not.toContain("New secret");
  });

  it("keeps a clear Finish setup until it is done or stopped", () => {
    const html = shown({ setup: "key", status: "unfinished" });
    expect(html).toContain("Not finished");
    expect(html).toContain("Finish setup");
    expect(html).toContain("Stop this setup");
    expect(shown({ state: "ready" })).not.toContain("Finish setup");
  });

  it("with GitHub needs nothing more, and shows nothing of a deploy key", () => {
    const html = shown({ set_up: false, state: "off", address: null, connected_by: "github-app", app_tells: true });
    expect(html).toContain("Connected with GitHub");
    expect(html).toContain("pushes arrive at once");
    expect(html).toContain("Change how it&#x27;s connected");
    expect(html).not.toMatch(/Get pushes at once|Copy the key|New secret|Deploy keys on GitHub/);
  });

  it("with a deploy key has its key and webhook in the menu", () => {
    const html = shown({});
    expect(html).toContain("Connected with a deploy key");
    expect(html).toContain(">Connected<");
    expect(html).toContain("No push received yet");
    expect(html).toContain('href="https://github.com/acme/shop/settings/hooks"');
    expect(html).toContain('href="https://github.com/acme/shop/settings/keys"');
    expect(html).toContain("New secret");
    expect(shown({ set_up: false, state: "off" })).toContain("Get pushes at once");
  });

  it("says when the last push came, through what, and how often the repository is checked", () => {
    const html = shown({ state: "working", via: "app", last_push: { at: 10, branch: "main" }, check_minutes: 30 });
    expect(html).toContain(">Connected<");
    expect(html).toContain("Last push received 5 minutes ago");
    expect(html).toContain("through the GitHub App");
    expect(html).toContain("Checked every 30 min");
  });

  it("says that messages fail, and why", () => {
    const html = shown({
      state: "failing",
      status: "attention",
      problem: "refused",
      last_refused: { at: 20, reason: "signature" },
    });
    expect(html).toContain("Needs attention");
    expect(html).toContain("its signature did not match");
  });

  it("says that a push was missed, and that the address changed or may change", () => {
    const html = shown(
      {
        state: "missed",
        status: "attention",
        problem: "missed",
        missed: { at: 5, branch: "main" },
        address_changed: true,
      },
      true,
    );
    expect(html).toContain("Needs attention");
    expect(html).toContain("that no message announced");
    expect(html).toContain("address has changed since");
    expect(html).toContain("when its tunnel restarts");
  });

  it("gives each status its own icon beside its word", () => {
    for (const [status, icon] of [
      ["connected", "circle-check"],
      ["unfinished", "circle-dashed"],
      ["attention", "triangle-alert"],
    ] as const)
      expect(shown({ status, state: "ready" })).toMatch(new RegExp(`lucide-${icon}[^>]*data-status="${status}"`));
  });

  it("is connected when the code can be read, and offers pushes at once", () => {
    const html = shown({ set_up: false, state: "off", address: null });
    expect(html).toContain(">Connected<");
    expect(html).toContain("Get pushes at once");
    const open = shown({ set_up: false, state: "off", address: null, connected_by: "public" });
    expect(open).toContain("Public repository");
    expect(open).not.toContain("Not connected");
  });

  it("is connected too when the second step waits", () => {
    const html = shown({ setup: "messages" });
    expect(html).toContain(">Connected<");
    expect(html).toContain("Get pushes at once");
    expect(html).not.toContain("Finish setup");
  });

  it("says when GitHub refuses the code, and offers to connect it again", () => {
    const html = shown({ status: "attention", problem: "unread" });
    expect(html).toContain("GitHub no longer lets the panel read the code");
    expect(html).toContain("Connect again");
  });

  it("shows the key nowhere", () => {
    expect(shown({})).not.toContain("ssh-ed25519");
  });
});
