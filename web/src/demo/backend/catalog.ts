// The demo's products and starter data (src/sudoo/products, src/sudoo/starter_data): the same documents, checks and
// permissions as the real API (web/v1/products.py, web/v1/starter_data.py), kept in memory for the visit. A
// product added to a branch starts the "Apply products" job on its instances, as on a real panel.

import type { Permission, Stage } from "@/api/types";
import type {
  Product,
  ProductChange,
  StarterPolicy,
  StarterRecord,
  StarterRule,
  StarterTemplate,
} from "@/api/products";
import { startJob } from "./jobs";
import { membersOf, stageOf, type DemoProject } from "./projects";
import { ME, OWNER, record, setting } from "./state";
import { DAY, iso, OPENED, Problem, slug } from "./util";

type Answer = { status: number; body?: unknown; headers?: Record<string, string> };
type Handler = (request: {
  params: Record<string, string>;
  query: URLSearchParams;
  body: Record<string, unknown>;
}) => Answer;

/** What the demo's router lends this module (demo/backend/api.ts). */
export interface Router {
  route: (method: string, path: string, handler: Handler) => void;
  ok: (data: unknown, meta?: Record<string, unknown>, status?: number) => Answer;
  created: (data: unknown) => Answer;
  none: () => Answer;
  need: (permission: Permission, path?: string) => void;
  projectOf: (id: string) => DemoProject;
  needInProject: (project: DemoProject, permission: Permission, branch?: string, path?: string) => void;
}

const VERSIONS = ["17.0", "18.0", "19.0", "20.0"];
const STAGES: Stage[] = ["production", "staging", "development"];
const MODULE = /^[a-z0-9][a-z0-9_]{0,63}$/;
const VERSION = /^(saas-)?\d{1,3}\.\d{1,2}$/;
const MODEL = /^[a-z][a-z0-9_]*(\.[a-z0-9_]+){1,5}$/;
const FIELD = /^[a-z][a-z0-9_]{0,62}$/;
const KEY = /^[a-z0-9_]{1,40}$/;
const FORBIDDEN = ["ir.", "res.users", "res.groups", "base.", "bus.", "auth_", "res.config", "mail.mail", "fetchmail."];
const SYSTEM_FIELDS = new Set(["id", "create_uid", "create_date", "write_uid", "write_date", "password", "groups_id"]);

const pattern = () => String(setting("products_branch_pattern") ?? "{version}");
const branchFor = (version: string) =>
  pattern().replaceAll("{version}", version).replaceAll("{major}", version.split(".")[0]!);

// ---------------------------------------------------------------- state

interface DemoProduct extends Omit<Product, "used_by" | "branches"> {
  branches: Record<string, string>;
}

export const products = new Map<string, DemoProduct>();
/** project id -> branch -> product ids */
export const branchProducts = new Map<string, Record<string, string[]>>();
export const templates = new Map<string, StarterTemplate>();
/** project id -> {stages, branches} */
export const rules = new Map<
  string,
  { stages: Partial<Record<Stage, StarterRule>>; branches: Record<string, StarterRule> }
>();

const SAMPLE: StarterTemplate = {
  id: "sample",
  name: "Sample data",
  description: "Odoo's own sample data (demo data) of the modules installed, and nothing else.",
  builtin: true,
  demo: true,
  language: "",
  company: {},
  modules: [],
  records: [],
  versions: [],
  ok: true,
  problems: [],
  revision: 0,
  created_at: null,
  created_by: null,
  changed_at: null,
  changed_by: null,
};

