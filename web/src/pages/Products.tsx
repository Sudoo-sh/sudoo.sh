// Products, presented like an app store: the catalog of every product of the company, with where each is installed
// (across projects and servers), and a product's own page with its banner, description, screenshots, modules,
// versions and their checks, dependencies, changelog and the branches it is on (web/v1/products.py). Everyone who
// sees instances reads them; administrators (products.manage) define, change and update them; a project's leads
// (projects.manage there) add them to branches and remove them.

import { useQueryClient } from "@tanstack/react-query";
import { useOdoo } from "@/lib/odoo";
import { SalesOnHold } from "@/components/SalesNav";
import {
  ArrowLeft,
  BadgeCheck,
  CircleAlert,
  CircleDashed,
  ExternalLink,
  GitBranch,
  Mail,
  Package,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  TriangleAlert,
  Upload,
  X,
} from "lucide-react";
import { useMemo, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, errorText } from "@/api/client";
import {
  catalogKeys,
  useProduct,
  useProducts,
  type CheckStatus,
  type Pricing,
  type Product,
  type ProductChange,
  type ProductsMeta,
} from "@/api/products";
import { useProject, useProjects } from "@/api/queries";
import type { Stage } from "@/api/types";
import { Page, PageHead, useCan } from "@/components/Shell";
import { ServerPin } from "@/components/ServerPin";
import { STAGE_LABEL, StageTag } from "@/components/StageTag";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { ChipsInput, SearchSelect } from "@/components/app/pickers";
import { SelectBox } from "@/components/app/select";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useLocale, useT, words as currentWords } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/products";
import { ago } from "@/lib/format";
import { initials } from "@/lib/initials";
import { pathParts } from "@/lib/path-part";
import { branchFor, changeOf, draftOf, LOGO_MAX, type ProductDraft } from "@/lib/products";
import { currencies } from "@/lib/world";
import { PRODUCT_TOUR, PRODUCTS_TOUR } from "@/lib/tour";

const STAGES: Stage[] = ["production", "staging", "development"];
const ALL = "";

/** The product's name and short description in the language shown (the manifest's Arabic when there is one). */
function useShown(product: Product) {
  const arabic = useLocale() === "ar";
  return {
    name: (arabic && product.name_ar) || product.name,
    summary: (arabic && product.summary_ar) || product.description,
    html: (arabic && product.description_html_ar) || product.description_html || "",
  };
}

const CHECK_ICON: Record<CheckStatus, ReactNode> = {
  passed: <BadgeCheck />,
  warning: <TriangleAlert />,
  failed: <CircleAlert />,
  unchecked: <CircleDashed />,
};
const CHECK_TONE = { passed: "positive", warning: "caution", failed: "negative", unchecked: undefined } as const;

export function CheckTag({ status }: { status: CheckStatus }) {
  const t = useT(words).catalog;
  return (
    <Tag tone={CHECK_TONE[status]} icon={CHECK_ICON[status]}>
      {t.checked[status]}
    </Tag>
  );
}

// ---------------------------------------------------------------- the catalog

