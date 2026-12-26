// The interface layout's calls (src/sudoo/web/v1/ui_layout.py). GET /ui-layout is small and answered with an ETag,
// so the browser revalidates it cheaply; it is read once per session and again after a change.

import { useQuery } from "@tanstack/react-query";
import { pathPart } from "@/lib/path-part";
import type { Rule } from "@/lib/ui-layout";
import { api, call } from "./client";

export interface MyLayout {
  version: number;
  rules: Rule[];
  enabled: boolean;
}

export interface LayoutDocument {
  version: number;
  updated_by: string | null;
  updated_at: string | null;
  rules: Rule[];
}

export interface LayoutMeta {
  protected: string[];
  unhideable: string[];
  actions: string[];
  roles: string[];
  name_max: number;
  max_bytes: number;
  import_confirm: boolean;
  dropped?: { rule: Rule; reason: string }[];
}

export interface LayoutVersion {
  version: number;
  updated_by: string | null;
  updated_at: string | null;
  change: string;
  rules: number;
}

export interface ImportPreview {
  rules: Rule[];
  dropped: { rule: Rule; reason: string }[];
}

export const layoutKeys = {
  mine: ["ui-layout"] as const,
  document: ["ui-layout", "document"] as const,
  versions: ["ui-layout", "versions"] as const,
};

export function useMyLayout(enabled = true) {
  return useQuery({
    queryKey: layoutKeys.mine,
    queryFn: () => api.get<MyLayout>("/ui-layout"),
    staleTime: 5 * 60_000,
    retry: 1,
    enabled,
  });
}

export function useLayoutDocument(enabled = true) {
  return useQuery({
    queryKey: layoutKeys.document,
    queryFn: () => call<LayoutDocument>("GET", "/ui-layout/document"),
    enabled,
  });
}

export function useLayoutVersions(enabled = true) {
  return useQuery({
    queryKey: layoutKeys.versions,
    queryFn: () => api.get<LayoutVersion[]>("/ui-layout/versions"),
    enabled,
  });
}

export const layoutCalls = {
  save: (version: number, rules: Rule[]) => call<LayoutDocument>("PUT", "/ui-layout", { version, rules }),
  reset: () => api.del<LayoutDocument>("/ui-layout"),
  revert: (version: number) => api.post<LayoutDocument>(`/ui-layout/versions/${pathPart(version)}/revert`),
  preview: (document: unknown) => api.post<ImportPreview>("/ui-layout/import", { document, dry_run: true }),
  apply: (document: unknown) => call<LayoutDocument>("POST", "/ui-layout/import", { document }),
};