export function seedCatalog() {
  products.clear();
  branchProducts.clear();
  templates.clear();
  rules.clear();
  const at = iso(OPENED - 12 * DAY);
  const product = (values: Partial<DemoProduct> & Pick<DemoProduct, "id" | "name">): DemoProduct => ({
    description: "",
    logo: "",
    repository: { full_name: `${OWNER}/odoo-${values.id}`, url: `https://github.com/${OWNER}/odoo-${values.id}` },
    path: "",
    modules: [values.id.replaceAll("-", "_")],
    versions: ["18.0", "19.0"],
    own_branches: {},
    branches: {},
    way: "linked",
    scope: { stages: [], branches: [] },
    revision: 1,
    created_at: at,
    created_by: "omar",
    changed_at: at,
    changed_by: "omar",
    ...values,
  });
  for (const found of [
    product({
      id: "retail-pos",
      name: "Retail POS",
      description: "Point of sale screens, loyalty cards and gift vouchers for the shops.",
      modules: ["retail_pos", "retail_loyalty", "retail_vouchers"],
      versions: ["18.0", "19.0", "20.0"],
    }),
    product({
      id: "fleet-tracking",
      name: "Fleet Tracking",
      description: "Live vehicle positions and delivery routes on the map.",
      modules: ["fleet_tracking", "fleet_routes"],
      way: "submodule",
      own_branches: { "19.0": "stable-19" },
      scope: { stages: ["staging", "production"], branches: [] },
    }),
    product({
      id: "arabic-reports",
      name: "Arabic Reports",
      description: "Invoices, quotations and delivery slips laid out right to left.",
      modules: ["l10n_ar_reports"],
      path: "addons",
      versions: ["17.0", "18.0", "19.0"],
    }),
  ])
    products.set(found.id, found);
  branchProducts.set("acme-retail", { main: ["retail-pos", "arabic-reports"] });
  for (const template of [
    {
      ...SAMPLE,
      id: "retail-demo",
      name: "Retail demo",
      description: "A shop with customers, products and a Saudi company, for sales demos.",
      builtin: false,
      demo: true,
      language: "ar_001",
      company: { name: "Acme Retail", country: "SA", currency: "SAR" },
      modules: ["sale_management", "point_of_sale"],
      records: [
        { model: "res.partner", key: "acme", values: { name: "Acme Trading", is_company: true } },
        {
          model: "res.partner",
          values: { name: "Omar Haddad", parent_id: { ref: "acme" }, country_id: { xmlid: "base.sa" } },
        },
        { model: "product.product", values: { name: "Gift box", list_price: 45 } },
      ] as StarterRecord[],
      versions: ["19.0"],
      revision: 3,
      created_at: at,
      created_by: "omar",
      changed_at: iso(OPENED - 2 * DAY),
      changed_by: "lena",
    },
    {
      ...SAMPLE,
      id: "empty-company",
      name: "Empty company",
      description: "Only the company's name, country and currency: for a clean start.",
      builtin: false,
      demo: false,
      company: { name: "New Company", country: "EG", currency: "EGP" },
      revision: 1,
      created_at: at,
      created_by: "omar",
      changed_at: at,
      changed_by: "omar",
    },
  ])
    templates.set(template.id, template);
  rules.set("acme-retail", {
    stages: { development: { policy: "ask", template: "retail-demo", allowed: [] } },
    branches: {},
  });
}
seedCatalog();

// ---------------------------------------------------------------- products

