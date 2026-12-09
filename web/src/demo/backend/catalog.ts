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
import { membersOf, projects as projectsById, stageOf, type DemoProject } from "./projects";
import { enterpriseApps } from "./modules";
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
  can: (permission: Permission) => boolean;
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

type DemoProduct = Omit<Product, "used_by">;

/** A picture drawn for the demo (the real panel shows the images of the product's repository). */
/** The sample products' logos and banners (web/src/demo/art/products/, drawn for the demo). */
const PRODUCT_ART = import.meta.glob<string>("../art/products/*.svg", {
  eager: true,
  query: "?url",
  import: "default",
});
const art = (id: string, kind: "icon" | "banner") => PRODUCT_ART[`../art/products/${id}-${kind}.svg`] ?? "";

function picture(width: number, height: number, from: string, to: string, text: string, size: number): string {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${from}"/><stop offset="1" stop-color="${to}"/></linearGradient></defs><rect width="100%" height="100%" fill="url(#g)"/><text x="50%" y="54%" text-anchor="middle" dominant-baseline="middle" font-family="Inter, Arial, sans-serif" font-weight="700" font-size="${size}" fill="#fff" fill-opacity="0.92">${text}</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

function screen(from: string, title: string): string {
  const rows = [0, 1, 2, 3, 4]
    .map(
      (i) =>
        `<rect x="40" y="${120 + i * 70}" width="${520 - i * 40}" height="40" rx="8" fill="#fff" fill-opacity="${0.75 - i * 0.1}"/>`,
    )
    .join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="800" viewBox="0 0 640 520"><rect width="640" height="520" fill="#f4f4f5"/><rect width="640" height="70" fill="${from}"/><text x="40" y="44" font-family="Inter, Arial, sans-serif" font-size="22" font-weight="700" fill="#fff">${title}</text>${rows}</svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

const passed = (versions: string[], own: Record<string, string> = {}, failing: string[] = []) =>
  Object.fromEntries(
    versions.map((v) => [
      v,
      {
        status: failing.includes(v) ? ("failed" as const) : ("passed" as const),
        branch: own[v] ?? v,
        commit: "4f1c2ab9d07e5c3b8a61f0e2d9c4b7a1e5f3c8d2",
        at: iso(OPENED - 3 * DAY),
        checks: failing.includes(v)
          ? [
              { id: "manifest", level: "ok" as const, message: "sudoo-product.yaml follows the format (schema 1)." },
              {
                id: "modules",
                level: "error" as const,
                message: "Modules missing from the branch: fund_capital_calls.",
              },
            ]
          : [
              { id: "manifest", level: "ok" as const, message: "sudoo-product.yaml follows the format (schema 1)." },
              { id: "versions", level: "ok" as const, message: `Odoo ${v} is this branch (${own[v] ?? v}).` },
              { id: "logo", level: "ok" as const, message: "The logo assets/logo.svg is a SVG image." },
              {
                id: "banner",
                level: "ok" as const,
                message: "The banner assets/banner.png is a PNG image of 1600 x 400.",
              },
              { id: "modules", level: "ok" as const, message: "All the modules are in the branch." },
            ],
      },
    ]),
  );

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
  product: null,
  demo: true,
  language: "",
  company: {},
  modules: [],
  records: [],
  versions: [],
  content: "records_and_modules",
  edition: "",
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
    name_ar: "",
    description: "",
    summary_ar: "",
    long_description: "",
    long_description_ar: "",
    author: { name: "Example Integrator", website: "https://integrator.example", email: "support@integrator.example" },
    category: "other",
    tags: [],
    licence: "LGPL-3",
    depends: { products: [], odoo: [] },
    starter_data: [],
    logo: "",
    banner: "",
    screenshots: [],
    from_manifest: true,
    overrides: [],
    checks: {},
    checked: "passed",
    status: "active",
    sales_status: "not_for_sale",
    pricing: null,
    history: [],
    read_at: iso(OPENED - 3 * DAY),
    repository: { full_name: `${OWNER}/odoo-${values.id}`, url: `https://github.com/${OWNER}/odoo-${values.id}` },
    path: "",
    modules: [values.id.replaceAll("-", "_")],
    versions: ["18.0", "19.0"],
    branches: {},
    own_branches: {},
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
      name: "Retail & POS",
      name_ar: "التجزئة ونقاط البيع",
      description: "Run a chain of shops: point of sale, loyalty cards, gift vouchers and stock in every branch.",
      summary_ar: "أدر سلسلة متاجر: نقاط بيع وبطاقات ولاء وقسائم هدايا ومخزون في كل فرع.",
      long_description:
        "## What it adds\n\n- A faster checkout screen for busy shops\n- Loyalty cards with points per riyal\n- Gift vouchers that work in every branch\n\nWorks with Odoo's own Point of Sale.",
      long_description_ar:
        "## ما الذي يضيفه\n\n- شاشة دفع أسرع للمتاجر المزدحمة\n- بطاقات ولاء بنقاط لكل ريال\n- قسائم هدايا تعمل في كل الفروع",
      category: "point_of_sale",
      tags: ["retail", "loyalty", "vouchers"],
      modules: ["retail_pos", "retail_loyalty", "retail_vouchers"],
      versions: ["18.0", "19.0", "20.0"],
      depends: { products: [], odoo: ["point_of_sale"] },
      starter_data: ["retail-pos-shop-demo"],
      logo: art("retail-pos", "icon"),
      banner: art("retail-pos", "banner"),
      screenshots: [screen("#714b67", "Checkout"), screen("#0f766e", "Loyalty cards"), screen("#5f3d56", "Vouchers")],
      checks: passed(["18.0", "19.0", "20.0"]),
      sales_status: "on_sale",
      pricing: {
        currency: "USD",
        terms: { monthly: 49, yearly: 490, lifetime: 1490 },
        update_policy: "follow",
        options: [
          { id: "priority-support", name: "Priority support", kind: "percent", value: 20 },
          { id: "setup", name: "Setup and training", kind: "fixed", value: 300 },
        ],
      },
      history: [
        { field: "status", from: "draft", to: "active", by: "omar", at: (OPENED - 10 * DAY) / 1000, reason: "" },
        {
          field: "sales_status",
          from: "not_for_sale",
          to: "on_sale",
          by: "sara",
          at: (OPENED - 4 * DAY) / 1000,
          reason: "",
        },
      ],
    }),
    product({
      id: "fund-management",
      name: "Fund Management",
      name_ar: "إدارة الصناديق",
      description: "Investors, commitments, capital calls, distributions and the fund's net asset value.",
      summary_ar: "المستثمرون والالتزامات وطلبات رأس المال والتوزيعات وصافي قيمة أصول الصندوق.",
      long_description:
        "## What it adds\n\n- Investors and their commitments per fund\n- Capital calls and distributions, with notices to each investor\n- The net asset value per period and per unit\n\nBuilt on Odoo's Accounting.",
      long_description_ar:
        "## ما الذي يضيفه\n\n- المستثمرون والتزاماتهم في كل صندوق\n- طلبات رأس المال والتوزيعات مع إشعار لكل مستثمر\n- صافي قيمة الأصول لكل فترة ولكل وحدة",
      category: "accounting",
      tags: ["funds", "investors", "nav"],
      modules: ["fund_management", "fund_capital_calls"],
      way: "submodule",
      branches: { "18.0": "18.0", "19.0": "stable-19" },
      own_branches: { "19.0": "stable-19" },
      scope: { stages: ["staging", "production"], branches: [] },
      logo: art("fund-management", "icon"),
      banner: art("fund-management", "banner"),
      checks: passed(["18.0", "19.0"], { "19.0": "stable-19" }, ["18.0"]),
      checked: "failed",
    }),
    product({
      id: "property-management",
      name: "Property Management",
      name_ar: "إدارة الأملاك",
      description: "Buildings, units, tenants, leases, rent collection and maintenance requests.",
      summary_ar: "المباني والوحدات والمستأجرون وعقود الإيجار وتحصيل الإيجار وطلبات الصيانة.",
      long_description:
        "## What it adds\n\n- Buildings and units with their state: let, free or under maintenance\n- Leases with rent schedules, deposits and renewals\n- Maintenance requests from tenants, assigned and followed",
      long_description_ar:
        "## ما الذي يضيفه\n\n- المباني والوحدات وحالتها: مؤجرة أو شاغرة أو قيد الصيانة\n- عقود إيجار بجداول الإيجار والتأمينات والتجديد\n- طلبات الصيانة من المستأجرين مع إسنادها ومتابعتها",
      category: "services",
      tags: ["property", "leases", "rent"],
      modules: ["property_management", "property_leases"],
      path: "addons",
      versions: ["17.0", "18.0", "19.0"],
      author: { name: "Acme Integrators", website: "https://acme.example", email: "help@acme.example" },
      logo: art("property-management", "icon"),
      banner: art("property-management", "banner"),
      screenshots: [screen("#4338ca", "Units")],
      checks: passed(["17.0", "18.0", "19.0"]),
    }),
    product({
      id: "clinic",
      name: "Clinic Management",
      name_ar: "إدارة العيادات",
      description: "Appointments, patient files, doctors' schedules and invoicing for clinics.",
      summary_ar: "المواعيد وملفات المرضى وجداول الأطباء والفوترة للعيادات.",
      category: "services",
      tags: ["clinic", "appointments", "health"],
      modules: ["clinic_appointments", "clinic_patients"],
      versions: ["19.0"],
      status: "draft",
      logo: art("clinic", "icon"),
      banner: art("clinic", "banner"),
      checks: {},
      checked: "unchecked",
    }),
    product({
      id: "school-management",
      name: "School Management",
      name_ar: "إدارة المدارس",
      description: "Students, classes, timetables, attendance and tuition invoices for schools.",
      summary_ar: "الطلاب والصفوف والجداول والحضور وفواتير الرسوم للمدارس.",
      category: "services",
      tags: ["school", "students", "tuition"],
      modules: ["school_management", "school_tuition"],
      versions: ["17.0", "18.0"],
      status: "archived",
      logo: art("school-management", "icon"),
      banner: art("school-management", "banner"),
      checks: passed(["17.0", "18.0"]),
      history: [
        {
          field: "status",
          from: "active",
          to: "archived",
          by: "omar",
          at: (OPENED - 6 * DAY) / 1000,
          reason: "Replaced by a newer school product",
        },
      ],
    }),
  ])
    products.set(found.id, found);
  branchProducts.set("acme-retail", { main: ["retail-pos"] });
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
    stages: {
      development: {
        policy: "ask",
        template: "retail-demo",
        allowed: [],
        changed_by: "omar",
        changed_at: iso(OPENED - 5 * DAY),
      },
      staging: {
        policy: "lock",
        template: "retail-demo",
        allowed: [],
        changed_by: "lena",
        changed_at: iso(OPENED - 2 * DAY),
      },
    },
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
  if (logo && logo !== current?.logo && !/^data:image\/(png|jpeg|webp);base64,/.test(logo))
    throw new Problem(400, "logo: a PNG, JPEG or WebP image (SVG is not accepted).");
  const base: DemoProduct = current ?? {
    ...[...products.values()][0]!,
    name_ar: "",
    summary_ar: "",
    long_description: "",
    long_description_ar: "",
    author: { name: OWNER },
    category: "other",
    tags: [],
    depends: { products: [], odoo: [] },
    starter_data: [],
    banner: "",
    screenshots: [],
    from_manifest: false,
    overrides: [],
    checks: {},
    checked: "unchecked",
    status: "draft",
    sales_status: "not_for_sale",
    pricing: null,
    history: [],
    read_at: null,
  };
  return {
    ...base,
    id: current?.id ?? (slug(name).slice(0, 36) || "product"),
    name,
    description: String(body.description ?? current?.description ?? "").trim(),
    logo,
    repository: { full_name: repository, url: `https://github.com/${repository}` },
    path: String(body.path ?? current?.path ?? "").trim(),
    modules: [...new Set(modules)],
    versions: [...new Set(versions)].sort(),
    own_branches: ownBranches,
    branches: Object.fromEntries([...new Set(versions)].map((v) => [v, ownBranches[v] ?? branchFor(v)])),
    overrides: current?.from_manifest
      ? [
          ...new Set([
            ...(current.overrides ?? []),
            ...Object.keys(body).filter((k) => !["revision", "way", "scope", "repository"].includes(k)),
          ]),
        ]
      : [],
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
      .map(([branch]) => {
        const found = projectsById.get(project);
        return {
          project,
          project_name: found?.name ?? project,
          branch,
          stage: found ? stageOf(found, branch) : ("development" as Stage),
          instances: membersOf(project)
            .filter((i) => i.git.branch === branch)
            .map((i) => i.name),
        };
      }),
  );

