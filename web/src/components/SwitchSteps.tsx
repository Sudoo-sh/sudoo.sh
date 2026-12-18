// How an update's new code was switched in (src/sudoo/instances/seamless.py): for a seamless update, its five steps
// "Preparing new version -> Checking -> Switching -> Finishing -> Done" as a stepper (the running one in bold; the
// job's title above already shimmers), with the downtime once done; for an upgrade applied with a hold
// (seamless_upgrade.py), "Rehearsing -> Waiting for approval (only when asked) -> Holding visitors -> Upgrading ->
// Done", with the rehearsal's time and how long visitors were held; for an update that fell back to a restart, the
// reason. Shown in the job drawer, an instance's job banner and a branch's history.

import { Check, Circle, Hourglass, X } from "lucide-react";
import type { SwitchPhase, SwitchPhaseStatus, SwitchRecord } from "@/api/types";
import { SWITCH_PHASES, UPGRADE_PHASES } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/seamless";
import { duration } from "@/lib/format";

function Mark({ status }: { status: SwitchPhaseStatus }) {
  if (status === "done") return <Check />;
  if (status === "failed") return <X />;
  if (status === "waiting") return <Hourglass />;
  return <Circle />;
}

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
  const upgrade = record.mode === "rehearse_then_hold";
  const byId = new Map(record.phases.map((phase) => [phase.id, phase]));
  const status = (id: SwitchPhase) => byId.get(id)?.status ?? "pending";
  // an upgrade: preparing is part of rehearsing, and the approval step shows only when someone was asked
  const shown: SwitchPhase[] = upgrade
    ? UPGRADE_PHASES.filter((id) => id !== "preparing" && !(id === "approval" && status(id) === "skipped"))
    : [...SWITCH_PHASES];
  const label = (id: SwitchPhase) =>
    upgrade ? t.upgradePhase[id as keyof typeof t.upgradePhase] : t.phase[id as keyof typeof t.phase];
  const finished = status("done") === "done";
  const estimate = record.estimate_seconds;
  return (
    <div className="switch-steps" data-compact={compact || undefined} data-mode={record.mode}>
      <ol aria-label={upgrade ? t.upgradeTitle : t.title}>
        {shown.map((id) => {
          // while preparing, the rehearsal step is the one under way
          const own = status(id);
          const value = upgrade && id === "rehearsing" && status("preparing") === "running" ? "running" : own;
          return (
            <li key={id} data-status={value} aria-current={value === "running" ? "step" : undefined}>
              <span className="switch-mark" aria-hidden="true">
                <Mark status={value} />
              </span>
              <span className="switch-label">
                {label(id)}
                <span className="sr-only">
                  : {value === "waiting" ? t.waiting : t.status[value as keyof typeof t.status]}
                </span>
              </span>
            </li>
          );
        })}
      </ol>
      {upgrade && estimate != null && !finished && (
        <p className="switch-note small">{t.rehearsal(Math.max(1, Math.ceil(estimate / 60)))}</p>
      )}
      {finished && (
        <p className="switch-result small">
          {upgrade
            ? record.downtime_seconds
              ? t.held(duration(record.downtime_seconds))
              : t.heldNone
            : record.downtime_seconds
              ? t.downtime(duration(record.downtime_seconds))
              : t.noDowntime}
        </p>
      )}
    </div>
  );
}
