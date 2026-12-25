// The keep policy of local backups in words (GET /backups/keep-policy): "Kept: 7 daily, 4 weekly, 3 monthly", and
// what manual, before-update and deletion backups follow. Shown on the Backups page and a project's Backups tab.

import { useQuery } from "@tanstack/react-query";
import { CalendarClock } from "lucide-react";
import { api } from "@/api/client";
import type { KeepPolicy as Policy } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/keep-policy";
import { keptParts, sameForAll } from "@/lib/keep-policy";

export const keepPolicyKey = ["backups", "keep-policy"] as const;

export function useKeepPolicy(enabled = true) {
  return useQuery({
    queryKey: keepPolicyKey,
    queryFn: () => api.get<Policy>("/backups/keep-policy"),
    enabled,
    staleTime: 60_000,
  });
}

/** The policy as sentences (nothing while it is read, or when it cannot be). */
export function KeepPolicyNote({ policy, odoo = true }: { policy: Policy; odoo?: boolean }) {
  const t = useT(words);
  if (!policy.retention)
    return (
      <div className="keep-policy" role="note" aria-label={t.title}>
        <CalendarClock aria-hidden="true" />
        <div className="stack-xs">
          <b>{t.off}</b>
          <span className="small muted">{t.offAdmin}</span>
        </div>
      </div>
    );
  return (
    <div className="keep-policy" role="note" aria-label={t.title}>
      <CalendarClock aria-hidden="true" />
      <div className="stack-xs">
        {sameForAll(policy) ? (
          <b>{t.kept(keptParts(policy.other))}</b>
        ) : (
          <>
            <b>{t.keptFor(t.production, keptParts(policy.production))}</b>
            <b>{t.keptFor(t.others, keptParts(policy.other))}</b>
          </>
        )}
        <span className="small muted">{t.dailyNote(t.days[policy.week_start ?? "monday"] ?? t.days.monday!)}</span>
        <span className="small muted">
          {t.rules(policy.manual_days, policy.safety_days.production, policy.safety_days.other, odoo)}
          {odoo && policy.before_upgrade_days ? ` ${t.upgradeRule(policy.before_upgrade_days)}` : ""}
        </span>
      </div>
    </div>
  );
}

/** `odoo`: whether the backups are of Odoo, whose upgrades have a rule of their own. */
export function KeepPolicy({ enabled = true, odoo = true }: { enabled?: boolean; odoo?: boolean }) {
  const { data } = useKeepPolicy(enabled);
  return data ? <KeepPolicyNote policy={data} odoo={odoo} /> : null;
}
