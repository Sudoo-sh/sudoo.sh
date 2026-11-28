// The Products page: the company's own building blocks (a set of Odoo modules from one of its repositories), defined
// by hand (web/v1/products.py). Everyone who sees instances reads them; administrators (products.manage) define,
// change and delete them. A branch's products are on the branch's settings (components/BranchProducts.tsx).

import { useQueryClient } from "@tanstack/react-query";
import { GitBranch, Package, Pencil, Plus, Trash2, Upload, X } from "lucide-react";
import { useRef, useState, type ChangeEvent } from "react";
import { ApiError, api, errorText } from "@/api/client";
import { catalogKeys, useProducts, type Product, type ProductChange, type ProductsMeta } from "@/api/products";
import type { Stage } from "@/api/types";
import { Page, PageHead, useCan } from "@/components/Shell";
import { STAGE_LABEL } from "@/components/StageTag";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/products";
import { initials } from "@/lib/initials";
import { PRODUCTS_TOUR } from "@/lib/tour";
import { branchFor, draftOf, LOGO_MAX, changeOf, type ProductDraft } from "@/lib/products";

const STAGES: Stage[] = ["production", "staging", "development"];

export function ProductsPage() {
  const t = useT(words).products;
  const can = useCan();
  const manage = can("products.manage");
  const { data, isPending, error, refetch } = useProducts();
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const off = error instanceof ApiError && error.status === 404;
  return (
    <Page>
      <PageHead
        title={t.title}
        tour={PRODUCTS_TOUR}
        actions={
          manage &&
          !off && (
            <Button variant="primary" icon={<Plus />} onClick={() => setEditing("new")} data-tour="products-new">
              {t.new}
            </Button>
          )
        }
      >
        {t.lead}
      </PageHead>
      {!manage && !off && <Callout tone="info">{t.readOnly}</Callout>}
      {isPending ? (
        <div className="grid-3">
          <Skeleton height={180} />
          <Skeleton height={180} />
          <Skeleton height={180} />
        </div>
      ) : off ? (
        <Callout tone="info">{t.turnedOff}</Callout>
      ) : error ? (
        <LoadFailed error={error} onRetry={refetch} />
      ) : !data.items.length ? (
        <div className="card rise" data-tour="products-grid">
          <Empty
            icon={<Package />}
            title={t.none}
            action={
              manage && (
                <Button icon={<Plus />} onClick={() => setEditing("new")}>
                  {t.new}
                </Button>
              )
            }
          >
            {manage ? t.noneText : t.noneReadOnly}
          </Empty>
        </div>
      ) : (
        <div className="grid-3 product-grid" data-tour="products-grid">
          {data.items.map((product) => (
            <ProductCard key={product.id} product={product} onOpen={() => setEditing(product)} manage={manage} />
          ))}
        </div>
      )}
      {editing && data && (
        <ProductDialog
          product={editing === "new" ? null : editing}
          meta={data.meta}
          manage={manage}
          onClose={() => setEditing(null)}
        />
      )}
    </Page>
  );
}

function ProductLogo({ product }: { product: Pick<Product, "logo" | "name"> }) {
  const [first, second] = product.name.split(/\s+/);
  return product.logo ? (
    <img className="product-logo" src={product.logo} alt="" />
  ) : (
    <span className="product-logo" aria-hidden>
      {initials(first, second)}
    </span>
  );
}

