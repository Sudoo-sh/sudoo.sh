import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import type { OdooshMove, OdooshSsh, OdooshStep, ProjectDetail } from "@/api/types";

vi.mock("@/i18n", async () => {
  const words = (await import("@/i18n/odoosh-move")).default;
  return { useT: (w: { en: unknown } = words) => w.en, words: () => words.en };
});
vi.mock("@/lib/format", () => ({ bytes: (n: number) => `${n} B` }));
const state = { moves: [] as OdooshMove[], may: true, ssh: undefined as OdooshSsh | undefined };
vi.mock("@tanstack/react-query", () => ({
  useQuery: (options: { queryKey: unknown[] }) => {
    const active = state.moves.find((m) => m.state === "planned" || m.state === "running");
    if (options.queryKey[2] === "odoosh-ssh") return { data: state.ssh, isPending: false };
    if (options.queryKey.length > 3) return { data: active, isPending: false };
    return {
      data: { data: state.moves, meta: { checklist: ["users", "mail"] } },
      isPending: false,
      error: null,
    };
  },
}));
vi.mock("@/api/queries", () => ({
  keys: { project: () => ["p"], instances: ["i"] },
  useCall: () => ({ mutate: () => {}, isPending: false }),
}));
vi.mock("@/components/Shell", () => ({ useCan: () => () => state.may }));
vi.mock("@/components/app/overlay", () => ({ useToast: () => () => {} }));

import { BackToOdoosh, OdooshMove as Card } from "./OdooshMove";

const step = (branch: string, stage: OdooshStep["stage"], over: Partial<OdooshStep> = {}): OdooshStep => ({
  branch,
  instance: `acme-${branch}`,
  stage,
  version: "18.0",
  file: null,
  state: "waiting",
  error: null,
  health: [],
  neutralize: null,
  ...over,
});
const move = (over: Partial<OdooshMove> = {}): OdooshMove => ({
  id: "m1",
  project: "acme",
  state: "planned",
  edition: "community",
  confirm_production: false,
  checklist: { users: false, mail: true },
  enterprise: null,
  error: null,
  actor: "ada",
  created: null,
  steps: [step("dev", "development"), step("staging", "staging"), step("main", "production")],
  ...over,
});
const render = () => renderToStaticMarkup(<Card project={{ id: "acme" } as ProjectDetail} />);

