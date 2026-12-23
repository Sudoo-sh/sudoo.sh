// Products and starter data (docs/PANEL_API.md, "Products" and "Starter data"): their documents and the queries the
// pages use. Kept apart from types.ts and queries.ts so the two features stay in one place.

import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import type { Stage } from "./types";

export type ProductWay = "linked" | "submodule";

export interface ProductScope {
  stages: Stage[];
  branches: string[];
}

export type Lifecycle = "draft" | "active" | "archived";
export type SalesStatus = "not_for_sale" | "on_sale" | "paused";
export type Term = "monthly" | "yearly" | "two_years" | "lifetime";
/** A product's selling options (spec section 2): a price per term, the update policy, priced options. */
export interface Pricing {
  currency: string;
  terms: Partial<Record<Term, number>>;
  update_policy: "current" | "follow";
  options: { id: string; name: string; kind: "percent" | "fixed"; value: number }[];
}
export interface StatusChange {
  field: "status" | "sales_status" | "pricing";
  from: string;
  to: string;
  by: string;
  at: number;
  reason: string;
}

export type CheckStatus = "passed" | "warning" | "failed" | "unchecked";

export interface VersionCheck {
  status: CheckStatus;
  branch: string;
  commit: string;
  at: string | null;
  checks: { id: string; level: "ok" | "warning" | "error"; message: string }[];
}

export interface ProductInstall {
  project: string;
  project_name: string;
  branch: string;
  stage: Stage;
  instances: string[];
}

export interface Product {
  id: string;
  name: string;
  name_ar: string;
  /** the short description (the manifest's summary) */
  description: string;
  summary_ar: string;
  long_description: string;
  long_description_ar: string;
  author: { name?: string; website?: string; email?: string };
  category: string;
  tags: string[];
  licence: string;
  depends: { products?: string[]; odoo?: string[] };
  starter_data: string[];
  banner: string;
  screenshots: string[];
  from_manifest: boolean;
  /** fields set by hand on top of the manifest */
  overrides: string[];
  checks: Record<string, VersionCheck>;
  checked: CheckStatus;
  status: Lifecycle;
  sales_status: SalesStatus;
  pricing: Pricing | null;
  history: StatusChange[];
  read_at: string | null;
  description_html?: string;
  description_html_ar?: string;
  changelog_html?: string;
  /** a data: address of a PNG, JPEG or WebP image, or "" */
  logo: string;
  /** null: in no project, and not for this person (REPOSITORIES_WITHOUT_PROJECT) */
  repository: { full_name: string; url: string } | null;
  path: string;
  modules: string[];
  versions: string[];
  /** the repository's branch of each version: the product's own, else PRODUCTS_BRANCH_PATTERN's */
  branches: Record<string, string>;
  own_branches: Record<string, string>;
  way: ProductWay;
  scope: ProductScope;
  /** the servers its instances may go on (sales/placement.py); empty: any */
  pinned_servers?: string[];
  revision: number;
  created_at: string | null;
  created_by: string | null;
  changed_at: string | null;
  changed_by: string | null;
  used_by: ProductInstall[];
}

export interface ProductsMeta {
  way: ProductWay;
  way_locked: boolean;
  branch_pattern: string;
  versions: string[];
  max: number;
  checks_block_production: boolean;
  may_sell: boolean;
  warnings?: string[];
}

/** What POST /products and PATCH /products/<id> take. */
export interface ProductChange {
  from_manifest?: boolean;
  branch?: string;
  name?: string | null;
  description?: string;
  logo?: string;
  repository?: string;
  path?: string;
  modules?: string[];
  versions?: string[];
  branches?: Record<string, string>;
  way?: ProductWay;
  scope?: ProductScope;
  revision?: number;
}

export interface BranchProduct extends Product {
  repository_branch: string;
  /** each instance of the branch on this server: whether it has the product now */
  instances: Record<string, boolean>;
  /** a newer version was read from its repository and is not applied yet ("Apply again" takes it) */
  update_available: boolean;
}

export interface BranchProducts {
  project: string;
  branch: string;
  stage: Stage;
  odoo_version: string;
  products: BranchProduct[];
  available: { id: string; name: string; refusal: string | null }[];
  changed_by: string | null;
  changed_at: string | null;
}

export type StarterValue = string | number | boolean | null | { ref: string } | { xmlid: string };

export interface StarterRecord {
  model: string;
  values: Record<string, StarterValue>;
  key?: string;
}

export type StarterContent = "records_and_modules" | "modules_only";
export type StarterEdition = "" | "enterprise";

