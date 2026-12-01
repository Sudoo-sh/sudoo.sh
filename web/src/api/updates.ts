// Updating the panel (src/sudoo/web/v1/updates.py, super admins): this panel's version, the latest release known and its
// class, the update planned for it. Nothing here reaches the outside until the panel's UPDATE_RELEASE_SOURCE is on.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { call } from "./client";
import type { MaintenanceItem } from "./types";

export type UpdateClass = "major" | "minor" | "patch";
export type UpdateMode = "now" | "at" | "window";

export interface PanelUpdates {
  current: string;
  latest: {
    version: string;
    class: UpdateClass | null;
    newer: boolean;
    notes: string;
    url: string;
    checked_at: string;
    source: string;
  } | null;
  planned: MaintenanceItem | null;
  needs_confirmation: boolean;
  history: MaintenanceItem[];
  rules: {
    release_source: string;
    auto_rule: string;
    auto_major: boolean;
    default_window: string;
    default_days: string;
    timezone: string;
  };
}

export const updatesKey = ["updates"] as const;

export const useUpdates = () =>
  useQuery({
    queryKey: updatesKey,
    queryFn: async () => (await call<PanelUpdates>("GET", "/updates")).data,
    refetchInterval: 60_000,
    retry: false,
  });

export function useCheckUpdates() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: () => call<PanelUpdates>("POST", "/updates/check"),
    onSettled: () => queries.invalidateQueries({ queryKey: updatesKey }),
  });
}

export function usePlanUpdate() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (body: { version: string; mode: UpdateMode; start?: string }) =>
      call<PanelUpdates>("POST", "/updates/plan", body),
    onSettled: () => {
      queries.invalidateQueries({ queryKey: updatesKey });
      queries.invalidateQueries({ queryKey: ["maintenance"] });
    },
  });
}