export function ProductsPage() {
  const t = useT(words).products;
  const k = useT(words).catalog;
  const can = useCan();
  const manage = can("products.manage");
  const { data, isPending, error, refetch } = useProducts();
  const { data: projectList } = useProjects();
  const [creating, setCreating] = useState<"hand" | "repository" | null>(null);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState(ALL);
  const [version, setVersion] = useState(ALL);
  const [project, setProject] = useState(ALL);
  const [lifecycle, setLifecycle] = useState("not_archived");
  const [sales, setSales] = useState(ALL);
  const st = useT(words).status;
  const off = error instanceof ApiError && error.status === 404;
  const items = data?.items ?? [];
  const categories = [...new Set(items.map((p) => p.category).filter(Boolean))].sort();
  const versions = [...new Set(items.flatMap((p) => p.versions))].sort();
  const shownProjects = (projectList?.projects ?? []).filter((p) =>
    items.some((item) => item.used_by.some((u) => u.project === p.id)),
  );
  const needle = query.trim().toLowerCase();
  const found = items.filter(
    (p) =>
      (!needle ||
        [p.name, p.name_ar, p.description, p.summary_ar, p.author.name ?? "", ...p.tags, ...p.modules]
          .join(" ")
          .toLowerCase()
          .includes(needle)) &&
      (!category || p.category === category) &&
      (!version || p.versions.includes(version)) &&
      (!project || p.used_by.some((u) => u.project === project)) &&
      (lifecycle === ALL || (lifecycle === "not_archived" ? p.status !== "archived" : p.status === lifecycle)) &&
      (!sales || p.sales_status === sales),
  );
  const filtered = !!(needle || category || version || project || sales || lifecycle !== "not_archived");
  return (
    <Page wide>
      <PageHead
        title={t.title}
        tour={PRODUCTS_TOUR}
        actions={
          manage &&
          !off && (
            <div className="row-wrap" data-tour="products-new">
              <Button icon={<Plus />} onClick={() => setCreating("hand")}>
                {k.newByHand}
              </Button>
              <Button variant="primary" icon={<GitBranch />} onClick={() => setCreating("repository")}>
                {k.newFromRepository}
              </Button>
            </div>
          )
        }
      >
        {t.lead}
      </PageHead>
      <SalesOnHold />
      {!manage && !off && <Callout tone="info">{t.readOnly}</Callout>}
      {isPending ? (
        <div className="store-grid">
          <Skeleton height={300} />
          <Skeleton height={300} />
          <Skeleton height={300} />
        </div>
      ) : off ? (
        <Callout tone="info">{t.turnedOff}</Callout>
      ) : error ? (
        <LoadFailed error={error} onRetry={refetch} />
      ) : !items.length ? (
        <div className="card rise" data-tour="products-grid">
          <Empty
            icon={<Package />}
            title={t.none}
            action={
              manage && (
                <Button icon={<GitBranch />} onClick={() => setCreating("repository")}>
                  {k.newFromRepository}
                </Button>
              )
            }
          >
            {manage ? t.noneText : t.noneReadOnly}
          </Empty>
        </div>
      ) : (
        <>
          <div className="store-filters" role="search" data-tour="products-filters">
            <div className="store-search">
              <Search aria-hidden />
              <Input
                type="search"
                dir="auto"
                value={query}
                placeholder={k.search}
                aria-label={k.search}
                style={{ paddingInlineStart: 34 }}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <SelectBox value={category} onValueChange={setCategory} aria-label={k.allCategories}>
              <option value={ALL}>{k.allCategories}</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {k.categories[c] ?? c}
                </option>
              ))}
            </SelectBox>
            <SelectBox value={version} onValueChange={setVersion} aria-label={k.allVersions}>
              <option value={ALL}>{k.allVersions}</option>
              {versions.map((v) => (
                <option key={v} value={v}>
                  Odoo {v}
                </option>
              ))}
            </SelectBox>
            <SelectBox value={lifecycle} onValueChange={setLifecycle} aria-label={st.filterLifecycle}>
              <option value="not_archived">{st.notArchived}</option>
              {(["active", "draft", "archived"] as const).map((s) => (
                <option key={s} value={s}>
                  {st.lifecycle[s]}
                </option>
              ))}
              <option value={ALL}>{st.all}</option>
            </SelectBox>
            <SelectBox value={sales} onValueChange={setSales} aria-label={st.filterSales}>
              <option value={ALL}>{st.anySales}</option>
              {(["on_sale", "paused", "not_for_sale"] as const).map((s) => (
                <option key={s} value={s}>
                  {st.sales[s]}
                </option>
              ))}
            </SelectBox>
            <SelectBox value={project} onValueChange={setProject} aria-label={k.allProjects}>
              <option value={ALL}>{k.allProjects}</option>
              {shownProjects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </SelectBox>
          </div>
          {found.length ? (
            <div className="store-grid" data-tour="products-grid">
              {found.map((product) => (
                <ProductCard key={product.id} product={product} />
              ))}
            </div>
          ) : (
            <div className="card">
              <Empty
                icon={<Search />}
                title={k.noMatch}
                action={
                  filtered && (
                    <Button
                      onClick={() => {
                        setQuery("");
                        setCategory(ALL);
                        setVersion(ALL);
                        setProject(ALL);
                        setLifecycle("not_archived");
                        setSales(ALL);
                      }}
                    >
                      {k.clear}
                    </Button>
                  )
                }
              />
            </div>
          )}
        </>
      )}
      {creating === "hand" && data && (
        <ProductDialog product={null} meta={data.meta} manage onClose={() => setCreating(null)} />
      )}
      {creating === "repository" && <FromRepositoryDialog onClose={() => setCreating(null)} />}
    </Page>
  );
}

function ProductLogo({ product, size = 48 }: { product: Pick<Product, "logo" | "name">; size?: number }) {
  const [first, second] = product.name.split(/\s+/);
  return product.logo ? (
    <img className="product-logo" src={product.logo} alt="" style={{ width: size, height: size }} />
  ) : (
    <span className="product-logo" aria-hidden style={{ width: size, height: size }}>
      {initials(first, second)}
    </span>
  );
}

function Banner({ product, tall }: { product: Pick<Product, "banner" | "name">; tall?: boolean }) {
  return (
    <div className={`product-banner${tall ? " tall" : ""}`} aria-hidden>
      {product.banner && <img src={product.banner} alt="" />}
    </div>
  );
}

export function StatusTags({ product }: { product: Pick<Product, "status" | "sales_status"> }) {
  const st = useT(words).status;
  const { offered } = useOdoo();
  return (
    <>
      {product.status !== "active" && (
        <Tag tone={product.status === "draft" ? "accent" : undefined}>{st.lifecycle[product.status]}</Tag>
      )}
      {product.sales_status !== "not_for_sale" && (
        <Tag tone={offered && product.sales_status === "on_sale" ? "positive" : "caution"}>
          {st.sales[offered ? product.sales_status : "paused"]}
        </Tag>
      )}
    </>
  );
}

