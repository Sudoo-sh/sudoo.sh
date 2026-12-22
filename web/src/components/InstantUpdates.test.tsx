// "Instant updates" on the GitHub access page: what each repository's line says, and its buttons.

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { PushRepository } from "@/api/types";

vi.mock("@/i18n", () => ({ useT: (words: { en: unknown }) => words.en }));
vi.mock("@/lib/format", () => ({ ago: () => "5 minutes ago" }));
vi.mock("@/components/app/overlay", () => ({ Modal: () => null, useToast: () => () => {} }));
vi.mock("@/components/app/confirm", () => ({ useConfirm: () => [async () => false, null] }));
const state = { repositories: [] as PushRepository[], addressMayChange: false };
vi.mock("@/api/queries", () => ({
  useCall: () => ({ mutate: () => {}, isPending: false }),
  usePushMessages: () => ({ data: state, isPending: false }),
}));

import words from "@/i18n/instant-updates";
import { InstantUpdates } from "./InstantUpdates";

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
  check_minutes: 2,
  page_url: "https://github.com/acme/shop/settings/hooks",
  ...more,
});
const shown = (more: Partial<PushRepository>, addressMayChange = false) => {
  Object.assign(state, { repositories: [entry(more)], addressMayChange });
  return renderToStaticMarkup(<InstantUpdates />);
};

describe("InstantUpdates", () => {
  it("offers to set up a repository that is not", () => {
    const html = shown({ set_up: false, state: "off", address: null });
    expect(html).toContain("Acme/Shop");
    expect(html).toContain("Set up");
    expect(html).not.toContain("New secret");
  });

  it("waits for the first message, and links the repository's own webhook page", () => {
    const html = shown({});
    expect(html).toContain("Waiting for the first message");
    expect(html).toContain("No push received yet");
    expect(html).toContain('href="https://github.com/acme/shop/settings/hooks"');
    expect(html).toContain("New secret");
  });

  it("says when the last push came, through what, and how often the repository is checked", () => {
    const html = shown({ state: "working", via: "app", last_push: { at: 10, branch: "main" }, check_minutes: 30 });
    expect(html).toContain("Working");
    expect(html).toContain("Last push received 5 minutes ago");
    expect(html).toContain("through the GitHub App");
    expect(html).toContain("Checked every 30 min");
  });

  it("says that messages fail, and why", () => {
    const html = shown({ state: "failing", last_refused: { at: 20, reason: "signature" } });
    expect(html).toContain("Failing");
    expect(html).toContain("its signature did not match");
  });

  it("gives steps for somebody else that need no owner of the organisation and hold no secret", () => {
    const plain = (step: unknown[]) => step.join("");
    const steps = words.en.steps((text) => text).map(plain);
    expect(steps.join(" ")).toContain("Just the push event");
    expect([...steps, words.en.sendSecret].join(" ")).toContain("comes to you separately");
    expect(words.en.stepsText).toContain("Being an owner of the organisation is not needed");
  });

  it("says that a push was missed, and that the address changed or may change", () => {
    const html = shown({ state: "missed", missed: { at: 5, branch: "main" }, address_changed: true }, true);
    expect(html).toContain("A push was missed");
    expect(html).toContain("that no message announced");
    expect(html).toContain("address has changed since");
    expect(html).toContain("when its tunnel restarts");
  });
});
