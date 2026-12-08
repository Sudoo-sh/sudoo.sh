// Which servers a project's or a Product's instances may go on (PUT /projects/<id>/servers, PUT /products/<id>/servers;
// sales/placement.py). Tick the servers; none ticked means any server. With both a project and a Product pin, only a
// server in both is offered, and the card says so. A region button ticks every server of that region.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { Button } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Checkbox } from "@/components/ui/checkbox";
import { useT } from "@/i18n";
import words from "@/i18n/sales";

interface PinServer {
  id: string;
  name: string;
  region: string;
}

export const usePinServers = () =>
  useQuery({
    queryKey: ["placement", "servers"],
    queryFn: () => api.get<PinServer[]>("/placement/servers"),
    retry: false,
  });

export function ServerPin({
  kind,
  id,
  pinned,
  revision,
  editable,
}: {
  kind: "project" | "product";
  id: string;
  pinned: string[];
  revision?: number;
  editable: boolean;
}) {
  const t = useT(words).pin;
  const all = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const servers = usePinServers().data ?? [];
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>(pinned);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const names = (ids: string[]) => ids.map((one) => servers.find((s) => s.id === one)?.name ?? one);
  const regions = [...new Set(servers.map((s) => s.region).filter(Boolean))];
  const toggle = (one: string, on: boolean) => setPicked(on ? [...picked, one] : picked.filter((x) => x !== one));
  const region = (name: string) => {
    const ids = servers.filter((s) => s.region === name).map((s) => s.id);
    setPicked([...new Set([...picked, ...ids])]);
  };
  const save = async () => {
    setSaving(true);
    try {
      await api.put(`/${kind === "project" ? "projects" : "products"}/${encodeURIComponent(id)}/servers`, {
        servers: picked,
        ...(revision != null ? { revision } : {}),
      });
      await client.invalidateQueries();
      toast("success", t.saved);
      setOpen(false);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setSaving(false);
    }
  };
  return (
    <section className="card" data-tour="server-pin">
      <div className="card-head">
        <h2 className="spacer">{t.title}</h2>
        {editable && (
          <Button
            size="sm"
            onClick={() => {
              setPicked(pinned);
              setProblem(null);
              setOpen(true);
            }}
          >
            {t.edit}
          </Button>
        )}
      </div>
      <div className="card-body stack-sm">
        <p className="small">{pinned.length ? names(pinned).join(", ") : t.any}</p>
        <p className="xsmall faint">{kind === "project" ? t.projectHint : t.productHint}</p>
      </div>
      {open && (
        <Modal
          title={kind === "project" ? t.projectTitle : t.productTitle}
          description={t.text}
          onClose={() => setOpen(false)}
          footer={
            <>
              <Button variant="ghost" onClick={() => setOpen(false)} disabled={saving}>
                {all.common.cancel}
              </Button>
              <Button variant="primary" loading={saving} onClick={() => void save()}>
                {t.save}
              </Button>
            </>
          }
        >
          <div className="stack-sm">
            {servers.map((s) => (
              <label key={s.id} className="pin-row">
                <Checkbox checked={picked.includes(s.id)} onCheckedChange={(on) => toggle(s.id, on === true)} />
                <span>
                  <bdi>{s.name}</bdi>
                  {s.region && (
                    <span className="muted">
                      {" "}
                      · <bdi>{s.region}</bdi>
                    </span>
                  )}
                </span>
              </label>
            ))}
            {regions.length > 1 && (
              <div className="row pin-regions">
                {regions.map((name) => (
                  <Button key={name} size="sm" variant="ghost" onClick={() => region(name)}>
                    {t.region(name)}
                  </Button>
                ))}
                <Button size="sm" variant="ghost" onClick={() => setPicked([])}>
                  {t.clear}
                </Button>
              </div>
            )}
            <p className="xsmall faint">{picked.length ? t.picked(picked.length) : t.any}</p>
            {problem && (
              <p className="small field-error" role="alert">
                {problem}
              </p>
            )}
          </div>
        </Modal>
      )}
    </section>
  );
}
