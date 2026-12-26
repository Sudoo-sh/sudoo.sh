// A project's production address (GET /projects/<id>/address, POST .../address/check, PUT .../address;
// web/v1/branch_flows.py), in the project's settings under its name. Renaming a project keeps the address; here it can
// be changed too where the exposure lets the panel choose names. Every check (name, DNS, routing, certificate) runs
// before anything is saved, the risks are listed before the confirmation, and the old address redirects for the days
// the panel's setting says. "Confirm it's you" comes from the shared dialog (api/client.ts) when the server asks.

import { useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, CircleX } from "lucide-react";
import { useState } from "react";
import { api, ApiError, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { AddressChanged, AddressCheck, CheckStatus, ProjectAddress as Address, ProjectDetail } from "@/api/types";
import { Button, Callout, Field, Switch } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/branch-flows";
import { pathPart } from "@/lib/path-part";

const ICON: Record<CheckStatus, typeof CircleCheck> = { ok: CircleCheck, warning: CircleAlert, blocked: CircleX };
const addressKey = (project: string) => ["project", project, "address"] as const;

function Checks({ result }: { result: AddressCheck }) {
  const t = useT(words).address;
  return (
    <ul className="pc-list" data-testid="address-checks">
      {result.checks.map((item) => {
        const Icon = ICON[item.status];
        return (
          <li key={item.key} className="pc-item" data-status={item.status}>
            <Icon className="pc-icon" aria-hidden />
            <div className="pc-body">
              <div className="pc-title">
                <span>{t.checks[item.key]}</span>
                <span className="sr-only">: {t.status[item.status]}</span>
              </div>
              <p className="pc-text">{item.text}</p>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function ProjectAddress({ project }: { project: ProjectDetail }) {
  const t = useT(words).address;
  const toast = useToast();
  const query = useQuery({
    queryKey: addressKey(project.id),
    queryFn: () => api.get<Address>(`/projects/${encodeURIComponent(project.id)}/address`),
    staleTime: 30_000,
    retry: false,
  });
  const found = query.data;
  const [label, setLabel] = useState<string | null>(null);
  const [result, setResult] = useState<AddressCheck | null>(null);
  const [understood, setUnderstood] = useState(false);
  const chosen = (label ?? found?.suggested ?? "").trim().toLowerCase();
  const check = useCall(() =>
    api.post<AddressCheck>(`/projects/${pathPart(project.id)}/address/check`, { label: chosen }),
  );
  const save = useCall(
    () =>
      api.put<AddressChanged>(`/projects/${pathPart(project.id)}/address`, { label: chosen, confirm_production: true }),
    [addressKey(project.id), keys.project(project.id), keys.instances],
  );
  if (!found || found.reason === "off") return null;
  const checked = result && result.url?.split("//")[1]?.split(".")[0] === chosen;
  return (
    <section className="card" aria-label={t.title}>
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <p className="small">
          {t.current}:{" "}
          {found.address ? (
            <a href={found.address} target="_blank" rel="noreferrer" dir="ltr">
              {found.address}
            </a>
          ) : (
            t.none
          )}
        </p>
        {!found.supported ? (
          found.reason && <Callout tone="info">{t.reasons[found.reason]}</Callout>
        ) : found.may ? (
          <>
            <div className="form-grid">
              <Field label={t.newName} hint={t.hint(found.domain ?? "")}>
                <Input
                  dir="ltr"
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={63}
                  value={label ?? found.suggested}
                  onChange={(e) => {
                    setLabel(e.target.value);
                    setResult(null);
                    setUnderstood(false);
                  }}
                />
              </Field>
            </div>
            <div className="row">
              <Button
                loading={check.isPending}
                disabled={!chosen || chosen === found.label}
                onClick={() =>
                  check.mutate(undefined, {
                    onSuccess: setResult,
                    onError: (e) => toast("error", t.notSaved, errorText(e)),
                  })
                }
              >
                {t.check}
              </Button>
            </div>
            {check.isPending && <p className="small muted">{t.checking}</p>}
            {result && checked && <Checks result={result} />}
            {result?.ok && checked && (
              <div className="stack-sm">
                <h3>{t.risksTitle}</h3>
                <ul className="small stack-xs">
                  {t.risks.map((risk) => (
                    <li key={risk}>{risk}</li>
                  ))}
                  <li>{t.redirect(found.redirect_days)}</li>
                </ul>
                <Switch checked={understood} onChange={setUnderstood} label={t.confirm} />
                <div>
                  <Button
                    variant="danger"
                    loading={save.isPending}
                    disabled={!understood}
                    onClick={() =>
                      save.mutate(undefined, {
                        onSuccess: (done) => {
                          toast("success", t.saved, done.address);
                          setLabel(null);
                          setResult(null);
                          setUnderstood(false);
                        },
                        onError: (e) => {
                          const extra = e instanceof ApiError ? e.extra : {};
                          if (Array.isArray(extra.checks))
                            setResult({ ok: false, url: result.url, checks: extra.checks as AddressCheck["checks"] });
                          toast("error", t.notSaved, errorText(e));
                        },
                      })
                    }
                  >
                    {t.save}
                  </Button>
                </div>
              </div>
            )}
          </>
        ) : null}
      </div>
    </section>
  );
}