function ProductCard({ product, onOpen, manage }: { product: Product; onOpen: () => void; manage: boolean }) {
  const t = useT(words).products;
  const scope = [
    ...product.scope.stages.map((stage) => STAGE_LABEL[stage]),
    ...product.scope.branches.map((pattern) => pattern),
  ];
  return (
    <article className="card rise product-card">
      <div className="card-body stack-sm">
        <div className="row">
          <ProductLogo product={product} />
          <div className="spacer" style={{ minWidth: 0 }}>
            <h2 className="truncate">
              <bdi>{product.name}</bdi>
            </h2>
            <a className="xsmall faint mono" href={product.repository.url} target="_blank" rel="noreferrer">
              {product.repository.full_name}
              {product.path ? `/${product.path}` : ""}
            </a>
          </div>
        </div>
        {product.description && (
          <p className="small muted product-description">
            <bdi>{product.description}</bdi>
          </p>
        )}
        <div className="row-wrap" aria-label={t.versions}>
          {product.versions.map((version) => (
            <Tag key={version} mono icon={<GitBranch />}>
              {version === product.branches[version] ? version : `${version} → ${product.branches[version]}`}
            </Tag>
          ))}
        </div>
        <div className="row-wrap xsmall muted">
          <span>{t.modules(product.modules.length)}</span>
          <span aria-hidden>·</span>
          <span>{t.ways[product.way]}</span>
        </div>
        <span className="xsmall faint">
          <bdi>{scope.length ? scope.join(", ") : t.everywhere}</bdi>
        </span>
      </div>
      <div className="card-foot row">
        <span className="xsmall faint spacer">{t.usedBy(product.used_by?.length ?? 0)}</span>
        <Button size="sm" variant="ghost" icon={manage ? <Pencil /> : undefined} onClick={onOpen}>
          {manage ? t.edit : t.details}
        </Button>
      </div>
    </article>
  );
}

