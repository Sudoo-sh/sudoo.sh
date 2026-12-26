// A branch's products, on its settings (components/ProjectWorkspace.tsx): the products it has, adding and removing
// one (its leads: projects.manage in the branch), which rebuilds the branch's instances after a backup
// (web/v1/products.py, products/apply.py).

import { useQueryClient } from "@tanstack/react-query";
import { Package, Plus, RotateCcw, X } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { catalogKeys, useBranchProducts, type BranchProducts as Data } from "@/api/products";
import { keys } from "@/api/queries";
import type { Job, ProjectBranch, ProjectDetail } from "@/api/types";
import { Button, Callout, Skeleton, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { useT } from "@/i18n";
import words from "@/i18n/products";
import { pathParts } from "@/lib/path-part";

export function BranchProducts({
  project,
  branch,
  editable,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  editable: boolean;
}) {
  const t = useT(words).branch;
  const p = useT(words).products;
  const st = useT(words).status;
  const toast = useToast();
  const client = useQueryClient();
  const [confirm, askDialog] = useConfirm();
  const { data, isPending, error } = useBranchProducts(project.id, branch.name);
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const base = `/projects/${encodeURIComponent(project.id)}/branches/${pathParts(branch.name)}/products`;
  const instances = branch.instances.length;

  const run = async (call: () => Promise<Data & { jobs: Job[] }>, done: string) => {
    setBusy(true);
    try {
      const answer = await call();
      client.setQueryData(catalogKeys.branchProducts(project.id, branch.name), (found: unknown) => ({
        ...(found as object),
        ...answer,
      }));
      toast("success", done, answer.jobs.length ? t.rebuilding(answer.jobs.length) : undefined);
      setChosen("");
      void client.invalidateQueries({ queryKey: keys.project(project.id) });
      void client.invalidateQueries({ queryKey: catalogKeys.products });
    } catch (failure) {
      toast("error", t.notChanged, errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  const add = async () => {
    const found = data?.available.find((a) => a.id === chosen);
    if (!found || !(await confirm(t.confirmAdd(found.name, branch.name, instances), { action: t.add }))) return;
    await run(() => api.post(base, { product: found.id }), t.added);
  };
  const remove = async (id: string, name: string) => {
    if (!(await confirm(t.confirmRemove(name, branch.name, instances), { action: t.remove, danger: true }))) return;
    await run(() => api.del(`${base}/${encodeURIComponent(id)}`), t.removed);
  };

  if (error) return null; // an older panel without products, or the branch is hidden: nothing to show
  const addable = (data?.available ?? []).filter((a) => !a.refusal);
  return (
    <section className="card" aria-labelledby="branch-products" data-tour="branch-products">
      {askDialog}
      <div className="card-head">
        <Package />
        <h2 id="branch-products" className="spacer">
          {t.title}
        </h2>
        {editable && data?.enabled && !!data.products.length && instances > 0 && (
          <Button
            size="sm"
            variant="ghost"
            icon={<RotateCcw />}
            title={t.applyAgainHint}
            disabled={busy}
            onClick={() => void run(() => api.post(`${base}/apply`), t.applyAgain)}
          >
            {t.applyAgain}
          </Button>
        )}
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {isPending ? (
          <Skeleton height={60} />
        ) : (
          <>
            {!data.enabled && <Callout tone="info">{t.turnedOff}</Callout>}
            {data.products.length ? (
              <ul className="branch-products">
                {data.products.map((product) => (
                  <li key={product.id} className="row">
                    <div className="spacer stack-xs" style={{ minWidth: 0 }}>
                      <span className="small row-wrap">
                        <bdi>{product.name}</bdi>
                        {product.status === "archived" && <Tag>{st.lifecycle.archived}</Tag>}
                        {product.update_available && (
                          <span title={st.newVersionHint}>
                            <Tag tone="accent">{st.newVersion}</Tag>
                          </span>
                        )}
                      </span>
                      <span className="xsmall faint row-wrap">
                        <span className="mono">{t.branchOf(product.repository_branch)}</span>
                        <span aria-hidden>·</span>
                        <span>{p.ways[product.way]}</span>
                        <span aria-hidden>·</span>
                        <span>{p.modules(product.modules.length)}</span>
                      </span>
                      {Object.keys(product.instances).length > 0 && (
                        <span className="row-wrap">
                          {Object.entries(product.instances).map(([name, has]) => (
                            <Tag key={name} tone={has ? "positive" : "caution"}>
                              <bdi className="mono">{name}</bdi>
                              <span aria-hidden>·</span>
                              {has ? t.has : t.waiting}
                            </Tag>
                          ))}
                        </span>
                      )}
                    </div>
                    {editable && data.enabled && (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<X />}
                        disabled={busy}
                        onClick={() => void remove(product.id, product.name)}
                      >
                        {t.remove}
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="small faint">{t.none}</p>
            )}
            {editable && data.enabled ? (
              addable.length > 0 && (
                <div className="row-wrap">
                  <SelectBox value={chosen} onValueChange={setChosen} aria-label={t.choose}>
                    <option value="">{t.choose}</option>
                    {addable.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.name}
                      </option>
                    ))}
                  </SelectBox>
                  <Button icon={<Plus />} disabled={!chosen || busy} loading={busy} onClick={() => void add()}>
                    {t.add}
                  </Button>
                </div>
              )
            ) : (
              <p className="xsmall faint">{t.leadsOnly}</p>
            )}
          </>
        )}
      </div>
    </section>
  );
}
