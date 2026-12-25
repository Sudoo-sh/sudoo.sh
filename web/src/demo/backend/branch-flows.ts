// The demo's branch flows (as src/sudoo/web/v1/branch_flows.py): the merge review, "Use this branch for production"
// and the production address, made from the demo's repositories. The demo never reaches GitHub: its pull request and
// merge only say what the real panel would do, within the same settings.

import type {
  AddressCheck,
  CheckItem,
  MergeAction,
  MergeReview,
  ProductionSwitchOffer,
  ProjectAddress,
  Stage,
} from "@/api/types";
import { membersOf, productionInstance, stageOf, type DemoProject } from "./projects";
import { compare, promotionCheck } from "./promotion";
import { setting } from "./state";
import { Problem } from "./util";

const RESERVED = new Set(["panel", "www", "api", "mail", "hub", "app", "auth", "account"]);
const label = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 63)
    .replace(/-+$/g, "");

/** The demo's GitHub App grants Pull requests and Contents write on its repositories. */
function offer(on: unknown, may: boolean): MergeAction {
  if (!on) return { available: false, state: "off", message: "" };
  if (!may) return { available: false, state: "no_right", message: "" };
  return { available: true, state: "write", message: "" };
}

export function mergeActions(target: Stage, may: boolean): MergeReview["actions"] {
  let merge = offer(setting("branch_merge_by_panel"), may);
  if (merge.available && target === "production" && !setting("branch_merge_production_allowed"))
    merge = { available: false, state: "production", message: "" };
  return { pull_request: offer(setting("branch_merge_pr_by_panel"), may), merge };
}

export function mergeReview(project: DemoProject, source: string, target: string, may: boolean): MergeReview {
  if (setting("branch_merge_review") === false)
    throw new Problem(409, "The merge review is switched off (BRANCH_MERGE_REVIEW). Use the git commands.");
  if (source === target)
    throw new Problem(400, "Choose two different branches: a branch cannot be merged into itself.");
  const found = compare(project, target, source);
  const stage = stageOf(project, target);
  const build = promotionCheck(project, target).items.find((i) => i.key === "build") as CheckItem;
  const path = `https://github.com/${project.repository}/compare/${encodeURIComponent(target)}...${encodeURIComponent(source)}`;
  const checklist = stage === "production" ? promotionCheck(project, source, true) : null;
  return {
    source: { branch: source, sha: found.head.sha || "0".repeat(40) },
    target: { branch: target, sha: found.base.sha, stage },
    ahead: found.ahead,
    behind: found.behind,
    commits: found.commits,
    files_changed: found.files_changed,
    modules: found.modules,
    migrations: found.migrations,
    ...(found.app ? { app: found.app } : {}),
    mergeable: found.ahead === 0 ? { state: "up_to_date", conflicts: [] } : { state: "clean", conflicts: [] },
    target_build: build,
    production: stage === "production",
    checklist: checklist && { items: checklist.items, blocked: checklist.blocked, blocking: checklist.blocking },
    links: {
      compare: path,
      pull_request: `${path}?${new URLSearchParams({ expand: "1", title: `Merge ${source} into ${target}` })}`,
    },
    commands: `git fetch origin && git checkout ${target} && git pull --ff-only origin ${target} && git merge --no-ff origin/${source} && git push origin ${target}`,
    actions: mergeActions(stage, may),
    rollback:
      "A pull request can be closed on GitHub without merging. A merge cannot be undone by the panel: it never force pushes or moves a branch back.",
  };
}

export function productionSwitch(project: DemoProject, branch: string, may: boolean): ProductionSwitchOffer {
  const production = productionInstance(project);
  const current = production?.git.branch ?? null;
  let reason: ProductionSwitchOffer["reason"] = "";
  if (setting("branch_production_switch") === false) reason = "off";
  else if (stageOf(project, branch) === "production") reason = "production_already";
  else if (!production) reason = "no_production";
  else if (current === branch) reason = "same_branch";
  else if (production.current_job) reason = "busy";
  const checklist = !reason ? promotionCheck(project, branch, true) : null;
  return {
    available: !reason,
    reason,
    reason_text: "",
    may,
    branch,
    production: { branch: current, instance: production?.name ?? null, address: production?.url ?? null },
    checklist: checklist && { items: checklist.items, blocked: checklist.blocked, blocking: checklist.blocking },
    maintenance: setting("branch_production_switch_maintenance") !== false,
    warning: "",
    default_branch: { url: `https://github.com/${project.repository}/settings`, steps: [] },
  };
}

/** The demo's chosen production names, by project. */
const chosen = new Map<string, string>();

const domain = () => String(setting("tunnel_domain") || "example.com");

/** Production of the project: without a repository, its instance in production, which has no branch. */
const inProduction = (project: DemoProject) =>
  productionInstance(project) ??
  (project.plain ? membersOf(project.id).find((one) => one.stage === "production") : undefined);

export function address(project: DemoProject, may: boolean): ProjectAddress {
  const production = inProduction(project);
  const named = setting("exposure") === "cloudflare-tunnel";
  const reason: ProjectAddress["reason"] =
    setting("project_address_rename") === false ? "off" : !named ? "exposure" : !production ? "no_production" : "";
  const current =
    chosen.get(project.id) ??
    (production ? label(production.git.branch ? `${production.git.branch}-${project.id}` : production.name) : null);
  return {
    supported: !reason,
    reason,
    may,
    instance: production?.name ?? null,
    address: named && current ? `https://${current}.${domain()}` : (production?.url ?? null),
    label: named ? current : null,
    suggested: label(project.name),
    domain: named ? domain() : null,
    redirect_days: Number(setting("old_address_redirect_days") ?? 30),
    risks: [],
  };
}

export function checkAddress(project: DemoProject, name: string): AddressCheck {
  const host = `${name}.${domain()}`;
  const url = `https://${host}`;
  const taken = [...chosen.entries()].some(([id, value]) => id !== project.id && value === name);
  if (!name || label(name) !== name || RESERVED.has(name) || taken)
    return {
      ok: false,
      url,
      checks: [
        {
          key: "name",
          status: "blocked",
          text: "Use one name of lower-case letters, digits and dashes (at most 63), not kept for the panel or taken.",
        },
      ],
    };
  return {
    ok: true,
    url,
    checks: [
      { key: "name", status: "ok", text: `${host} is free.` },
      { key: "dns", status: "ok", text: `${host} resolves (104.16.0.1).` },
      {
        key: "routing",
        status: "ok",
        text: `${host} reaches ${inProduction(project)?.name ?? "production"} on this server.`,
      },
      { key: "certificate", status: "ok", text: `${host} has a valid certificate.` },
    ],
  };
}

export function renameAddress(project: DemoProject, name: string): { old: string | null; url: string } {
  const before = address(project, true).address;
  const result = checkAddress(project, name);
  if (!result.ok) throw new Problem(409, "The new address did not pass its checks, so nothing was changed.");
  chosen.set(project.id, name);
  return { old: before, url: result.url! };
}