function ProductCard({ product }: { product: Product }) {
  const k = useT(words).catalog;
  const shown = useShown(product);
  return (
    <article className="card rise store-card" data-status={product.status}>
      <Link to={`/products/${encodeURIComponent(product.id)}`} viewTransition className="store-card-link">
        <Banner product={product} />
        <span className="store-card-badges">
          <StatusTags product={product} />
        </span>
        <div className="store-card-body">
          <div className="store-card-title">
            <ProductLogo product={product} />
            <div className="spacer" style={{ minWidth: 0 }}>
              <h2 className="truncate">
                <bdi>{shown.name}</bdi>
              </h2>
              {product.author.name && (
                <p className="xsmall faint truncate">
                  <bdi>{k.by(product.author.name)}</bdi>
                </p>
              )}
            </div>
          </div>
          <p className="small muted store-summary">
            <bdi>{shown.summary}</bdi>
          </p>
          <div className="row-wrap">
            {product.versions.map((v) => (
              <Tag key={v} mono>
                {v}
              </Tag>
            ))}
            {product.category && <Tag>{k.categories[product.category] ?? product.category}</Tag>}
          </div>
        </div>
      </Link>
      <div className="card-foot row">
        <span className="xsmall faint spacer">{k.installedOn(product.used_by.length)}</span>
        <CheckTag status={product.checked} />
      </div>
    </article>
  );
}

