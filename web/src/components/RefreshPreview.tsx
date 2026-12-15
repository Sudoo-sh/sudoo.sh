// What a refresh of staging from production does, in plain words (GET /projects/<id>/staging-refresh/preview,
// src/sudoo/projects/refresh_preview.py): what is replaced, what stays, promote (code) against refresh (data).

import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { ProjectDetail, RefreshPreview } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/readiness";

export function RefreshPreviewList({ project }: { project: ProjectDetail }) {
  const t = useT(words).refresh;
  const { data } = useQuery({
    queryKey: ["project", project.id, "staging-refresh", "preview"],
    queryFn: () => api.get<RefreshPreview[]>(`/projects/${encodeURIComponent(project.id)}/staging-refresh/preview`),
    staleTime: 60_000,
  });
  const first = data?.[0];
  if (!first) return null;
  return (
    <details className="refresh-preview small">
      <summary>{t.title}</summary>
      <div className="stack">
        <p className="muted">{first.source ? t.from(first.source) : t.noProduction}</p>
        <p>
          {t.refreshText} {t.promote}
        </p>
        <h3 className="small">{t.replaced}</h3>
        <ul>
          {t.replacedItems.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <h3 className="small">{t.kept}</h3>
        <ul>
          {t.keptItems.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <h3 className="small">{t.neutralised}</h3>
        <ul>
          {t.neutralisedItems.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
        <p className="warning-text">{t.lost}</p>
      </div>
    </details>
  );
}