function ProductDialog({
  product,
  meta,
  manage,
  onClose,
}: {
  product: Product | null;
  meta: ProductsMeta;
  manage: boolean;
  onClose: () => void;
}) {
  const t = useT(words).products;
  const f = t.form;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const [confirm, askDialog] = useConfirm();
  const [draft, setDraft] = useState<ProductDraft>(() => draftOf(product, meta));
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const set = (values: Partial<ProductDraft>) => setDraft((found) => ({ ...found, ...values }));
  const versions = [...new Set([...meta.versions, ...draft.versions])].sort();
  const readOnly = !manage;

  const save = async () => {
    setSaving(true);
    setProblem(null);
    const body: ProductChange = changeOf(draft, product);
    try {
      if (product) await api.patch<Product>(`/products/${encodeURIComponent(product.id)}`, body);
      else await api.post<Product>("/products", body);
      toast("success", product ? t.saved : t.created);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
      onClose();
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && /meanwhile/.test(error.detail)) setConflict(true);
      else setProblem(errorText(error));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!product) return;
    const yes = await confirm(t.confirmDelete(product.name), { action: t.delete, danger: true });
    if (!yes) return;
    try {
      await api.del(`/products/${encodeURIComponent(product.id)}`);
      toast("success", t.deleted);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
      onClose();
    } catch (error) {
      toast("error", t.notDeleted, errorText(error));
    }
  };

  const pickLogo = (event: ChangeEvent<HTMLInputElement>) => {
    const chosen = event.target.files?.[0];
    event.target.value = "";
    if (!chosen) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(chosen.type)) return setProblem(f.logoWrongType);
    if (chosen.size > LOGO_MAX) return setProblem(f.logoTooBig);
    const reader = new FileReader();
    reader.onload = () => set({ logo: String(reader.result ?? "") });
    reader.readAsDataURL(chosen);
  };

  return (
    <Modal
      wide
      title={product ? (manage ? t.editTitle(product.name) : t.viewTitle(product.name)) : t.newTitle}
      onClose={onClose}
      footer={
        readOnly ? (
          <Button onClick={onClose}>{c.close}</Button>
        ) : (
          <>
            {product && (
              <Button variant="ghost" icon={<Trash2 />} onClick={() => void remove()} className="me-auto">
                {t.delete}
              </Button>
            )}
            <Button onClick={onClose}>{c.cancel}</Button>
            <Button variant="primary" loading={saving} disabled={!draft.name.trim()} onClick={() => void save()}>
              {product ? c.save : c.create}
            </Button>
          </>
        )
      }
    >
      {askDialog}
      <fieldset className="stack product-form" disabled={readOnly}>
        {conflict && (
          <Callout tone="warning">
            {t.conflict}{" "}
            <Button
              size="sm"
              onClick={() => {
                void client.invalidateQueries({ queryKey: catalogKeys.products });
                onClose();
              }}
            >
              {t.reload}
            </Button>
          </Callout>
        )}
        {problem && <Callout tone="danger">{problem}</Callout>}
        <div className="row product-logo-field">
          <ProductLogo product={{ logo: draft.logo, name: draft.name || "?" }} />
          <div className="stack-sm spacer">
            <span className="small">{f.logo}</span>
            <span className="xsmall faint">{f.logoHint}</span>
          </div>
          {!readOnly && (
            <>
              <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden onChange={pickLogo} />
              <Button size="sm" icon={<Upload />} onClick={() => file.current?.click()}>
                {f.logoChoose}
              </Button>
              {draft.logo && (
                <Button size="sm" variant="ghost" icon={<X />} onClick={() => set({ logo: "" })}>
                  {f.logoRemove}
                </Button>
              )}
            </>
          )}
        </div>
        <div className="grid-2">
          <Field label={f.name}>
            <Input dir="auto" value={draft.name} maxLength={60} onChange={(e) => set({ name: e.target.value })} />
          </Field>
          <Field label={f.repository} hint={f.repositoryHint}>
            <Input
              dir="ltr"
              value={draft.repository}
              placeholder="acme/odoo-crm-plus"
              onChange={(e) => set({ repository: e.target.value })}
            />
          </Field>
        </div>
        <Field label={f.description} hint={f.descriptionHint}>
          <Textarea
            dir="auto"
            rows={2}
            value={draft.description}
            onChange={(e) => set({ description: e.target.value })}
          />
        </Field>
        <div className="grid-2">
          <Field label={f.modules} hint={f.modulesHint}>
            <Input
              dir="ltr"
              value={draft.modules}
              placeholder="crm_plus, crm_plus_reports"
              onChange={(e) => set({ modules: e.target.value })}
            />
          </Field>
          <Field label={f.path} hint={f.pathHint}>
            <Input dir="ltr" value={draft.path} placeholder="addons" onChange={(e) => set({ path: e.target.value })} />
          </Field>
        </div>
        <Field label={f.versions} hint={f.versionsHint}>
          <div className="stack-sm">
            {versions.map((version) => {
              const on = draft.versions.includes(version);
              return (
                <div key={version} className="product-version">
                  <label className="row">
                    <Checkbox
                      checked={on}
                      onCheckedChange={(value) =>
                        set({
                          versions:
                            value === true
                              ? [...draft.versions, version].sort()
                              : draft.versions.filter((v) => v !== version),
                        })
                      }
                    />
                    <span className="mono">{version}</span>
                  </label>
                  {on && (
                    <Input
                      dir="ltr"
                      aria-label={f.branchOf(version)}
                      value={draft.branches[version] ?? ""}
                      placeholder={branchFor(meta.branch_pattern, version)}
                      onChange={(e) => set({ branches: { ...draft.branches, [version]: e.target.value } })}
                    />
                  )}
                  {on && <span className="xsmall faint">{f.branchHint(branchFor(meta.branch_pattern, version))}</span>}
                </div>
              );
            })}
          </div>
        </Field>
        <Field label={f.way} hint={meta.way_locked ? f.wayLocked : t.wayHints[draft.way]}>
          <Segmented
            value={draft.way}
            onChange={(way) => set({ way })}
            options={(["linked", "submodule"] as const).map((value) => ({
              value,
              label: t.ways[value],
              disabled: readOnly || (meta.way_locked && value !== meta.way && value !== product?.way),
            }))}
          />
        </Field>
        <section className="stack-sm">
          <h3 className="small">{f.scope}</h3>
          <Field label={f.scopeStages} hint={f.scopeStagesHint}>
            <div className="row-wrap">
              {STAGES.map((stage) => (
                <label key={stage} className="row">
                  <Checkbox
                    checked={draft.stages.includes(stage)}
                    onCheckedChange={(value) =>
                      set({
                        stages: value === true ? [...draft.stages, stage] : draft.stages.filter((s) => s !== stage),
                      })
                    }
                  />
                  <span className="small">{STAGE_LABEL[stage]}</span>
                </label>
              ))}
            </div>
          </Field>
          <Field label={f.scopeBranches} hint={f.scopeBranchesHint}>
            <Textarea
              dir="ltr"
              rows={2}
              value={draft.patterns}
              placeholder={"main\nrelease/*"}
              onChange={(e) => set({ patterns: e.target.value })}
            />
          </Field>
        </section>
      </fieldset>
    </Modal>
  );
}
