// Recovery (src/sudoo/web/v1/recovery.py): the restore preview shown in the restore dialogs, and the Verified
// recovery card of a production instance (its restore tests).

import { useQuery } from "@tanstack/react-query";
import { CircleCheck, CircleX, ShieldCheck } from "lucide-react";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { Instance, RestorePreview, RestoreTests } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/readiness";
import { ago, bytes, dateTime, fullDateTime } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { serverReason } from "@/lib/server-reasons";
import { Button, Callout, Loading } from "./app/basics";
import { useToast } from "./app/overlay";

const previewKey = (name: string, file: string | null) => ["restore-preview", name, file] as const;
const testsKey = (name: string) => ["restore-tests", name] as const;

/** What restoring `file` (the latest backup when null) replaces, and whether the server has room for it. */
export function RestorePreviewPanel({ instance, file }: { instance: string; file: string | null }) {
  const t = useT(words).preview;
  const { data, error } = useQuery({
    queryKey: previewKey(instance, file),
    queryFn: () =>
      api.get<RestorePreview>(
        `/instances/${pathPart(instance)}/restore-preview${file ? `?file=${encodeURIComponent(file)}` : ""}`,
      ),
    staleTime: 30_000,
  });
  if (error) return null; // the restore dialog still works; the panel only adds what it could read
  if (!data) return <Loading height={60} label={t.loading} />;
  const { backup, current, modules, preflight } = data;
  const size = (a: number | null, b: number | null) =>
    a == null && b == null ? t.unknown : bytes((a ?? 0) + (b ?? 0));
  return (
    <div className="stack restore-preview">
      <h3 className="small">{t.title}</h3>
      <dl className="dl small">
        <dt>{t.taken}</dt>
        <dd>{dateTime(backup.created)}</dd>
        <dt>{t.version}</dt>
        <dd dir="ltr">
          {backup.version ?? t.unknown} → {current.version ?? t.unknown}
        </dd>
        <dt>{t.database}</dt>
        <dd>
          {t.backup}: {size(backup.database_bytes, null)} · {t.now}: {size(current.database_bytes, null)}
        </dd>
        <dt>{t.files}</dt>
        <dd>
          {t.backup}: {size(backup.files_bytes, null)} · {t.now}: {size(current.files_bytes, null)}
        </dd>
        <dt>{t.modules}</dt>
        <dd>
          {t.backup}: {backup.module_count ?? t.unknown} · {t.now}: {current.module_count ?? t.unknown}
        </dd>
      </dl>
      {modules && (modules.added.length > 0 || modules.removed.length > 0) && (
        <ul className="small muted">
          {modules.added.length > 0 && <li>{t.added(modules.added.length)}</li>}
          {modules.removed.length > 0 && <li>{t.removed(modules.removed.length)}</li>}
        </ul>
      )}
      {preflight.ok ? (
        <Callout tone="success">
          <b>{t.fits}</b> {t.space(bytes(preflight.needed_bytes), bytes(preflight.free_disk_bytes))}
        </Callout>
      ) : (
        <Callout tone={preflight.enforced ? "danger" : "warning"}>
          <b>{t.refused}</b>{" "}
          {preflight.needed_bytes > preflight.free_disk_bytes &&
            t.noDisk(bytes(preflight.needed_bytes), bytes(preflight.free_disk_bytes))}{" "}
          {preflight.free_memory_bytes != null &&
            preflight.min_memory_bytes > 0 &&
            preflight.free_memory_bytes < preflight.min_memory_bytes &&
            t.noMemory(bytes(preflight.min_memory_bytes), bytes(preflight.free_memory_bytes))}{" "}
          {!preflight.enforced && t.notEnforced}
        </Callout>
      )}
    </div>
  );
}

/** The Verified recovery card of a production instance: the last verified restore and the restore tests. */
export function RecoveryCard({ instance, canRestore }: { instance: Instance; canRestore: boolean }) {
  const t = useT(words).recovery;
  const toast = useToast();
  const { data } = useQuery({
    queryKey: testsKey(instance.name),
    queryFn: () => api.get<RestoreTests>(`/instances/${pathPart(instance.name)}/restore-tests`),
  });
  const start = useCall(
    () => api.post(`/instances/${pathPart(instance.name)}/restore-tests`),
    [testsKey(instance.name), keys.instance(instance.name)],
  );
  if (!data || !data.production) return null;
  const failed = data.last && !data.last.ok ? data.last : null;
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="spacer" />
        {canRestore && (
          <Button
            size="sm"
            icon={<ShieldCheck />}
            loading={start.isPending}
            onClick={() =>
              start.mutate(undefined, {
                onSuccess: () => toast("success", t.started),
                onError: (e) => toast("error", t.notStarted, errorText(e)),
              })
            }
          >
            {t.testNow}
          </Button>
        )}
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <dl className="dl small">
          <dt>{t.lastVerified}</dt>
          <dd title={data.last_verified ? fullDateTime(data.last_verified) : undefined}>
            {data.last_verified ? `${dateTime(data.last_verified)} (${ago(data.last_verified)})` : t.never}
          </dd>
          <dt />
          <dd className="faint">{t.every(data.every_days)}</dd>
        </dl>
        {failed && <Callout tone="danger">{t.lastFailed(serverReason(failed.reason ?? ""))}</Callout>}
        {data.results.length > 0 && (
          <ul className="small restore-tests">
            {data.results.slice(0, 5).map((r) => (
              <li key={`${r.at}-${r.source ?? "local"}`}>
                {r.ok ? (
                  <CircleCheck className="ok" aria-label={t.passed} />
                ) : (
                  <CircleX className="bad" aria-label={t.failed} />
                )}{" "}
                {dateTime(r.at)} · {t.source[r.source ?? "local"]}
                {r.checks &&
                  Object.entries(r.checks).map(([check, state]) => (
                    <span key={check} className={state === "failed" ? "bad" : "faint"}>
                      {" "}
                      · {t.checks[check as keyof typeof t.checks]}
                    </span>
                  ))}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
