import { Plus, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import { salesKeys, useBrand, usePeople, useSales, type Layer, type LayerKind } from "@/api/sales";
import { Page, PageHead } from "@/components/Shell";
import { PeoplePicker } from "@/components/PeoplePicker";
import { Button, Field, Segmented } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/sales";

export function ApprovalLayersPage() {
  const t = useT(words).orders;
  return (
    <Page>
      <PageHead title={t.sellingSettings} actions={<BackToOrders />} />
      <LayersCard />
    </Page>
  );
}

export function CompanySettingsPage() {
  const t = useT(words).orders;
  return (
    <Page>
      <PageHead title={t.companySettings} actions={<BackToOrders />} />
      <BrandCard />
    </Page>
  );
}

function BackToOrders() {
  const t = useT(words).orders;
  return (
    <Button asChild>
      <Link to="/orders">{t.title}</Link>
    </Button>
  );
}

function LayersCard() {
  const t = useT(words).orders.layers;
  const all = useT(words);
  const toast = useToast();
  const { data } = useSales();
  const [draft, setDraft] = useState<Layer[] | null>(null);
  const { data: people } = usePeople(true);
  const layers = draft ?? data?.layers ?? [];
  const save = useCall(() => api.put<Layer[]>("/sales/layers", { layers }), [salesKeys.overview, salesKeys.orders]);
  const change = (index: number, patch: Partial<Layer>) =>
    setDraft(layers.map((layer, i) => (i === index ? { ...layer, ...patch } : layer)));
  return (
    <section className="card rise" data-tour="orders-layers">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        {layers.map((layer, index) => (
          <div className="sales-layer" key={index}>
            <span className="sales-layer-step tabular">{index + 1}</span>
            <Field label={t.name}>
              <Input dir="auto" value={layer.name} onChange={(e) => change(index, { name: e.target.value })} />
            </Field>
            <Field label={t.kind}>
              <Segmented
                value={layer.kind}
                onChange={(kind: LayerKind) => change(index, { kind })}
                options={(["finance", "technical"] as const).map((value) => ({
                  value,
                  label: all.orders.kinds[value],
                }))}
              />
            </Field>
            <Field label={all.common.members}>
              <PeoplePicker
                value={layer.members}
                onChange={(members) => change(index, { members })}
                people={people ?? []}
                label={`${all.common.members}: ${layer.name}`}
                placeholder={all.common.picker.search}
                removeLabel={all.common.picker.remove}
                noneLabel={all.common.picker.none}
              />
            </Field>
            <Button
              variant="ghost"
              size="sm"
              icon={<Trash2 />}
              aria-label={t.remove}
              disabled={layers.length <= 2}
              onClick={() => setDraft(layers.filter((_, i) => i !== index))}
            />
          </div>
        ))}
        <div className="row">
          <Button
            icon={<Plus />}
            size="sm"
            disabled={layers.length >= 6}
            onClick={() =>
              setDraft([...layers, { id: `layer-${layers.length + 1}`, name: "", kind: "technical", members: [] }])
            }
          >
            {t.add}
          </Button>
          <span className="spacer" />
          <Button
            variant="primary"
            disabled={!draft}
            loading={save.isPending}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: () => {
                  setDraft(null);
                  toast("success", all.common.saved);
                },
                onError: (e) => toast("error", all.common.notSaved, errorText(e)),
              })
            }
          >
            {all.common.save}
          </Button>
        </div>
      </div>
    </section>
  );
}

function BrandCard() {
  const t = useT(words).orders.brand;
  const all = useT(words);
  const toast = useToast();
  const { data } = useBrand(true);
  const [name, setName] = useState<string | null>(null);
  const save = useCall((body: object) => api.put("/company/brand", body), [salesKeys.brand]);
  const done = {
    onSuccess: () => {
      setName(null);
      toast("success", all.common.saved);
    },
    onError: (e: unknown) => toast("error", all.common.notSaved, errorText(e)),
  };
  const upload = (file: File | undefined) => {
    if (!file) return;
    if (file.size > 40 * 1024) {
      toast("error", t.tooBig);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => save.mutate({ logo: String(reader.result).split(",")[1] ?? "" }, done);
    reader.readAsDataURL(file);
  };
  return (
    <section className="card rise">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        <div className="row-wrap" style={{ alignItems: "flex-end", gap: 12 }}>
          <Field label={t.name} className="spacer">
            <Input dir="auto" value={name ?? data?.name ?? ""} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Button disabled={name === null} loading={save.isPending} onClick={() => save.mutate({ name }, done)}>
            {all.common.save}
          </Button>
        </div>
        <div className="row-wrap" style={{ gap: 12 }}>
          <span className="sales-logo">
            {data?.logo_url ? <img src={data.logo_url} alt={t.logo} /> : <span className="faint">{t.logo}</span>}
          </span>
          <Button asChild size="sm">
            <label>
              <Upload /> {t.choose}
              <input type="file" accept="image/png,image/jpeg" hidden onChange={(e) => upload(e.target.files?.[0])} />
            </label>
          </Button>
          {data?.logo && (
            <Button
              size="sm"
              variant="ghost"
              icon={<Trash2 />}
              onClick={() => save.mutate({ remove_logo: true }, done)}
            >
              {t.remove}
            </Button>
          )}
        </div>
      </div>
    </section>
  );
}