function FromRepositoryDialog({ onClose }: { onClose: () => void }) {
  const k = useT(words).catalog;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [repository, setRepository] = useState("");
  const [branch, setBranch] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const read = async () => {
    setBusy(true);
    setProblem(null);
    try {
      const made = await api.post<Product>("/products", {
        from_manifest: true,
        repository: repository.trim(),
        ...(branch.trim() ? { branch: branch.trim() } : {}),
      });
      toast("success", currentWords(words).products.created);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
      onClose();
      void navigate(`/products/${encodeURIComponent(made.id)}`);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={k.fromRepoTitle}
      description={k.fromRepoText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" loading={busy} disabled={!repository.trim()} onClick={() => void read()}>
            {k.read}
          </Button>
        </>
      }
    >
      <div className="stack">
        {problem && <Callout tone="danger">{problem}</Callout>}
        <Field label={k.repository} hint={k.repositoryHint}>
          <Input
            dir="ltr"
            autoFocus
            value={repository}
            placeholder="acme/odoo-crm-plus"
            onChange={(e) => setRepository(e.target.value)}
          />
        </Field>
        <Field label={k.branch} hint={k.branchHint}>
          <Input dir="ltr" value={branch} placeholder="19.0" onChange={(e) => setBranch(e.target.value)} />
        </Field>
        <a className="small" href="/help/docs/PRODUCT_MANIFEST.md" target="_blank" rel="noreferrer">
          {k.manifestLink}
        </a>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- a product's page

export function ProductPage() {
  const { id = "" } = useParams();
  const t = useT(words).detail;
  const p = useT(words).products;
  const k = useT(words).catalog;
  const can = useCan();
  const manage = can("products.manage");
  const toast = useToast();
  const client = useQueryClient();
  const { data, isPending, error, refetch } = useProduct(id);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [updating, setUpdating] = useState(false);
  const [confirm, askDialog] = useConfirm();
  if (isPending)
    return (
      <Page wide>
        <Skeleton height={220} />
        <Skeleton height={400} />
      </Page>
    );
  if (error || !data)
    return (
      <Page wide>
        <BackLink />
        {error instanceof ApiError && error.status === 404 ? (
          <Callout tone="warning">{t.notFound}</Callout>
        ) : (
          <LoadFailed error={error} onRetry={refetch} />
        )}
      </Page>
    );
  const { product, meta } = data;
  const update = async () => {
    setUpdating(true);
    try {
      await api.post(`/products/${encodeURIComponent(product.id)}/refresh`);
      toast("success", t.updated);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
    } catch (failure) {
      toast("error", t.notUpdated, errorText(failure));
    } finally {
      setUpdating(false);
    }
  };
  const remove = async (project: string, branch: string) => {
    if (!(await confirm(currentWords(words).branch.confirmRemove(product.name, branch, 1), { danger: true }))) return;
    try {
      await api.del(
        `/projects/${encodeURIComponent(project)}/branches/${pathParts(branch)}/products/${encodeURIComponent(product.id)}`,
      );
      toast("success", currentWords(words).branch.removed);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
    } catch (failure) {
      toast("error", currentWords(words).branch.notChanged, errorText(failure));
    }
  };
  return (
    <Page wide>
      {askDialog}
      <BackLink />
      <PageHead title={<ProductTitle product={product} />} tour={PRODUCT_TOUR}>
        {product.author.name ? k.by(product.author.name) : null}
      </PageHead>
      <ProductHead product={product} />
      <div className="product-panes">
        <aside className="product-side stack" aria-label={t.actions} data-tour="product-side">
          <section className="card">
            <div className="card-body stack-sm">
              {manage && (
                <div className="stack-sm" data-tour="product-actions">
                  <Button
                    variant="primary"
                    block
                    icon={<RefreshCw />}
                    loading={updating}
                    disabled={!product.from_manifest}
                    onClick={() => void update()}
                  >
                    {t.update}
                  </Button>
                  <Button block icon={<Pencil />} onClick={() => setEditing(true)}>
                    {t.edit}
                  </Button>
                </div>
              )}
              <Button block icon={<Plus />} disabled={product.status !== "active"} onClick={() => setAdding(true)}>
                {t.addToBranch}
              </Button>
              <p className="xsmall faint">{product.read_at ? t.readAt(ago(product.read_at)) : t.neverRead}</p>
            </div>
          </section>
          <StatusCard product={product} />
          <SalesCard product={product} meta={meta} />
          <section className="card" aria-labelledby="product-facts">
            <div className="card-body stack-sm product-facts">
              <h2 id="product-facts" className="sr-only">
                {t.description}
              </h2>
              <Fact label={t.author}>
                <bdi>{product.author.name ?? "—"}</bdi>
                <span className="row-wrap">
                  {product.author.website && (
                    <a href={product.author.website} target="_blank" rel="noreferrer" className="xsmall">
                      <ExternalLink size={12} /> {t.website}
                    </a>
                  )}
                  {product.author.email && (
                    <a href={`mailto:${product.author.email}`} className="xsmall">
                      <Mail size={12} /> {t.support}
                    </a>
                  )}
                </span>
              </Fact>
              {product.repository && (
                <Fact label={t.repository}>
                  <a className="mono xsmall" href={product.repository.url} target="_blank" rel="noreferrer">
                    {product.repository.full_name}
                  </a>
                </Fact>
              )}
              {product.category && <Fact label={t.category}>{k.categories[product.category] ?? product.category}</Fact>}
              {product.licence && <Fact label={t.licence}>{product.licence}</Fact>}
              <Fact label={t.way}>{p.ways[product.way]}</Fact>
              {product.tags.length > 0 && (
                <div className="row-wrap">
                  {product.tags.map((tag) => (
                    <Tag key={tag}>{tag}</Tag>
                  ))}
                </div>
              )}
              {product.overrides.length > 0 && (
                <p className="xsmall faint">
                  {t.setByHand}: <span className="mono">{product.overrides.join(", ")}</span>
                </p>
              )}
            </div>
          </section>
          <section className="card" aria-labelledby="product-installed" data-tour="product-installed">
            <div className="card-head">
              <h2 id="product-installed" className="spacer">
                {t.installedOn}
              </h2>
            </div>
            <div className="card-body">
              {product.used_by.length ? (
                <ul className="product-installs">
                  {product.used_by.map((use) => (
                    <li key={`${use.project}/${use.branch}`} className="row">
                      <div className="spacer stack-xs" style={{ minWidth: 0 }}>
                        <Link
                          className="small"
                          to={`/projects/${encodeURIComponent(use.project)}/branches/${encodeURIComponent(use.branch)}/branch-settings`}
                          viewTransition
                        >
                          <bdi>{use.project_name}</bdi> · <bdi className="mono">{use.branch}</bdi>
                        </Link>
                        <span className="row-wrap xsmall faint">
                          <StageTag stage={use.stage} />
                          {t.instances(use.instances.length)}
                        </span>
                      </div>
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<X />}
                        aria-label={t.removeFrom(use.branch)}
                        title={t.removeFrom(use.branch)}
                        onClick={() => void remove(use.project, use.branch)}
                      />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="small faint">{t.noInstalls}</p>
              )}
            </div>
          </section>
        </aside>
        <div className="product-main stack">
          <ProductBody product={product} meta={meta} />
        </div>
      </div>
      {editing && <ProductDialog product={product} meta={meta} manage onClose={() => setEditing(false)} />}
      {adding && <AddToBranchDialog product={product} onClose={() => setAdding(false)} />}
    </Page>
  );
}

function BackLink() {
  const t = useT(words).detail;
  return (
    <Link to="/products" viewTransition className="back-link small">
      <ArrowLeft className="flip-rtl" size={16} /> {t.back}
    </Link>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="product-fact">
      <span className="xsmall faint">{label}</span>
      <span className="small">{children}</span>
    </div>
  );
}

function ProductTitle({ product }: { product: Product }) {
  return <bdi>{useShown(product).name}</bdi>;
}

function ProductHead({ product }: { product: Product }) {
  const shown = useShown(product);
  return (
    <header className="product-head card" data-tour="product-head">
      <Banner product={product} tall />
      <div className="product-head-body">
        <ProductLogo product={product} size={88} />
        <div className="spacer stack-xs" style={{ minWidth: 0 }}>
          <p className="product-summary">
            <bdi>{shown.summary}</bdi>
          </p>
          <div className="row-wrap">
            <StatusTags product={product} />
            <CheckTag status={product.checked} />
            {product.versions.map((v) => (
              <Tag key={v} mono>
                {v}
              </Tag>
            ))}
          </div>
        </div>
      </div>
    </header>
  );
}

function ProductBody({ product, meta }: { product: Product; meta: ProductsMeta }) {
  const t = useT(words).detail;
  const shown = useShown(product);
  const [open, setOpen] = useState<string | null>(null);
  const can = useCan();
  const versions = product.versions;
  return (
    <>
      {shown.html && (
        <section className="card" aria-labelledby="product-about">
          <div className="card-head">
            <h2 id="product-about">{t.description}</h2>
          </div>
          {/* Markdown rendered on the server with every raw HTML tag escaped and only web and e-mail links kept */}
          <div className="card-body prose product-prose" dangerouslySetInnerHTML={{ __html: shown.html }} />
        </section>
      )}
      {product.screenshots.length > 0 && (
        <section className="card" aria-labelledby="product-shots">
          <div className="card-head">
            <h2 id="product-shots">{t.screenshots}</h2>
          </div>
          <div className="card-body product-gallery" tabIndex={0} aria-label={t.screenshots}>
            {product.screenshots.map((src, i) => (
              <a key={src} href={src} target="_blank" rel="noreferrer">
                <img src={src} alt={t.screenshotN(i + 1)} loading="lazy" />
              </a>
            ))}
          </div>
        </section>
      )}
      <ServerPin
        kind="product"
        id={product.id}
        pinned={product.pinned_servers ?? []}
        revision={product.revision}
        editable={can("products.manage")}
      />
      <section className="card" aria-labelledby="product-versions" data-tour="product-versions">
        <div className="card-head">
          <h2 id="product-versions" className="spacer">
            {t.versions}
          </h2>
        </div>
        <div className="card-body stack-sm">
          {meta.checks_block_production && <p className="xsmall faint">{t.checksBlock}</p>}
          <ul className="product-versions">
            {versions.map((version) => {
              const found = product.checks[version];
              const status = found?.status ?? "unchecked";
              return (
                <li key={version}>
                  <button
                    type="button"
                    className="row product-version-row"
                    aria-expanded={open === version}
                    onClick={() => setOpen(open === version ? null : version)}
                  >
                    <span className="mono small">Odoo {version}</span>
                    <span className="xsmall faint row">
                      <GitBranch size={12} /> <bdi className="mono">{product.branches[version]}</bdi>
                    </span>
                    <span className="spacer" />
                    {found?.at && <span className="xsmall faint">{t.checkedAt(ago(found.at))}</span>}
                    <CheckTag status={status} />
                  </button>
                  {open === version && found && (
                    <ul className="product-checks" aria-label={t.checksOf(version)}>
                      {found.checks.map((check, i) => (
                        <li key={i} data-level={check.level}>
                          {check.level === "error" ? (
                            <CircleAlert size={14} />
                          ) : check.level === "warning" ? (
                            <TriangleAlert size={14} />
                          ) : (
                            <BadgeCheck size={14} />
                          )}
                          <span className="xsmall">{check.message}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      </section>
      <div className="grid-2">
        <section className="card" aria-labelledby="product-modules">
          <div className="card-head">
            <h2 id="product-modules">{t.modules}</h2>
          </div>
          <div className="card-body row-wrap">
            {product.modules.map((m) => (
              <Tag key={m} mono>
                {m}
              </Tag>
            ))}
          </div>
        </section>
        <section className="card" aria-labelledby="product-depends">
          <div className="card-head">
            <h2 id="product-depends">{t.dependencies}</h2>
          </div>
          <div className="card-body stack-sm">
            <Fact label={t.dependsProducts}>
              {product.depends.products?.length ? (
                <span className="row-wrap">
                  {product.depends.products.map((d) => (
                    <Link key={d} to={`/products/${encodeURIComponent(d)}`} viewTransition className="mono xsmall">
                      {d}
                    </Link>
                  ))}
                </span>
              ) : (
                t.none
              )}
            </Fact>
            <Fact label={t.dependsOdoo}>
              {product.depends.odoo?.length ? (
                <span className="mono xsmall">{product.depends.odoo.join(", ")}</span>
              ) : (
                t.none
              )}
            </Fact>
            {product.starter_data.length > 0 && (
              <Fact label={t.starterData}>
                <span className="row-wrap">
                  {product.starter_data.map((s) => (
                    <Link key={s} to={`/starter-data/${encodeURIComponent(s)}`} viewTransition className="mono xsmall">
                      {s}
                    </Link>
                  ))}
                </span>
              </Fact>
            )}
          </div>
        </section>
      </div>
      {product.changelog_html && (
        <section className="card" aria-labelledby="product-changes">
          <div className="card-head">
            <h2 id="product-changes">{t.changelog}</h2>
          </div>
          <div
            className="card-body prose product-prose product-changelog"
            dangerouslySetInnerHTML={{ __html: product.changelog_html }}
          />
        </section>
      )}
    </>
  );
}

function AddToBranchDialog({ product, onClose }: { product: Product; onClose: () => void }) {
  const t = useT(words).detail;
  const b = useT(words).branch;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const { data: list } = useProjects();
  const [projectId, setProjectId] = useState("");
  const { data: detail } = useProject(projectId || "-");
  const [branch, setBranch] = useState("");
  const [busy, setBusy] = useState(false);
  const branches = useMemo(() => (projectId ? (detail?.project.branches_list ?? []) : []), [projectId, detail]);
  const add = async () => {
    setBusy(true);
    try {
      const answer = await api.post<{ warnings?: string[] }>(
        `/projects/${encodeURIComponent(projectId)}/branches/${pathParts(branch)}/products`,
        { product: product.id },
      );
      toast("success", t.added, answer.warnings?.join(" ") || undefined);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
      onClose();
    } catch (failure) {
      toast("error", t.notAdded, errorText(failure));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t.addToBranch}
      description={b.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" icon={<Plus />} loading={busy} disabled={!branch} onClick={() => void add()}>
            {t.add}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.project}>
          <SelectBox
            value={projectId}
            onValueChange={(value) => {
              setProjectId(value);
              setBranch("");
            }}
          >
            <option value="">{t.chooseProject}</option>
            {(list?.projects ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </SelectBox>
        </Field>
        <Field label={useT(words).detail.branch}>
          <SelectBox value={branch} onValueChange={setBranch} disabled={!projectId} dir="ltr">
            <option value="">{t.chooseBranch}</option>
            {branches.map((found) => (
              <option key={found.name} value={found.name}>
                {found.name} · {STAGE_LABEL[found.stage]}
              </option>
            ))}
          </SelectBox>
        </Field>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- its statuses and its sales

type StatusAction = {
  label: string;
  body: { status?: string; sales_status?: string };
  reason?: boolean;
  danger?: boolean;
};

function History({ product }: { product: Product }) {
  const st = useT(words).status;
  if (!product.history.length) return null;
  const word = (field: string, value: string) =>
    field === "status" ? (st.lifecycle[value] ?? value) : field === "sales_status" ? (st.sales[value] ?? value) : "";
  return (
    <details className="product-history">
      <summary className="xsmall">{st.history}</summary>
      <ol className="xsmall">
        {[...product.history].reverse().map((h, i) => (
          <li key={i}>
            <span>
              {h.field === "pricing" ? st.pricingChanged : st.historyEntry(word(h.field, h.from), word(h.field, h.to))}
            </span>{" "}
            <span className="faint">
              <bdi>{h.by}</bdi> · {ago(h.at * 1000)}
            </span>
            {h.reason && h.field !== "pricing" && (
              <span className="faint">
                {" "}
                · <bdi>{h.reason}</bdi>
              </span>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}

function StatusCard({ product }: { product: Product }) {
  const st = useT(words).status;
  const can = useCan();
  const [acting, setActing] = useState<StatusAction | null>(null);
  const actions: StatusAction[] = can("products.manage")
    ? [
        ...(product.status !== "active" ? [{ label: st.makeActive, body: { status: "active" } }] : []),
        ...(product.status !== "draft" ? [{ label: st.backToDraft, body: { status: "draft" } }] : []),
        ...(product.status !== "archived"
          ? [{ label: st.archive, body: { status: "archived" }, reason: true, danger: true }]
          : []),
      ]
    : [];
  return (
    <section className="card" aria-labelledby="product-status" data-tour="product-status">
      <div className="card-head">
        <h2 id="product-status" className="spacer">
          {st.title}
        </h2>
        <Tag tone={product.status === "draft" ? "accent" : undefined}>{st.lifecycle[product.status]}</Tag>
      </div>
      <div className="card-body stack-sm">
        <p className="xsmall muted">{st.lifecycleHints[product.status]}</p>
        {actions.length > 0 && (
          <div className="row-wrap">
            {actions.map((action) => (
              <Button key={action.label} size="sm" onClick={() => setActing(action)}>
                {action.label}
              </Button>
            ))}
          </div>
        )}
        <History product={product} />
      </div>
      {acting && <StatusDialog product={product} action={acting} onClose={() => setActing(null)} />}
    </section>
  );
}

function SalesCard({ product, meta }: { product: Product; meta: ProductsMeta }) {
  const st = useT(words).status;
  const can = useCan();
  const [acting, setActing] = useState<StatusAction | null>(null);
  const [pricing, setPricing] = useState(false);
  const priced = !!product.pricing;
  const { offered } = useOdoo(); // off: the store shows what is on sale as paused, and nothing is put on sale
  const shown = !offered && product.sales_status === "on_sale" ? "paused" : product.sales_status;
  const actions: StatusAction[] =
    meta.may_sell && product.status === "active"
      ? product.sales_status === "on_sale"
        ? [{ label: st.pause, body: { sales_status: "paused" }, reason: true, danger: true }]
        : product.sales_status === "paused"
          ? [
              { label: st.resume, body: { sales_status: "on_sale" } },
              { label: st.stop, body: { sales_status: "not_for_sale" } },
            ]
          : [{ label: st.putOnSale, body: { sales_status: "on_sale" } }]
      : [];
  if (!can("products.sell") && product.sales_status === "not_for_sale" && !priced) return null;
  return (
    <section className="card" aria-labelledby="product-sales" data-tour="product-sales">
      <div className="card-head">
        <h2 id="product-sales" className="spacer">
          {st.salesTitle}
        </h2>
        <Tag tone={shown === "on_sale" ? "positive" : shown === "paused" ? "caution" : undefined}>
          {st.sales[shown]}
        </Tag>
      </div>
      <div className="card-body stack-sm">
        <p className="xsmall muted">{shown === product.sales_status ? st.salesHints[shown] : st.salesOnHold}</p>
        {product.pricing ? (
          <PricingSummary pricing={product.pricing} />
        ) : (
          <p className="xsmall faint">{st.noPricing}</p>
        )}
        {meta.may_sell ? (
          <div className="row-wrap">
            <Button size="sm" onClick={() => setPricing(true)}>
              {st.editPricing}
            </Button>
            {actions.map((action) => (
              <Button
                key={action.label}
                size="sm"
                variant={action.body.sales_status === "on_sale" ? "primary" : "default"}
                disabled={action.body.sales_status === "on_sale" && (!priced || !offered)}
                onClick={() => setActing(action)}
              >
                {action.label}
              </Button>
            ))}
          </div>
        ) : (
          can("products.sell") && <p className="xsmall faint">{st.salesOnlyPartner}</p>
        )}
      </div>
      {acting && <StatusDialog product={product} action={acting} onClose={() => setActing(null)} />}
      {pricing && <PricingDialog product={product} onClose={() => setPricing(false)} />}
    </section>
  );
}

function money(amount: number, currency: string, locale: string) {
  try {
    return new Intl.NumberFormat(locale === "ar" ? "ar-u-nu-latn" : "en", { style: "currency", currency }).format(
      amount,
    );
  } catch {
    return `${amount} ${currency}`;
  }
}

function PricingSummary({ pricing }: { pricing: Pricing }) {
  const st = useT(words).status;
  const locale = useLocale();
  return (
    <div className="stack-xs pricing-summary">
      <ul className="pricing-terms">
        {TERMS.filter((term) => pricing.terms[term] !== undefined).map((term) => (
          <li key={term} className="row">
            <span className="small spacer">{st.terms[term]}</span>
            <span className="small tabular">{money(pricing.terms[term]!, pricing.currency, locale)}</span>
          </li>
        ))}
      </ul>
      <p className="xsmall muted">{st.policies[pricing.update_policy]}</p>
      {pricing.options.length > 0 && (
        <ul className="pricing-options xsmall">
          {pricing.options.map((option) => (
            <li key={option.id} className="row">
              <bdi className="spacer">{option.name}</bdi>
              <span className="tabular">
                {option.kind === "percent"
                  ? st.percentOfBase(option.value)
                  : money(option.value, pricing.currency, locale)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

const TERMS = ["monthly", "yearly", "two_years", "lifetime"] as const;

type OptionDraft = { id: string; name: string; kind: "percent" | "fixed"; value: string };

function PricingDialog({ product, onClose }: { product: Product; onClose: () => void }) {
  const st = useT(words).status;
  const c = useT(common).common;
  const locale = useLocale();
  const toast = useToast();
  const client = useQueryClient();
  const currencyChoices = useMemo(() => currencies(locale), [locale]);
  const start = product.pricing;
  const [currency, setCurrency] = useState(start?.currency ?? "USD");
  const [terms, setTerms] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(start?.terms ?? {}).map(([k, v]) => [k, String(v)])),
  );
  const [policy, setPolicy] = useState<"current" | "follow">(start?.update_policy ?? "follow");
  const [options, setOptions] = useState<OptionDraft[]>(
    (start?.options ?? []).map((o) => ({ ...o, value: String(o.value) })),
  );
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const chosen = Object.entries(terms).filter(([, v]) => v.trim() !== "");
  const save = async () => {
    setBusy(true);
    setProblem(null);
    try {
      await api.put(`/products/${encodeURIComponent(product.id)}/pricing`, {
        pricing: {
          currency,
          terms: Object.fromEntries(chosen.map(([k, v]) => [k, Number(v)])),
          update_policy: policy,
          options: options.map((o) => ({ ...o, id: o.id || slugOf(o.name), value: Number(o.value) })),
        },
        revision: product.revision,
      });
      toast("success", st.pricingSaved);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
      onClose();
    } catch (failure) {
      setProblem(errorText(failure));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      wide
      title={st.pricingTitle}
      description={st.pricingText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" loading={busy} disabled={!chosen.length} onClick={() => void save()}>
            {c.save}
          </Button>
        </>
      }
    >
      <div className="stack">
        {problem && <Callout tone="danger">{problem}</Callout>}
        <Field label={st.currency}>
          <SearchSelect value={currency} options={currencyChoices} onChange={setCurrency} />
        </Field>
        <Field label={st.termsTitle} hint={st.termsHint}>
          <div className="grid-2">
            {TERMS.map((term) => (
              <label key={term} className="pricing-term-field">
                <span className="small">{st.terms[term]}</span>
                <Input
                  dir="ltr"
                  inputMode="decimal"
                  aria-label={st.terms[term]}
                  placeholder="—"
                  value={terms[term] ?? ""}
                  onChange={(e) => setTerms({ ...terms, [term]: e.target.value })}
                />
              </label>
            ))}
          </div>
        </Field>
        <Field label={st.policyTitle}>
          <Segmented
            value={policy}
            onChange={setPolicy}
            options={(["follow", "current"] as const).map((value) => ({ value, label: st.policies[value]! }))}
          />
        </Field>
        <section className="stack-sm">
          <div className="row">
            <h3 className="small spacer">{st.optionsTitle}</h3>
            <Button
              size="sm"
              icon={<Plus />}
              onClick={() => setOptions([...options, { id: "", name: "", kind: "percent", value: "" }])}
            >
              {st.addOption}
            </Button>
          </div>
          {options.length === 0 && <p className="xsmall faint">{st.noOptions}</p>}
          {options.map((option, index) => (
            <div key={index} className="pricing-option">
              <Input
                dir="auto"
                aria-label={st.optionName}
                placeholder={st.optionName}
                value={option.name}
                onChange={(e) => setOptions(options.map((o, i) => (i === index ? { ...o, name: e.target.value } : o)))}
              />
              <Segmented
                value={option.kind}
                onChange={(kind) => setOptions(options.map((o, i) => (i === index ? { ...o, kind } : o)))}
                options={[
                  { value: "percent", label: st.percent },
                  { value: "fixed", label: st.fixed },
                ]}
              />
              <Input
                dir="ltr"
                inputMode="decimal"
                aria-label={st.optionValue}
                placeholder={option.kind === "percent" ? "20" : "10"}
                value={option.value}
                onChange={(e) => setOptions(options.map((o, i) => (i === index ? { ...o, value: e.target.value } : o)))}
              />
              <Button
                size="sm"
                variant="ghost"
                icon={<Trash2 />}
                aria-label={st.removeOption}
                onClick={() => setOptions(options.filter((_, i) => i !== index))}
              />
            </div>
          ))}
        </section>
      </div>
    </Modal>
  );
}

const slugOf = (name: string) =>
  name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40) || `option-${Math.random().toString(36).slice(2, 8)}`;

function StatusDialog({ product, action, onClose }: { product: Product; action: StatusAction; onClose: () => void }) {
  const st = useT(words).status;
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const sales = "sales_status" in action.body;
  const send = async () => {
    setBusy(true);
    setProblem(null);
    try {
      await api.put(`/products/${encodeURIComponent(product.id)}/${sales ? "sales" : "status"}`, {
        ...action.body,
        ...(reason.trim() ? { reason: reason.trim() } : {}),
        revision: product.revision,
      });
      toast("success", st.changed);
      await client.invalidateQueries({ queryKey: catalogKeys.products });
      onClose();
    } catch (failure) {
      setProblem(errorText(failure));
    } finally {
      setBusy(false);
    }
  };
  const hint = sales ? st.salesHints[action.body.sales_status!] : st.lifecycleHints[action.body.status!];
  return (
    <Modal
      title={st.confirmTitle(action.label)}
      description={hint}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant={action.danger ? "danger" : "primary"}
            loading={busy}
            disabled={action.reason && reason.trim().length < 5}
            onClick={() => void send()}
          >
            {action.label}
          </Button>
        </>
      }
    >
      <div className="stack">
        {problem && <Callout tone="danger">{problem}</Callout>}
        <Field label={st.reason} hint={action.reason ? st.reasonNeeded : st.reasonHint}>
          <Textarea dir="auto" rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- defining a product by hand, and its overrides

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
            <ChipsInput
              label={f.modules}
              mono
              values={draft.modules}
              valid={(name) => /^[a-z0-9][a-z0-9_]{0,63}$/.test(name)}
              placeholder="crm_plus"
              disabled={readOnly}
              onChange={(modules) => set({ modules })}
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
            <ChipsInput
              label={f.scopeBranches}
              mono
              values={draft.patterns}
              valid={(pattern) => /^[A-Za-z0-9_*][A-Za-z0-9._/*-]{0,99}$/.test(pattern) && !pattern.includes("..")}
              placeholder="release/*"
              disabled={readOnly}
              onChange={(patterns) => set({ patterns })}
            />
          </Field>
        </section>
      </fieldset>
    </Modal>
  );
}
