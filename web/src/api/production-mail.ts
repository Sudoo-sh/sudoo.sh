// A production instance's outgoing mail (GET/POST /api/v1/instances/<name>/production-mail, web/v1/production_mail.py).

import { useQuery } from "@tanstack/react-query";
import { api } from "./client";
import { pathPart } from "@/lib/path-part";

export interface ProductionMailState {
  available: boolean;
  production?: boolean;
  blocked?: boolean;
  /** seconds since the epoch */
  blocked_at?: number | null;
  blocked_by?: string | null;
  reason?: string | null;
  /** blocked longer than PRODUCTION_MAIL_BLOCK_ALERT_HOURS */
  alert?: boolean;
  /** false: the instance's database did not answer, the figures are null */
  readable?: boolean;
  active_servers?: number | null;
  waiting?: number | null;
  failed_24h?: number | null;
  oldest_waiting?: number | null;
  stale_waiting?: number | null;
  stale_hours?: number;
  alert_hours?: number;
  /** Odoo's scheduled actions are off (no cron workers): the queue does not move */
  cron_off?: boolean;
  can_change?: boolean;
  /** where Odoo lists its e-mails, a path on the instance */
  failed_path?: string;
}

export interface ProductionMailResult {
  switched_off?: Record<string, number[]>;
  switched_on?: Record<string, number[]>;
  mismatches?: { database: string; server: number; found: string }[];
  discarded?: number;
  databases?: string[];
}

export const productionMailKey = (name: string) => ["instance", name, "production-mail"] as const;

export function useProductionMail(name: string, enabled = true) {
  return useQuery({
    queryKey: productionMailKey(name),
    queryFn: () => api.get<ProductionMailState>(`/instances/${pathPart(name)}/production-mail`),
    enabled: enabled && !!name,
    staleTime: 30_000,
  });
}