export interface StarterTemplate {
  id: string;
  name: string;
  description: string;
  builtin: boolean;
  demo: boolean;
  language: string;
  company: { name?: string; country?: string; currency?: string };
  modules: string[];
  records: StarterRecord[];
  versions: string[];
  /** records_and_modules (default), or modules_only: installs the modules and creates no records */
  content: StarterContent;
  /** "" Community (fits every instance), or enterprise (Enterprise instances only) */
  edition: StarterEdition;
  ok: boolean;
  problems: StarterProblem[];
  /** a template a product offers (its slug), changed by reading the product again */
  product: string | null;
  rules?: StarterRuleUse[];
  revision: number;
  created_at: string | null;
  created_by: string | null;
  changed_at: string | null;
  changed_by: string | null;
  used_by?: string[];
}

export interface StarterRuleUse {
  project: string;
  project_name: string;
  stage?: Stage;
  branch?: string;
  policy: StarterPolicy;
  mandatory: boolean;
  locked: boolean;
  changed_by: string | null;
  changed_at: string | null;
}

export const useStarterTemplate = (id: string, enabled = true) =>
  useQuery({
    queryKey: [...catalogKeys.starter, id],
    queryFn: () => api.get<StarterTemplate>(`/starter-data/${encodeURIComponent(id)}`),
    enabled,
  });

export type StarterDraft = Pick<
  StarterTemplate,
  "name" | "description" | "demo" | "language" | "company" | "modules" | "records" | "versions" | "content" | "edition"
>;

export interface StarterProblem {
  where: string;
  message: string;
}

export type StarterStep =
  | { kind: "demo" }
  | { kind: "modules"; modules: string[] }
  | { kind: "language"; language: string }
  | { kind: "company"; name?: string; country?: string; currency?: string }
  | { kind: "records"; count: number };

export interface StarterPreview {
  ok: boolean;
  problems: StarterProblem[];
  steps: StarterStep[];
  models: Record<string, number>;
}

export interface StarterMeta {
  enabled: boolean;
  policy: "ask" | "always";
  max_records: number;
  max_templates: number;
}

export type StarterPolicy = "ask" | "always" | "lock";

export interface StarterRule {
  policy: StarterPolicy;
  template: string | null;
  allowed: string[];
  changed_by?: string | null;
  changed_at?: string | null;
}

export interface StarterRules {
  project: string;
  stages: Record<Stage, StarterRule | null>;
  branches: Record<string, StarterRule>;
  panel: StarterRule;
  may_change: boolean;
}

export interface StarterChoices {
  project: string;
  branch: string;
  stage: Stage;
  enabled: boolean;
  policy: StarterPolicy;
  template: string | null;
  source: "branch" | "stage" | "panel";
  required: boolean;
  choices: { id: string; name: string; demo: boolean; description: string }[];
}

export const catalogKeys = {
  products: ["products"] as const,
  branchProducts: (project: string, branch: string) => ["products", "branch", project, branch] as const,
  starter: ["starter-data"] as const,
  rules: (project: string) => ["starter-data", "rules", project] as const,
  choices: (project: string, branch: string) => ["starter-data", "choices", project, branch] as const,
};

/** A branch's part of a project's path, each segment of its name encoded ("feature/x" stays two segments). */
export const branchSegment = (branch: string) => branch.split("/").map(encodeURIComponent).join("/");

export const useProducts = () =>
  useQuery({
    queryKey: catalogKeys.products,
    queryFn: async () => {
      const answer = await api.page<Product[]>("/products");
      return { items: answer.data, meta: answer.meta as unknown as ProductsMeta };
    },
    retry: false,
  });

export const useProduct = (id: string) =>
  useQuery({
    queryKey: [...catalogKeys.products, id],
    queryFn: async () => {
      const answer = await api.page<Product>(`/products/${encodeURIComponent(id)}`);
      return { product: answer.data, meta: answer.meta as unknown as ProductsMeta };
    },
    retry: false,
  });

export const useBranchProducts = (project: string, branch: string) =>
  useQuery({
    queryKey: catalogKeys.branchProducts(project, branch),
    queryFn: async () => {
      const answer = await api.page<BranchProducts>(
        `/projects/${encodeURIComponent(project)}/branches/${branchSegment(branch)}/products`,
      );
      return { ...answer.data, enabled: answer.meta?.enabled !== false };
    },
  });

export const useStarterTemplates = () =>
  useQuery({
    queryKey: catalogKeys.starter,
    queryFn: async () => {
      const answer = await api.page<StarterTemplate[]>("/starter-data");
      return { items: answer.data, meta: answer.meta as unknown as StarterMeta };
    },
  });

export const useStarterRules = (project: string) =>
  useQuery({
    queryKey: catalogKeys.rules(project),
    queryFn: () => api.get<StarterRules>(`/projects/${encodeURIComponent(project)}/starter-data`),
  });

export const useStarterChoices = (project: string, branch: string, enabled = true) =>
  useQuery({
    queryKey: catalogKeys.choices(project, branch),
    queryFn: () =>
      api.get<StarterChoices>(
        `/projects/${encodeURIComponent(project)}/branches/${branchSegment(branch)}/starter-data`,
      ),
    enabled,
  });
