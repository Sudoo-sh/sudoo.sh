// Settings › Addresses and domains: the guided switch from the quick tunnel to your own domain (Task 101).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Cable } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import type { TunnelSwitch as Switch } from "@/api/types";
import { useCan } from "@/components/Session";
import { Button, Callout, Skeleton, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import words from "@/i18n/tunnel-switch";
import { pathPart } from "@/lib/path-part";

const key = ["tunnel-switch"] as const;
const base = "/settings/tunnel-switch";

export const useTunnelSwitch = () => useQuery({ queryKey: key, queryFn: () => api.get<Switch>(base) });

const address = (value: string | null) =>
  value ? (
    <bdi dir="ltr" className="mono">
      {value.replace(/^https:\/\//, "")}
    </bdi>
  ) : (
    "-"
  );

export function TunnelSwitch() {
  const t = useT(words);
  const { data, isPending } = useTunnelSwitch();
  const can = useCan();
  const toast = useToast();
  const client = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  if (isPending || !data) return <Skeleton height={80} />;
  // only a server on the quick tunnel (or one in the middle of the switch) has anything to move
  if (!["tunnel", "cloudflare-quick"].includes(data.exposure) && data.step === "idle") return null;
  const act = async (action: "start" | "confirm" | "cancel", done: string) => {
    setBusy(action);
    try {
      client.setQueryData(
        key,
        await api.post<Switch>(`${base}/${pathPart(action)}`, action === "confirm" ? { confirm: true } : {}),
      );
      toast("success", done);
      await client.invalidateQueries({ queryKey: ["settings"] });
    } catch (error) {
      toast("error", t.failed, errorText(error));
    } finally {
      setBusy(null);
    }
  };
  const manage = can("settings.manage");
  const rows = [
    { name: t.panel, old: data.panel.current_address, next: data.panel.new_address },
    ...data.instances.map((i) => ({ name: i.name, old: i.current_address, next: i.new_address })),
  ];
  const missing = !data.token_set || data.token_problem ? t.needToken : !data.domain_ok ? t.needDomain : null;
  return (
    <section className="card" data-tour="tunnel-switch">
      <div className="card-head">
        <Cable />
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
        <Tag tone={data.step === "idle" ? undefined : "positive"}>{t.state[data.step]}</Tag>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.help}</p>
        <ol className="small stack-sm">
          {(["save", "start", "check", "confirm"] as const).map((id) => (
            <li key={id}>{t.steps[id]}</li>
          ))}
        </ol>
        {missing && data.step === "idle" && <Callout tone="warning">{missing}</Callout>}
        {data.step === "started" && <Callout tone="info">{t.dashboardNote}</Callout>}
        {data.domain_ok && (
          <table className="table small">
            <thead>
              <tr>
                <th>{t.columns.name}</th>
                <th>{t.columns.old}</th>
                <th>{t.columns.next}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.name}>
                  <td>{row.name}</td>
                  <td>{address(row.old)}</td>
                  <td>{address(row.next)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {data.domain_ok && data.instances.length === 0 && <p className="small muted">{t.none}</p>}
        {data.old_connectors.length > 0 && data.step !== "confirmed" && (
          <p className="small muted">{t.oldConnectors(data.old_connectors.length)}</p>
        )}
        {manage && (
          <div className="row gap-sm">
            {data.step === "idle" && (
              <Button
                variant="primary"
                disabled={!data.can_start}
                loading={busy === "start"}
                onClick={() => act("start", t.started)}
              >
                {t.start}
              </Button>
            )}
            {data.can_confirm && (
              <Button variant="primary" loading={busy === "confirm"} onClick={() => setAsking(true)}>
                {t.confirm}
              </Button>
            )}
            {data.can_cancel && (
              <Button loading={busy === "cancel"} onClick={() => act("cancel", t.cancelled)}>
                {t.cancel}
              </Button>
            )}
          </div>
        )}
      </div>
      {asking && (
        <Modal
          title={t.confirmTitle}
          onClose={() => setAsking(false)}
          footer={
            <>
              <Button onClick={() => setAsking(false)}>{t.back}</Button>
              <Button
                variant="primary"
                onClick={() => {
                  setAsking(false);
                  void act("confirm", t.confirmed);
                }}
              >
                {t.confirm}
              </Button>
            </>
          }
        >
          <p>{t.confirmText}</p>
        </Modal>
      )}
    </section>
  );
}
