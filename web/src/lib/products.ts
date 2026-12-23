// What the Products and Starter data pages compute without the server: a product's form and the change it sends, the
// branch a version maps to, and the value kinds of a starter data record. Pure functions, tested in products.test.ts.

import type {
  Product,
  ProductChange,
  ProductsMeta,
  ProductWay,
  StarterDraft,
  StarterRecord,
  StarterTemplate,
  StarterValue,
} from "@/api/products";
import type { Stage } from "@/api/types";

/** The largest logo the server keeps (products.LOGO_MAX). */
export const LOGO_MAX = 96 * 1024;

/** The repository's branch of `version` by PRODUCTS_BRANCH_PATTERN ({version} 19.0, {major} 19), as the server
 *  makes it (addons/folder.expand). */
export const branchFor = (pattern: string, version: string) =>
  pattern.replaceAll("{version}", version).replaceAll("{major}", version.split(".")[0]!.replace(/^saas-/, ""));

/** A product as its form edits it: lists as text, a version's branch "" when it follows the pattern. */
export interface ProductDraft {
  name: string;
  description: string;
  logo: string;
  repository: string;
  path: string;
  modules: string[];
  versions: string[];
  branches: Record<string, string>;
  way: ProductWay;
  stages: Stage[];
  patterns: string[];
}

export function draftOf(product: Product | null, meta: Pick<ProductsMeta, "way" | "versions">): ProductDraft {
  if (!product)
    return {
      name: "",
      description: "",
      logo: "",
      repository: "",
      path: "",
      modules: [],
      versions: meta.versions.slice(-1),
      branches: {},
      way: meta.way,
      stages: [],
      patterns: [],
    };
  return {
    name: product.name,
    description: product.description,
    logo: product.logo,
    repository: product.repository?.full_name ?? "",
    path: product.path,
    modules: [...product.modules],
    versions: [...product.versions],
    branches: { ...product.own_branches },
    way: product.way,
    stages: [...product.scope.stages],
    patterns: [...product.scope.branches],
  };
}

/** What the form sends: everything for a new product; for a change, the fields that differ and the revision it was
 *  made from (the server refuses it when someone else changed the product meanwhile). */
export function changeOf(draft: ProductDraft, product: Product | null): ProductChange {
  const branches = Object.fromEntries(
    draft.versions.filter((v) => (draft.branches[v] ?? "").trim()).map((v) => [v, draft.branches[v]!.trim()]),
  );
  const full: ProductChange = {
    name: draft.name.trim(),
    description: draft.description.trim(),
    logo: draft.logo,
    repository: draft.repository.trim(),
    path: draft.path.trim(),
    modules: draft.modules,
    versions: draft.versions,
    branches,
    way: draft.way,
    scope: { stages: draft.stages, branches: draft.patterns },
  };
  if (!product) return full;
  const before = changeOf(draftOf(product, { way: product.way, versions: [] }), null);
  const changed: ProductChange = { revision: product.revision };
  for (const key of Object.keys(full) as (keyof ProductChange)[])
    if (JSON.stringify(full[key]) !== JSON.stringify(before[key])) Object.assign(changed, { [key]: full[key] });
  return changed;
}

// ---------------------------------------------------------------- starter data

export type ValueKind = "text" | "number" | "bool" | "empty" | "ref" | "xmlid";

/** The kind of a record's value, as the editor shows it. */
export function kindOf(value: StarterValue): ValueKind {
  if (value === null) return "empty";
  if (typeof value === "boolean") return "bool";
  if (typeof value === "number") return "number";
  if (typeof value === "object") return "ref" in value ? "ref" : "xmlid";
  return "text";
}

/** The value as the editor's text box shows it. */
export function textOf(value: StarterValue): string {
  if (value === null) return "";
  if (typeof value === "object") return "ref" in value ? value.ref : value.xmlid;
  return String(value);
}

/** The value of `text` read as `kind` (a number that is not one stays text, for the server to point out). */
export function valueOf(kind: ValueKind, text: string): StarterValue {
  switch (kind) {
    case "empty":
      return null;
    case "bool":
      return text === "true";
    case "number": {
      const number = Number(text);
      return text.trim() !== "" && Number.isFinite(number) ? number : text;
    }
    case "ref":
      return { ref: text.trim() };
    case "xmlid":
      return { xmlid: text.trim() };
    default:
      return text;
  }
}

/** A record's fields in a stable order, for the editor's rows. */
export const fieldsOf = (record: StarterRecord) => Object.entries(record.values);

/** The draft a template's editor starts from. */
export function starterDraftOf(template: StarterTemplate | null): StarterDraft {
  return {
    name: template?.name ?? "",
    description: template?.description ?? "",
    demo: template?.demo ?? false,
    language: template?.language ?? "",
    company: { ...(template?.company ?? {}) },
    modules: [...(template?.modules ?? [])],
    records: (template?.records ?? []).map((r) => ({ ...r, values: { ...r.values } })),
    versions: [...(template?.versions ?? [])],
    content: template?.content ?? "records_and_modules",
    edition: template?.edition ?? "",
  };
}

/** The draft as the API takes it: empty company parts left out. */
export function starterBody(draft: StarterDraft): StarterDraft {
  const company = Object.fromEntries(
    Object.entries(draft.company).filter(([, value]) => typeof value === "string" && value.trim()),
  );
  return {
    ...draft,
    name: draft.name.trim(),
    description: draft.description.trim(),
    language: draft.language.trim(),
    company,
    // a modules-only template has no records, whatever the editor still holds
    records: (draft.content === "modules_only" ? [] : draft.records).map((record) => ({
      model: record.model.trim(),
      values: record.values,
      ...(record.key?.trim() ? { key: record.key.trim() } : {}),
    })),
  };
}

/** The problems of the field at `where` ("records[2].values.name" belongs to record 2). */
export const problemsAt = (problems: { where: string; message: string }[], where: string) =>
  problems.filter((p) => p.where === where || p.where.startsWith(`${where}.`));
