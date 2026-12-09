// The devices an account has signed in from (GET/DELETE /account/devices, and /users/<name>/devices for staff with
// accounts.manage; auth/devices.py): browser, system, last seen, Forget per device and Forget all. A forgotten
// device gets the "New sign-in" e-mail again at its next sign-in.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MonitorSmartphone } from "lucide-react";
import { api, errorText } from "@/api/client";
import { Button, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import words from "@/i18n/known-devices";

export interface KnownDevice {
  id: string;
  browser: string;
  system: string;
  last_seen: number;
  current: boolean;
}
interface Listing {
  devices: KnownDevice[];
  when?: "new_device" | "every";
  limit?: number;
}

export function KnownDevices({ path }: { path: string }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const key = ["known-devices", path];
  const list = useQuery({ queryKey: key, queryFn: () => api.get<Listing>(path) });
  const forget = async (id: string | null) => {
    try {
      await api.del(id ? `${path}/${encodeURIComponent(id)}` : path);
      await client.invalidateQueries({ queryKey: key });
      toast("success", id ? t.forgotten : t.allForgotten);
    } catch (e) {
      toast("error", t.notForgotten, errorText(e));
    }
  };
  const data = list.data;
  if (!data) return null;
  return (
    <div className="stack-xs" data-testid="known-devices">
      <div className="row" style={{ alignItems: "flex-start" }}>
        <span className="spacer">
          <span className="t" style={{ fontWeight: 500 }}>
            {t.title}
          </span>
          <br />
          <span className="small muted">{t.text}</span>
          {data.when === "every" && (
            <>
              <br />
              <span className="xsmall faint">{t.everyNote}</span>
            </>
          )}
        </span>
        {data.devices.length > 1 && (
          <Button size="sm" onClick={() => void forget(null)}>
            {t.forgetAll}
          </Button>
        )}
      </div>
      {data.devices.length === 0 && <p className="small muted">{t.none}</p>}
      <ul className="stack-xs">
        {data.devices.map((d) => (
          <li key={d.id} className="row-wrap small" data-testid={`known-device-${d.id}`}>
            <MonitorSmartphone size={14} />
            <bdi dir="ltr" className="spacer">
              {[d.browser, d.system].filter(Boolean).join(" · ") || t.unknown}
            </bdi>
            {d.current && <Tag tone="positive">{t.thisDevice}</Tag>}
            <span className="xsmall muted">
              {t.lastSeen}: <bdi dir="ltr">{new Date(d.last_seen * 1000).toLocaleString()}</bdi>
            </span>
            <Button size="sm" variant="ghost" onClick={() => void forget(d.id)}>
              {t.forget}
            </Button>
          </li>
        ))}
      </ul>
      {data.limit !== undefined && <p className="xsmall faint">{t.limit(data.limit)}</p>}
    </div>
  );
}
