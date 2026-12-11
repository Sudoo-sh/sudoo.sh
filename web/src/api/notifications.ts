// The notification centre (the bell): GET /api/v1/notifications and the person's own seen, unseen and deleted.
// The live events "inbox", "alert" and "inbox.state" (live.ts) read the lists again, so the count on the bell follows.

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { CentreItem } from "@/lib/notify";
import { api, call } from "./client";

export interface CentreFilters {
  q?: string;
  kind?: string;
  project?: string;
  since?: string;
  until?: string;
  seen?: "" | "true" | "false";
}

export interface CentrePage {
  items: CentreItem[];
  total: number;
  unseen: number;
  myProjects: string[];
}

export const NOTIFICATIONS_KEY = ["notifications"] as const;

/** The query of a search (empty values left out), with paging. */
export function centreQuery(filters: CentreFilters, limit: number, offset = 0): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, String(value));
  query.set("limit", String(limit));
  if (offset) query.set("offset", String(offset));
  return query.toString();
}

export function useNotifications(filters: CentreFilters, limit = 30, enabled = true) {
  const query = centreQuery(filters, limit);
  return useQuery({
    queryKey: [...NOTIFICATIONS_KEY, query],
    queryFn: async (): Promise<CentrePage> => {
      const answer = await call<CentreItem[]>("GET", `/notifications?${query}`);
      const meta = answer.meta ?? {};
      return {
        items: answer.data,
        total: Number(meta.total ?? answer.data.length),
        unseen: Number(meta.unseen ?? 0),
        myProjects: Array.isArray(meta.my_projects) ? (meta.my_projects as string[]) : [],
      };
    },
    enabled,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}

/** The person's own changes, shown at once in every list of the bell, then read again from the server. */
export function useCentreActions() {
  const client = useQueryClient();
  const patch = (change: (item: CentreItem) => CentreItem | null) => {
    client.setQueriesData<CentrePage>({ queryKey: NOTIFICATIONS_KEY }, (page) => {
      if (!page) return page;
      const items = page.items.map(change).filter((item): item is CentreItem => item !== null);
      const counts = (item: CentreItem) =>
        !item.seen && !item.standing && !(item.source === "alert" && item.severity === "info");
      const before = page.items.filter(counts).length;
      const after = items.filter(counts).length;
      return { ...page, items, unseen: Math.max(0, page.unseen - (before - after)) };
    });
  };
  const settle = () => void client.invalidateQueries({ queryKey: NOTIFICATIONS_KEY });
  const markSeen = useAction(
    (id: string) => api.put(`/notifications/${encodeURIComponent(id)}/seen`),
    (id) => patch((item) => (item.id === id ? { ...item, seen: true } : item)),
    settle,
  );
  const markUnseen = useAction(
    (id: string) => api.del(`/notifications/${encodeURIComponent(id)}/seen`),
    (id) => patch((item) => (item.id === id ? { ...item, seen: false } : item)),
    settle,
  );
  const markAllSeen = useAction(
    () => api.post("/notifications/seen", {}),
    () => patch((item) => ({ ...item, seen: true })),
    settle,
  );
  const remove = useAction(
    (id: string) => api.del(`/notifications/${encodeURIComponent(id)}`),
    (id) => patch((item) => (item.id === id ? null : item)),
    settle,
  );
  const removeSeen = useAction(
    () => api.del("/notifications?state=seen"),
    () => patch((item) => (item.seen && !item.standing ? null : item)),
    settle,
  );
  return { markSeen, markUnseen, markAllSeen, remove, removeSeen };
}

/** A change sent to the server, shown on the screen before the answer. */
function useAction<T = void>(run: (value: T) => Promise<unknown>, optimistic: (value: T) => void, settle: () => void) {
  return useMutation({ mutationFn: run, onMutate: optimistic, onSettled: settle }).mutate;
}
