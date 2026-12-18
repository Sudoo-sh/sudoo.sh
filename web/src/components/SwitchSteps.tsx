// How an update's new code was switched in (src/sudoo/instances/seamless.py): for a seamless update, its five steps
// "Preparing new version -> Checking -> Switching -> Finishing -> Done" as a stepper (the running one in bold; the
// job's title above already shimmers), with the downtime once done; for an update that fell back to a restart, the
// reason. Shown in the job drawer, an instance's job banner and a branch's history.

import { Check, Circle, X } from "lucide-react";
import type { SwitchRecord } from "@/api/types";
import { SWITCH_PHASES } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/seamless";
import { duration } from "@/lib/format";

export function SwitchSteps({ record, compact }: { record: SwitchRecord | null | undefined; compact?: boolean }) {
  const t = useT(words);
  if (!record) return null;
  if (record.mode === "restart") {
    return record.fallback_reason ? (
      <p className="switch-why small" data-compact={compact || undefined}>
        {t.why(record.fallback_reason)}
      </p>
    ) : null;
  }
  const byId = new Map(record.phases.map((phase) => [phase.id, phase]));
  const finished = byId.get("done")?.status === "done";
  return (
    <div className="switch-steps" data-compact={compact || undefined}>
      <ol aria-label={t.title}>
        {SWITCH_PHASES.map((id) => {
          const status = byId.get(id)?.status ?? "pending";
          return (
            <li key={id} data-status={status} aria-current={status === "running" ? "step" : undefined}>
              <span className="switch-mark" aria-hidden="true">
                {status === "done" ? <Check /> : status === "failed" ? <X /> : <Circle />}
              </span>
              <span className="switch-label">
                {t.phase[id]}
                <span className="sr-only">: {t.status[status]}</span>
              </span>
            </li>
          );
        })}
      </ol>
      {finished && (
        <p className="switch-result small">
          {record.downtime_seconds ? t.downtime(duration(record.downtime_seconds)) : t.noDowntime}
        </p>
      )}
    </div>
  );
}
