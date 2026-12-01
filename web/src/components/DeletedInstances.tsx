// The instances deleted lately (GET /instances/deleted): who deleted each one (or that its lifetime ended), and when.
// On the Projects page, under the projects; the panel remembers them for DELETED_HISTORY_DAYS days.

import { Trash2 } from "lucide-react";
import { useSettings } from "@/api/queries";
import type { DeletedInstance } from "@/api/types";
import { LoadFailed, Skeleton } from "@/components/app/basics";
import { StageTag } from "@/components/StageTag";
import { useT } from "@/i18n";
import dashboard from "@/i18n/dashboard";
import { ago, fullDateTime } from "@/lib/format";

/** The list itself; `query` narrows it by name or branch. While the list loads it shows a placeholder, and when it
 *  could not be loaded it says so with a retry (never "nothing deleted"). */
export function DeletedList({
  items,
  query,
  loading,
  error,
  onRetry,
}: {
  items: DeletedInstance[] | undefined;
  query: string;
  loading?: boolean;
  error?: unknown;
  onRetry?: () => unknown;
}) {
  const words = useT(dashboard).card.deletedList;
  const { data: settingList } = useSettings();
  const days = Number(settingList?.find((s) => s.key === "deleted_history_days")?.value ?? 90);
  const shown = (items ?? []).filter((d) => `${d.name} ${d.branch ?? ""}`.toLowerCase().includes(query.toLowerCase()));
  return (
    <section className="card expiry-card" aria-labelledby="deleted-title">
      <div className="expiry-head">
        <Trash2 aria-hidden />
        <div>
          <h2 id="deleted-title">{words.title}</h2>
          <p className="sub">{days ? words.text(days) : words.off}</p>
        </div>
      </div>
      {error && onRetry ? (
        <LoadFailed error={error} onRetry={onRetry} />
      ) : loading ? (
        <div className="card-body">
          <Skeleton height={48} />
        </div>
      ) : shown.length ? (
        <ul className="expiry-list">
          {shown.map((d) => (
            <li key={`${d.name}-${d.deleted_at}`} className="expiry-row">
              <div className="expiry-name">
                <span className="truncate">{d.name}</span>
                <span className="sub truncate">
                  {d.project?.name ?? words.noProject}
                  {d.branch ? ` · ${d.branch}` : ""}
                </span>
              </div>
              <StageTag stage={d.stage} />
              <span className="expiry-when" title={fullDateTime(d.deleted_at)}>
                {d.expired || !d.deleted_by ? words.expired : words.by(d.deleted_by)} · {ago(d.deleted_at)}
              </span>
              <span />
            </li>
          ))}
        </ul>
      ) : (
        <p className="sub pad">{days ? words.none : words.off}</p>
      )}
    </section>
  );
}