describe("OdooshMove", () => {
  it("shows the Odoo.sh download steps and says Sudoo never asks for an Odoo.sh login", () => {
    state.moves = [];
    const html = render();
    expect(html).toContain("How to get a backup file from Odoo.sh");
    expect(html).toContain("Open the Backups tab");
    expect(html).toContain("never asks for your Odoo.sh login");
    expect(html).toContain("Start the move");
  });

  it("lists the branches in the order of the move, with production last, and hides the form for a role without the right", () => {
    state.may = true;
    state.moves = [move()];
    const html = render();
    expect(html.indexOf("odoosh-step-dev")).toBeLessThan(html.indexOf("odoosh-step-staging"));
    expect(html.indexOf("odoosh-step-staging")).toBeLessThan(html.indexOf("odoosh-step-main"));
    expect(html).toContain("Production comes last");
    expect(html).not.toContain("Start the move");
    state.may = false;
    expect(render()).toBe("");
    state.may = true;
  });

  it("asks for the typed word before production can be imported, and imports it as it is by default", () => {
    state.moves = [
      move({
        steps: [
          step("main", "production", {
            state: "file_ready",
            file: { upload: "u", name: "main.zip", size: 10, version: "18.0" },
          }),
        ],
      }),
    ];
    const html = render();
    expect(html).toContain("Type production to confirm");
    expect(html).toContain("replaces the database of the production instance");
    expect(html).toContain("without neutralising");
    state.moves = [
      move({
        confirm_production: true,
        steps: [
          step("main", "production", {
            state: "file_ready",
            file: { upload: "u", name: "main.zip", size: 10, version: "18.0" },
          }),
        ],
      }),
    ];
    expect(render()).not.toContain("Type production to confirm");
  });

  it("shows the Enterprise check only for an Enterprise project, and why it failed", () => {
    state.moves = [move()];
    expect(render()).not.toContain("odoosh-enterprise");
    state.moves = [
      move({
        edition: "enterprise",
        enterprise: { needed: true, ok: false, message: "Enterprise add-ons are not available for Odoo 18.0." },
      }),
    ];
    const html = render();
    expect(html).toContain("odoosh-enterprise");
    expect(html).toContain("not available for Odoo 18.0");
  });

  it("shows a failed import with its reason, and a failed health check with a way to check again", () => {
    state.moves = [
      move({
        steps: [
          step("dev", "development", {
            state: "failed",
            error: "Not enough disk space.",
            file: { upload: "u", name: "d.zip", size: 1, version: null },
          }),
          step("staging", "staging", { state: "needs_attention", health: [{ check: "odoo_answers", ok: false }] }),
        ],
      }),
    ];
    const html = render();
    expect(html).toContain("Not enough disk space.");
    expect(html).toContain("Try the import again");
    expect(html).toContain("Check again");
    expect(html).toContain("Odoo answers");
  });

  it("keeps the English and Arabic steps the same length", async () => {
    const words = (await import("@/i18n/odoosh-move")).default;
    expect(words.ar.steps).toHaveLength(words.en.steps.length);
    expect(Object.keys(words.ar.checklist)).toEqual(Object.keys(words.en.checklist));
  });

  it("shows the steps back to Odoo.sh in the card and on their own, with no login asked and nothing about price or terms", () => {
    state.moves = [];
    const card = render();
    const alone = renderToStaticMarkup(<BackToOdoosh />);
    for (const html of [card, alone]) {
      expect(html).toContain("odoosh-back");
      expect(html).toContain("Moving back to Odoo.sh");
      expect(html).toContain("Import Database");
      expect(html).toContain("same GitHub branch");
      expect(html).toContain("never asks for your Odoo.sh login, token or key");
      expect(html).toContain(
        "https://www.odoo.com/documentation/20.0/administration/odoo_sh/getting_started/branches.html",
      );
    }
    expect(alone).not.toMatch(/price|pricing|terms|licen[cs]e|\$/i);
    expect(alone.match(/<li>/g)).toHaveLength(4);
  });

  const ssh = (over: Partial<OdooshSsh> = {}): OdooshSsh => ({
    enabled: true,
    notice_accepted: true,
    public_key: "ssh-ed25519 AAAA acme",
    panel_ip: null,
    commands: [],
    branches: { dev: { address: "1@acme.example", fingerprint: null, tested: true } },
    ...over,
  });

  it("offers the SSH pull only for a branch with an address, once the route is on and the notice accepted", () => {
    state.moves = [move()];
    state.ssh = undefined;
    expect(render()).not.toContain("Pull over SSH");
    state.ssh = ssh({ enabled: false });
    expect(render()).not.toContain("Pull over SSH");
    state.ssh = ssh({ notice_accepted: false });
    expect(render()).not.toContain("Pull over SSH");
    state.ssh = ssh();
    const html = render();
    const dev = html.slice(html.indexOf("odoosh-step-dev"), html.indexOf("odoosh-step-staging"));
    const staging = html.slice(html.indexOf("odoosh-step-staging"), html.indexOf("odoosh-step-main"));
    expect(dev).toContain("Pull over SSH");
    expect(staging).not.toContain("Pull over SSH");
    state.ssh = undefined;
  });

  it("shows a step that is pulling without the file or pull buttons", () => {
    state.moves = [move({ steps: [step("dev", "development", { state: "pulling" })] })];
    state.ssh = ssh();
    const html = render();
    expect(html).toContain("Pulling the backup from Odoo.sh");
    expect(html).toContain("Pulling over SSH");
    expect(html).not.toContain("Choose the backup file");
    state.ssh = undefined;
  });
});