/** Markdown as the panel shows it, for the demo's few texts: headings, lists and paragraphs, HTML escaped. */
const markdownHtml = (text: string) =>
  !text.trim()
    ? ""
    : text
        .replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]!)
        .split(/\n{2,}/)
        .map((block) =>
          block.startsWith("## ")
            ? `<h2>${block.slice(3)}</h2>`
            : block.startsWith("- ")
              ? `<ul>${block
                  .split("\n")
                  .map((line) => `<li>${line.slice(2)}</li>`)
                  .join("")}</ul>`
              : `<p>${block}</p>`,
        )
        .join("\n");

export function productResource(product: DemoProduct, detail = false): Product {
  return {
    ...product,
    branches: Object.fromEntries(
      product.versions.map((v) => [v, product.own_branches[v] ?? product.branches[v] ?? branchFor(v)]),
    ),
    used_by: usedBy(product.id),
    ...(detail
      ? {
          description_html: markdownHtml(product.long_description),
          description_html_ar: markdownHtml(product.long_description_ar),
          changelog_html: product.from_manifest
            ? markdownHtml(
                "## 1.2.0\n\n- Faster loading of large lists\n- Arabic labels everywhere\n\n## 1.1.0\n\n- First release on Odoo 19.0",
              )
            : "",
        }
      : {}),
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
  template: Pick<StarterTemplate, "name" | "language" | "company" | "modules" | "records" | "versions"> &
    Partial<Pick<StarterTemplate, "content" | "edition">>,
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
  if (template.content && !["records_and_modules", "modules_only"].includes(template.content))
    add("content", "records_and_modules or modules_only");
  if (template.edition && template.edition !== "enterprise")
    add("edition", 'an empty value (Community) or "enterprise"');
  else if (!template.edition) {
    const found = enterpriseApps(template.modules ?? []);
    if (found.length)
      add(
        "modules",
        `${found.join(", ")} ${found.length === 1 ? "is an Enterprise module and needs" : "are Enterprise modules and need"} an Enterprise template (choose the Enterprise edition)`,
      );
  }
  if (template.content === "modules_only") {
    if (template.records?.length) add("records", "empty: a modules-only template creates no records");
    if (!template.modules?.length)
      add("modules", "at least one module: a modules-only template does nothing without them");
  }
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
  const names = (r: StarterRule | undefined) => !!r && (r.template === template.id || r.allowed.includes(template.id));
  const use = (project: string, where: { stage?: Stage; branch?: string }, r: StarterRule) => ({
    project,
    project_name: projectsById.get(project)?.name ?? project,
    ...where,
    policy: r.policy,
    mandatory: r.template === template.id,
    locked: r.policy === "lock" && r.template === template.id,
    changed_by: r.changed_by ?? null,
    changed_at: r.changed_at ?? null,
  });
  const ruleUses = [...rules.entries()].flatMap(([project, found]) => [
    ...Object.entries(found.stages)
      .filter(([, r]) => names(r))
      .map(([stage, r]) => use(project, { stage: stage as Stage }, r!)),
    ...Object.entries(found.branches)
      .filter(([, r]) => names(r))
      .map(([branch, r]) => use(project, { branch }, r)),
  ]);
  return { ...template, ok, problems, used_by: template.builtin ? [] : used, rules: template.builtin ? [] : ruleUses };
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

export function installCatalog({ route, ok, created, none, need, can, projectOf, needInProject }: Router) {
  const meta = () => ({
    way: String(setting("products_module_way") ?? "linked"),
    way_locked: setting("products_module_way_locked") === true,
    branch_pattern: pattern(),
    versions: VERSIONS,
    max: Number(setting("products_max") ?? 200),
    checks_block_production: setting("products_checks_block_production") !== false,
    may_sell: can("products.sell"),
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
    return ok(
      [...products.values()]
        .filter((p) => p.status !== "draft" || can("products.manage"))
        .sort((a, b) => a.name.localeCompare(b.name))
        .map((p) => productResource(p)),
      meta(),
    );
  });
  const statusChange = (id: string, field: "status" | "sales_status", to: string, reason: string) => {
    const product = productOf(id);
    const from = product[field];
    if (from === to) throw new Problem(409, `${product.name} is ${to.replaceAll("_", " ")} already.`);
    if (field === "status") {
      if ((to === "archived" || to === "draft") && product.sales_status === "on_sale")
        throw new Problem(409, `${product.name} is on sale: pause its sales first.`);
      if (to === "archived" && reason.length < 5)
        throw new Problem(400, "Say why it is archived (a reason of at least 5 characters).");
      if (to === "draft" && usedBy(id).length)
        throw new Problem(409, `${product.name} is on branches: remove it from them before it goes back to draft.`);
      product.status = to as Product["status"];
    } else {
      if (product.status !== "active")
        throw new Problem(409, `Only an active product is sold; ${product.name} is ${product.status}.`);
      if (to === "paused" && reason.length < 5)
        throw new Problem(400, "Say why its sales are paused (a reason of at least 5 characters).");
      if (to === "not_for_sale" && from === "on_sale")
        throw new Problem(409, "Pause the sales first; existing customers keep what they have.");
      if (to === "on_sale" && Object.values(product.checks).some((c) => c.status === "failed"))
        throw new Problem(409, "Every version must pass its checks before it is sold.");
      product.sales_status = to as Product["sales_status"];
    }
    product.history = [...product.history, { field, from, to, by: ME, at: Date.now() / 1000, reason }];
    product.revision += 1;
    record(ME, `product ${field === "status" ? "status" : "sales status"} changed`, {
      detail: `${id}: ${from} -> ${to}`,
    });
    return product;
  };
  route("PUT", "/products/:id/status", ({ params, body }) => {
    need("products.manage", "change a product's status");
    off();
    return ok(
      productResource(
        statusChange(params.id!, "status", String(body.status ?? ""), String(body.reason ?? "").trim()),
        true,
      ),
      meta(),
    );
  });
  route("PUT", "/products/:id/sales", ({ params, body }) => {
    need("products.sell", "change a product's sales status");
    off();
    const product = statusChange(
      params.id!,
      "sales_status",
      String(body.sales_status ?? ""),
      String(body.reason ?? "").trim(),
    );
    if (body.pricing) product.pricing = body.pricing as Product["pricing"];
    if (product.sales_status === "on_sale" && !product.pricing)
      throw new Problem(400, "A product on sale needs its selling options: a price for one term at least.");
    return ok(productResource(product, true), meta());
  });
  route("PUT", "/products/:id/servers", ({ params, body }) => {
    need("products.manage", "pin a product to servers");
    off();
    const product = productOf(params.id!);
    const known = ["main", "eu2", "dub1"];
    if (!Array.isArray(body.servers) || !body.servers.every((s: unknown) => typeof s === "string" && known.includes(s)))
      throw new Problem(400, "servers: a list of server ids of this panel; an empty list means any server.");
    product.pinned_servers = [...new Set(body.servers as string[])];
    product.revision += 1;
    record(ME, "product servers changed", { detail: product.id });
    return ok(productResource(product, true), meta());
  });
  route("PUT", "/products/:id/pricing", ({ params, body }) => {
    need("products.sell", "change a product's selling options");
    off();
    const product = productOf(params.id!);
    const pricing = body.pricing as Product["pricing"];
    if (!pricing || !Object.keys(pricing.terms ?? {}).length)
      throw new Problem(400, "pricing.terms: a price for one or more of monthly, yearly, two_years, lifetime.");
    product.pricing = pricing;
    product.revision += 1;
    product.history = [
      ...product.history,
      { field: "pricing", from: "", to: "", by: ME, at: Date.now() / 1000, reason: "selling options changed" },
    ];
    record(ME, "product selling options changed", { detail: product.id });
    return ok(productResource(product, true), meta());
  });
  route("POST", "/products/:id/refresh", ({ params }) => {
    need("products.manage", "read a product's repository");
    off();
    const product = productOf(params.id!);
    product.read_at = iso(Date.now());
    for (const check of Object.values(product.checks)) check.at = product.read_at;
    record(ME, "product read from its repository", { detail: product.id });
    return ok(productResource(product, true), { ...meta(), warnings: [] });
  });
  route("POST", "/products", ({ body }) => {
    need("products.manage", "create a product");
    off();
    if (body.from_manifest === true) {
      // the demo reads no repository: it makes the product as a manifest of that repository would describe it
      const repository = String(body.repository ?? "").replace(/^https:\/\/github\.com\//, "");
      if (!/^[\w.-]+\/[\w.-]+$/.test(repository))
        throw new Problem(400, "repository: owner/repository, or its GitHub address.");
      const id = slug(repository.split("/")[1]!.replace(/^odoo-/, "")).slice(0, 36);
      if (products.has(id)) throw new Problem(409, `A product ${id} exists already.`);
      const name = id.replaceAll("-", " ").replace(/\b\w/g, (c) => c.toUpperCase());
      const made: DemoProduct = {
        ...checkedProduct({ name, repository, modules: [id.replaceAll("-", "_")], versions: ["19.0"] }),
        from_manifest: true,
        description: "Read from the repository's sudoo-product.yaml.",
        logo: picture(256, 256, "#5f3d56", "#714b67", name.slice(0, 2).toUpperCase(), 96),
        banner: picture(1600, 400, "#5f3d56", "#714b67", name, 120),
        checks: passed(["19.0"]),
        checked: "passed",
        read_at: iso(Date.now()),
      };
      products.set(made.id, made);
      record(ME, "product created", { detail: `${made.id}: ${made.name} (from its repository)` });
      return created(productResource(made, true));
    }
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
    return ok(productResource(productOf(params.id!), true), meta());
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
    return ok(productResource(next, true), meta());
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
          // the demo's Arabic Reports has a newer version read from its repository, not applied yet
          update_available: p.id === "arabic-reports" && members.length > 0,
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
    if (product.status !== "active")
      throw new Problem(409, `${product.name} is ${product.status}: only an active product is added to branches.`);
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