function checkedProduct(body: Record<string, unknown>, current?: DemoProduct): DemoProduct {
  const known = [
    "name",
    "description",
    "logo",
    "repository",
    "path",
    "modules",
    "versions",
    "branches",
    "way",
    "scope",
    "revision",
  ];
  const unknown = Object.keys(body).find((k) => !known.includes(k));
  if (unknown) throw new Problem(400, `Unknown field '${unknown}'.`);
  const name = String(body.name ?? current?.name ?? "").trim();
  if (!name) throw new Problem(400, "name: required.");
  const repository = String(body.repository ?? current?.repository.full_name ?? "")
    .trim()
    .replace(/^https:\/\/github\.com\//, "");
  if (!/^[\w.-]+\/[\w.-]+$/.test(repository))
    throw new Problem(400, "repository: owner/repository, or its GitHub address.");
  const modules = (body.modules as string[] | undefined) ?? current?.modules ?? [];
  if (!modules.length || modules.some((m) => !MODULE.test(m)))
    throw new Problem(400, "modules: the technical names of the product's modules, such as crm_plus.");
  const versions = (body.versions as string[] | undefined) ?? current?.versions ?? [];
  if (!versions.length || versions.some((v) => !VERSION.test(v)))
    throw new Problem(400, 'versions: the Odoo versions it supports, such as ["19.0", "20.0"].');
  const way =
    (body.way as Product["way"] | undefined) ??
    current?.way ??
    (String(setting("products_module_way") ?? "linked") as Product["way"]);
  if (way !== "linked" && way !== "submodule") throw new Problem(400, "way: linked or submodule.");
  const lockedWay = String(setting("products_module_way") ?? "linked");
  if (setting("products_module_way_locked") === true && way !== lockedWay && way !== current?.way)
    throw new Problem(
      409,
      `The administrator locked how products' modules are added: ${lockedWay} (PRODUCTS_MODULE_WAY_LOCKED).`,
    );
  const ownBranches = Object.fromEntries(
    Object.entries((body.branches as Record<string, string> | undefined) ?? current?.own_branches ?? {}).filter(
      ([version, branch]) => versions.includes(version) && branch && branch !== branchFor(version),
    ),
  );
  const scope = (body.scope as Product["scope"] | undefined) ?? current?.scope ?? { stages: [], branches: [] };
  const logo = String(body.logo ?? current?.logo ?? "");
  if (logo && !/^data:image\/(png|jpeg|webp);base64,/.test(logo))
    throw new Problem(400, "logo: a PNG, JPEG or WebP image (SVG is not accepted).");
  return {
    id: current?.id ?? (slug(name).slice(0, 36) || "product"),
    name,
    description: String(body.description ?? current?.description ?? "").trim(),
    logo,
    repository: { full_name: repository, url: `https://github.com/${repository}` },
    path: String(body.path ?? current?.path ?? "").trim(),
    modules: [...new Set(modules)],
    versions: [...new Set(versions)].sort(),
    own_branches: ownBranches,
    branches: {},
    way,
    scope: { stages: STAGES.filter((s) => scope.stages.includes(s)), branches: [...new Set(scope.branches)] },
    revision: current?.revision ?? 1,
    created_at: current?.created_at ?? iso(Date.now()),
    created_by: current?.created_by ?? ME,
    changed_at: iso(Date.now()),
    changed_by: ME,
  };
}

const usedBy = (id: string) =>
  [...branchProducts.entries()].flatMap(([project, branches]) =>
    Object.entries(branches)
      .filter(([, ids]) => ids.includes(id))
      .map(([branch]) => ({ project, branch })),
  );

export function productResource(product: DemoProduct): Product {
  return {
    ...product,
    branches: Object.fromEntries(product.versions.map((v) => [v, product.own_branches[v] ?? branchFor(v)])),
    used_by: usedBy(product.id),
  };
}

const enabled = () => setting("products_enabled") !== false;
const starterEnabled = () => setting("starter_data_enabled") !== false;

function refusal(product: DemoProduct, branch: string, stage: Stage, version: string): string | null {
  const { stages, branches } = product.scope;
  const wildcard = (p: string) =>
    new RegExp(
      `^${p
        .split("*")
        .map((x) => x.replace(/[.+?^${}()|[\]\\]/g, "\\$&"))
        .join(".*")}$`,
    );
  if (
    (stages.length && !stages.includes(stage)) ||
    (branches.length && !branches.some((p) => wildcard(p).test(branch)))
  )
    return `${product.name} is limited to other branches or stages (its scope); ${branch} is ${stage}.`;
  if (!product.versions.includes(version))
    return `${product.name} does not support Odoo ${version} (it supports: ${product.versions.join(", ")}).`;
  return null;
}

// ---------------------------------------------------------------- starter data

export function problemsOf(
  template: Pick<StarterTemplate, "name" | "language" | "company" | "modules" | "records" | "versions">,
) {
  const problems: { where: string; message: string }[] = [];
  const add = (where: string, message: string) => problems.push({ where, message });
  if (!String(template.name ?? "").trim()) add("name", "required");
  if (template.language && !/^[a-z]{2,3}(_[A-Z0-9]{2,4})?$/.test(template.language))
    add("language", "a language code such as fr_FR or ar_001");
  if (template.company?.country && !/^[A-Z]{2}$/.test(template.company.country))
    add("company.country", "a two-letter country code such as SA");
  if (template.company?.currency && !/^[A-Z]{3}$/.test(template.company.currency))
    add("company.currency", "a three-letter currency code such as SAR");
  for (const module of template.modules ?? [])
    if (!MODULE.test(module))
      add("modules", `'${module}' is not a module name (letters, digits and _, such as sale_custom).`);
  const max = Number(setting("starter_data_max_records") ?? 500);
  if ((template.records ?? []).length > max) add("records", `at most ${max} (STARTER_DATA_MAX_RECORDS)`);
  const keys = new Set<string>();
  (template.records ?? []).forEach((r, index) => {
    const where = `records[${index + 1}]`;
    if (!MODEL.test(r.model ?? "")) add(`${where}.model`, "a model name such as res.partner");
    else if (FORBIDDEN.some((f) => r.model.startsWith(f)))
      add(`${where}.model`, `${r.model} is a system model; starter data never writes it`);
    const values = Object.entries(r.values ?? {});
    if (!values.length) add(`${where}.values`, "the fields of the record and their values");
    for (const [field, value] of values) {
      if (!FIELD.test(field)) add(`${where}.values`, `'${field}' is not a field name`);
      else if (SYSTEM_FIELDS.has(field)) add(`${where}.values.${field}`, "a system field; starter data never sets it");
      else if (value && typeof value === "object" && "ref" in value && !keys.has(value.ref))
        add(`${where}.values.${field}`, `'${value.ref}' is not the key of an earlier record`);
    }
    if (r.key) {
      if (!KEY.test(r.key)) add(`${where}.key`, "lower-case letters, digits and _ (at most 40)");
      else if (keys.has(r.key)) add(`${where}.key`, `${r.key} is the key of an earlier record already`);
      else keys.add(r.key);
    }
  });
  return problems;
}

export function previewOf(template: Parameters<typeof problemsOf>[0] & { demo?: boolean }) {
  const problems = problemsOf(template);
  const models: Record<string, number> = {};
  for (const r of template.records ?? []) models[r.model] = (models[r.model] ?? 0) + 1;
  const company = Object.fromEntries(Object.entries(template.company ?? {}).filter(([, v]) => v));
  const steps = [
    ...(template.demo ? [{ kind: "demo" }] : []),
    ...(template.modules?.length ? [{ kind: "modules", modules: template.modules }] : []),
    ...(template.language ? [{ kind: "language", language: template.language }] : []),
    ...(Object.keys(company).length ? [{ kind: "company", ...company }] : []),
    ...(template.records?.length ? [{ kind: "records", count: template.records.length }] : []),
  ];
  return { ok: !problems.length, problems, steps, models };
}

const templateResource = (template: StarterTemplate) => {
  const { ok, problems } = previewOf(template);
  const used = [...rules.entries()].flatMap(([project, found]) => [
    ...Object.entries(found.stages)
      .filter(([, r]) => r && (r.template === template.id || r.allowed.includes(template.id)))
      .map(([stage]) => `${project} ${stage}`),
    ...Object.entries(found.branches)
      .filter(([, r]) => r.template === template.id || r.allowed.includes(template.id))
      .map(([branch]) => `${project} ${branch}`),
  ]);
  return { ...template, ok, problems, used_by: template.builtin ? [] : used };
};
const allTemplates = () => [SAMPLE, ...[...templates.values()].sort((a, b) => a.name.localeCompare(b.name))];

function effective(project: DemoProject, branch: string): StarterRule & { source: "branch" | "stage" | "panel" } {
  const found = rules.get(project.id);
  const own = found?.branches[branch];
  if (own) return { ...own, source: "branch" as const };
  const staged = found?.stages[stageOf(project, branch)];
  if (staged) return { ...staged, source: "stage" as const };
  return {
    policy: String(setting("starter_data_policy") ?? "ask") as StarterPolicy,
    template: null,
    allowed: [] as string[],
    source: "panel" as const,
  };
}

// ---------------------------------------------------------------- routes

export function installCatalog({ route, ok, created, none, need, projectOf, needInProject }: Router) {
  const meta = () => ({
    way: String(setting("products_module_way") ?? "linked"),
    way_locked: setting("products_module_way_locked") === true,
    branch_pattern: pattern(),
    versions: VERSIONS,
    max: Number(setting("products_max") ?? 200),
  });
  const off = () => {
    if (!enabled()) throw new Problem(404, "Products are turned off on this panel (PRODUCTS_ENABLED).");
  };
  const productOf = (id: string) => {
    const found = products.get(id);
    if (!found) throw new Problem(404, "This product does not exist.");
    return found;
  };
  route("GET", "/products", () => {
    need("instances.view");
    off();
    return ok([...products.values()].sort((a, b) => a.name.localeCompare(b.name)).map(productResource), meta());
  });
  route("POST", "/products", ({ body }) => {
    need("products.manage", "create a product");
    off();
    const product = checkedProduct(body);
    if ([...products.values()].some((p) => p.name.toLowerCase() === product.name.toLowerCase()))
      throw new Problem(409, `A product named ${product.name} exists already.`);
    while (products.has(product.id)) product.id = `${product.id}-2`;
    products.set(product.id, product);
    record(ME, "product created", { detail: `${product.id}: ${product.name}` });
    return created(productResource(product));
  });
  route("GET", "/products/:id", ({ params }) => {
    need("instances.view");
    off();
    return ok(productResource(productOf(params.id!)), meta());
  });
  route("PATCH", "/products/:id", ({ params, body }) => {
    need("products.manage", "change a product");
    off();
    const current = productOf(params.id!);
    const revision = (body as ProductChange).revision;
    if (revision !== undefined && revision !== current.revision)
      throw new Problem(
        409,
        `${current.name} was changed by ${current.changed_by ?? "someone"} meanwhile. Reload it and make your change again.`,
      );
    const next = checkedProduct(body, current);
    next.revision = current.revision + 1;
    products.set(next.id, next);
    record(ME, "product changed", { detail: next.id });
    return ok(productResource(next), meta());
  });
  route("DELETE", "/products/:id", ({ params }) => {
    need("products.manage", "delete a product");
    off();
    const product = productOf(params.id!);
    const used = usedBy(product.id);
    if (used.length)
      throw new Problem(409, `${product.name} is used by ${used.length} branch(es). Remove it there first.`);
    products.delete(product.id);
    record(ME, "product deleted", { detail: product.id });
    return none();
  });

  const branchResource = (project: DemoProject, branch: string) => {
    const stage = stageOf(project, branch);
    const version = project.versions?.[branch] ?? project.version;
    const ids = branchProducts.get(project.id)?.[branch] ?? [];
    const members = membersOf(project.id).filter((i) => i.git.branch === branch);
    return {
      project: project.id,
      branch,
      stage,
      odoo_version: version,
      products: ids
        .map((id) => products.get(id))
        .filter((p): p is DemoProduct => !!p)
        .map((p) => ({
          ...productResource(p),
          repository_branch: p.own_branches[version] ?? branchFor(version),
          instances: Object.fromEntries(members.map((i) => [i.name, true])),
        })),
      available: [...products.values()]
        .filter((p) => !ids.includes(p.id))
        .map((p) => ({ id: p.id, name: p.name, refusal: refusal(p, branch, stage, version) })),
      changed_by: null,
      changed_at: null,
    };
  };
  const rebuild = (project: DemoProject, branch: string) =>
    membersOf(project.id)
      .filter((i) => i.git.branch === branch)
      .map((i) =>
        startJob({
          instance: i.name,
          action: "Apply products",
          kind: "products",
          steps: [
            "Backing up the database and files before changing the products",
            "Installing the products' modules (3)",
            "Starting Odoo",
          ],
          seconds: [3, 3, 2],
        }),
      );
  route("GET", "/projects/:id/branches/:*branch/products", ({ params }) => {
    const project = projectOf(params.id!);
    needInProject(project, "instances.view", params.branch);
    return ok(branchResource(project, params.branch!), { enabled: enabled() });
  });
  route("POST", "/projects/:id/branches/:*branch/products/apply", ({ params }) => {
    off();
    const project = projectOf(params.id!);
    needInProject(project, "projects.manage", params.branch, "apply products");
    const jobs = rebuild(project, params.branch!);
    return ok({ ...branchResource(project, params.branch!), jobs }, undefined, jobs.length ? 202 : 200);
  });
  route("POST", "/projects/:id/branches/:*branch/products", ({ params, body }) => {
    off();
    const project = projectOf(params.id!);
    const branch = params.branch!;
    needInProject(project, "projects.manage", branch, "add a product");
    const product = productOf(String(body.product ?? ""));
    const all = branchProducts.get(project.id) ?? {};
    const ids = all[branch] ?? [];
    if (ids.includes(product.id)) return ok({ ...branchResource(project, branch), jobs: [] });
    const refused = refusal(product, branch, stageOf(project, branch), project.versions?.[branch] ?? project.version);
    if (refused) throw new Problem(409, refused);
    branchProducts.set(project.id, { ...all, [branch]: [...ids, product.id] });
    record(ME, "product added to a branch", { detail: `${project.id} ${branch}: ${product.name}` });
    const jobs = rebuild(project, branch);
    return ok({ ...branchResource(project, branch), jobs }, undefined, jobs.length ? 202 : 200);
  });
  route("DELETE", "/projects/:id/branches/:*branch/products/:product", ({ params }) => {
    off();
    const project = projectOf(params.id!);
    const branch = params.branch!;
    needInProject(project, "projects.manage", branch, "remove a product");
    const all = branchProducts.get(project.id) ?? {};
    if (!(all[branch] ?? []).includes(params.product!)) throw new Problem(404, "This product is not on the branch.");
    branchProducts.set(project.id, { ...all, [branch]: all[branch]!.filter((id) => id !== params.product) });
    record(ME, "product removed from a branch", { detail: `${project.id} ${branch}: ${params.product}` });
    const jobs = rebuild(project, branch);
    return ok({ ...branchResource(project, branch), jobs }, undefined, jobs.length ? 202 : 200);
  });

  // starter data
  const starterMeta = () => ({
    enabled: starterEnabled(),
    policy: String(setting("starter_data_policy") ?? "ask"),
    max_records: Number(setting("starter_data_max_records") ?? 500),
    max_templates: Number(setting("starter_data_max_templates") ?? 100),
  });
  const templateOf = (id: string) => {
    const found = id === "sample" ? SAMPLE : templates.get(id);
    if (!found) throw new Problem(404, "This template does not exist.");
    return found;
  };
  const draftFrom = (body: Record<string, unknown>, current?: StarterTemplate) => {
    const merged = {
      ...(current ?? SAMPLE),
      builtin: false,
      demo: false,
      ...(current ?? {}),
      ...body,
    } as StarterTemplate;
    const problems = problemsOf(merged);
    if (problems.length) throw new Problem(400, `${problems[0]!.where}: ${problems[0]!.message}.`);
    return merged;
  };
  route("GET", "/starter-data", () => {
    need("instances.view");
    return ok(allTemplates().map(templateResource), starterMeta());
  });
  route("POST", "/starter-data/validate", ({ body }) => {
    need("instances.view");
    return ok(previewOf(body as unknown as StarterTemplate));
  });
  route("POST", "/starter-data", ({ body }) => {
    need("starter_data.manage", "create a starter data template");
    const draft = draftFrom(body);
    const id = slug(draft.name).slice(0, 36) || "starter";
    if (templates.has(id) || id === "sample") throw new Problem(409, `A template named ${draft.name} exists already.`);
    const now = iso(Date.now());
    const made = { ...draft, id, revision: 1, created_at: now, created_by: ME, changed_at: now, changed_by: ME };
    templates.set(id, made);
    record(ME, "starter data template created", { detail: `${id}: ${made.name}` });
    return created(templateResource(made));
  });
  route("GET", "/starter-data/:id", ({ params }) => {
    need("instances.view");
    return ok(templateResource(templateOf(params.id!)), starterMeta());
  });
  route("GET", "/starter-data/:id/preview", ({ params }) => {
    need("instances.view");
    return ok(previewOf(templateOf(params.id!)));
  });
  route("PATCH", "/starter-data/:id", ({ params, body }) => {
    need("starter_data.manage", "change a starter data template");
    const current = templateOf(params.id!);
    if (current.builtin) throw new Problem(409, "The built-in sample data template cannot be changed.");
    if (body.revision !== undefined && body.revision !== current.revision)
      throw new Problem(
        409,
        `${current.name} was changed by ${current.changed_by ?? "someone"} meanwhile. Reload it and make your change again.`,
      );
    const { revision: _ignored, ...values } = body;
    const next = {
      ...draftFrom(values, current),
      revision: current.revision + 1,
      changed_at: iso(Date.now()),
      changed_by: ME,
    };
    templates.set(next.id, next);
    record(ME, "starter data template changed", { detail: next.id });
    return ok(templateResource(next), starterMeta());
  });
  route("DELETE", "/starter-data/:id", ({ params }) => {
    need("starter_data.manage", "delete a starter data template");
    const current = templateOf(params.id!);
    if (current.builtin) throw new Problem(409, "The built-in sample data template cannot be deleted.");
    const used = templateResource(current).used_by ?? [];
    if (used.length) throw new Problem(409, `${current.name} is named by ${used.length} rule(s). Change them first.`);
    templates.delete(current.id);
    record(ME, "starter data template deleted", { detail: current.id });
    return none();
  });

  const rulesResource = (project: DemoProject) => {
    const found = rules.get(project.id) ?? { stages: {}, branches: {} };
    let mayChange = true;
    try {
      needInProject(project, "projects.manage", undefined, "read rules");
    } catch {
      mayChange = false;
    }
    return {
      project: project.id,
      stages: Object.fromEntries(STAGES.map((s) => [s, found.stages[s] ?? null])),
      branches: found.branches,
      panel: { policy: String(setting("starter_data_policy") ?? "ask"), template: null, allowed: [] },
      may_change: mayChange,
    };
  };
  route("GET", "/projects/:id/starter-data", ({ params }) => ok(rulesResource(projectOf(params.id!)), starterMeta()));
  route("PUT", "/projects/:id/starter-data", ({ params, body }) => {
    const project = projectOf(params.id!);
    const branch = body.branch ? String(body.branch) : undefined;
    needInProject(project, "projects.manage", branch, "change a starter data rule");
    const rule = body.rule as StarterRule | null;
    if (rule) {
      if (!["ask", "always", "lock"].includes(rule.policy)) throw new Problem(400, "policy: ask, always, lock.");
      if (rule.policy === "lock" && !rule.template)
        throw new Problem(400, 'policy "lock" needs the template every instance gets.');
      for (const id of [...(rule.template ? [rule.template] : []), ...rule.allowed]) templateOf(id);
    }
    const found = rules.get(project.id) ?? { stages: {}, branches: {} };
    const value = rule && {
      ...rule,
      allowed: rule.policy === "lock" ? [] : rule.allowed,
      changed_by: ME,
      changed_at: iso(Date.now()),
    };
    if (branch) {
      if (value) found.branches[branch] = value;
      else delete found.branches[branch];
    } else if (value) found.stages[body.stage as Stage] = value;
    else delete found.stages[body.stage as Stage];
    rules.set(project.id, found);
    record(ME, "starter data rule changed", { detail: `${project.id} ${branch ?? body.stage}` });
    return ok(rulesResource(project), starterMeta());
  });
  route("GET", "/projects/:id/branches/:*branch/starter-data", ({ params }) => {
    const project = projectOf(params.id!);
    const branch = params.branch!;
    const rule = effective(project, branch);
    const pool =
      rule.policy === "lock"
        ? allTemplates().filter((t) => t.id === rule.template)
        : allTemplates().filter((t) => !rule.allowed.length || rule.allowed.includes(t.id));
    return ok({
      project: project.id,
      branch,
      stage: stageOf(project, branch),
      enabled: starterEnabled(),
      policy: rule.policy,
      template: rule.template,
      source: rule.source,
      required: rule.policy !== "ask",
      choices: pool
        .filter((t) => !problemsOf(t).length)
        .map((t) => ({ id: t.id, name: t.name, demo: t.demo, description: t.description })),
    });
  });
}
