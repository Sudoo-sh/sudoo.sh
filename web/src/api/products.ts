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

export interface Product {
  id: string;
  name: string;
  description: string;
  /** a data: address of a PNG, JPEG or WebP image, or "" */
  logo: string;
  repository: { full_name: string; url: string };
  path: string;
  modules: string[];
  versions: string[];
  /** the repository's branch of each version: the product's own, else PRODUCTS_BRANCH_PATTERN's */
  branches: Record<string, string>;
  own_branches: Record<string, string>;
  way: ProductWay;
  scope: ProductScope;
  revision: number;
  created_at: string | null;
  created_by: string | null;
  changed_at: string | null;
  changed_by: string | null;
  used_by?: { project: string; branch: string }[];
}

export interface ProductsMeta {
  way: ProductWay;
  way_locked: boolean;
  branch_pattern: string;
  versions: string[];
  max: number;
}

/** What POST /products and PATCH /products/<id> take. */
export interface ProductChange {
  name?: string;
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
  ok: boolean;
  problems: StarterProblem[];
  revision: number;
  created_at: string | null;
  created_by: string | null;
  changed_at: string | null;
  changed_by: string | null;
  used_by?: string[];
}

export type StarterDraft = Pick<
  StarterTemplate,
  "name" | "description" | "demo" | "language" | "company" | "modules" | "records" | "versions"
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
