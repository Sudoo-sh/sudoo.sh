// The project health score (projects/health.py): a badge on the project's card (the project list and the Overview)
// and, on the project's Status tab, the score with its colour, the three things to fix first with a button to each,
// every production branch's signals and the score's history.

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, HeartPulse } from "lucide-react";
import { Link } from "react-router";
import { api } from "@/api/client";
import type { HealthColour, HealthFix, HealthSignal, ProjectHealth as Health } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/health";
import { pathPart } from "@/lib/path-part";
import { Sparkline } from "./charts/Sparkline";
import { Button, Skeleton } from "./app/basics";

/** Where each signal is fixed: a page of the project, or the production instance's tab inside its branch. An instance
 * without a branch has its own page. `copies`: a safe copy of production is what tests a restore. */
export function fixLink(
  project: string,
  fix: Pick<HealthFix, "action" | "branch" | "instance">,
  copies = false,
): string {
  // as ProjectWorkspace's branchPath (not imported: the project cards would import the whole workspace)
  const inBranch = (view: string) =>
    !fix.branch
      ? `/i/${encodeURIComponent(fix.instance)}${view === "overview" ? "" : `/${pathPart(view)}`}`
      : `/projects/${pathPart(project)}/branches/${encodeURIComponent(fix.branch)}/${pathPart(view)}?instance=${encodeURIComponent(fix.instance)}`;
  switch (fix.action) {
    case "backups":
      return inBranch("backups");
    case "restore_test":
      return copies ? `/new?copy=${encodeURIComponent(fix.instance)}` : `/projects/${pathPart(project)}/branches`;
    case "code_checks":
      return `/projects/${pathPart(project)}/builds`;
    case "certificate":
      return inBranch("domains");
    case "odoo_version":
      return inBranch("upgrade");
    case "scheduled_actions":
      return inBranch("logs");
    default:
      return inBranch("overview");
  }
}

const TONE: Record<HealthColour, string> = {
  green: "var(--positive-ink)",
  amber: "var(--caution)",
  red: "var(--negative)",
  grey: "var(--text-3)",
};

/** The score as a small round badge (the card of a project); nothing without a score. */
export function HealthBadge({ health }: { health?: { score: number | null; colour: HealthColour } | null }) {
  const t = useT(words);
  if (!health || health.score == null) return null;
  return (
    <span
      className="health-badge"
      data-colour={health.colour}
      style={{ color: TONE[health.colour] }}
      aria-label={t.badge(health.score)}
      title={`${t.badge(health.score)} · ${t.colours[health.colour]}`}
    >
      <HeartPulse aria-hidden size={14} /> {health.score}
    </span>
  );
}

function SignalRow({ signal }: { signal: HealthSignal }) {
  const t = useT(words);
  return (
    <li className="row small health-signal" data-score={signal.score ?? "none"}>
      <span className="truncate">{t.signals[signal.key]}</span>
      <span className="spacer" />
      <span className="faint">{signal.score == null ? t.notMeasured : t.points(signal.score)}</span>
    </li>
  );
}

export function ProjectHealthView({
  project,
  health,
  odoo = true,
}: {
  project: string;
  health: Health;
  odoo?: boolean;
}) {
  const fixes = health.fixes;
  const t = useT(words);
  const history = health.history.filter((p) => p.score != null);
  return (
    <section className="card health-card" aria-label={t.title} data-colour={health.colour}>
      <div className="card-body stack">
        <div className="row">
          <span className="health-score" style={{ color: TONE[health.colour] }}>
            {health.score ?? "—"}
          </span>
          <div className="stack-sm">
            <h2 className="h3">{t.title}</h2>
            <span className="small" style={{ color: TONE[health.colour] }}>
              {t.colours[health.colour]}
            </span>
          </div>
        </div>
        {health.score == null ? (
          <p className="small muted">{t.noScore}</p>
        ) : (
          health.coverage < 100 && <p className="xsmall faint">{t.coverage(health.coverage)}</p>
        )}
        {health.score != null && (
          <div className="stack-sm">
            <h3 className="small">{t.fixFirst}</h3>
            {fixes.length === 0 ? (
              <p className="small muted">{t.nothingToFix}</p>
            ) : (
              <ol className="health-fixes stack-sm">
                {fixes.map((fix) => (
                  <li key={`${fix.instance}:${fix.key}`} className="row-wrap small">
                    <b>{t.signals[fix.key]}</b>
                    <span className="muted">
                      <bdi>{fix.branch || fix.instance}</bdi> · {t.points(fix.score ?? 0)}
                    </span>
                    <span className="grow">{!odoo && fix.key === "restore_test" ? t.makeCopy : t.todo[fix.key]}</span>
                    <Button asChild size="sm">
                      <Link to={fixLink(project, fix, !odoo)} viewTransition>
                        {t.open} <ArrowRight className="flip-rtl" />
                      </Link>
                    </Button>
                  </li>
                ))}
              </ol>
            )}
          </div>
        )}
        {health.branches.length > 0 && (
          <div className="stack-sm">
            <h3 className="small">{odoo ? t.branches : t.instances}</h3>
            {health.branches.map((branch) => (
              <details key={branch.instance} className="health-branch">
                <summary className="row small">
                  <bdi>{branch.branch || branch.instance}</bdi>
                  <span className="spacer" />
                  <b style={{ color: TONE[branch.colour] }}>{branch.score ?? "—"}</b>
                </summary>
                <ul className="stack-sm">
                  {branch.signals.map((signal) => (
                    <SignalRow key={signal.key} signal={signal} />
                  ))}
                </ul>
              </details>
            ))}
          </div>
        )}
        {history.length > 1 && (
          <div className="stack-sm">
            <h3 className="small">{t.history}</h3>
            <div className="health-history">
              <Sparkline
                t={history.map((p) => Date.parse(p.at))}
                values={history.map((p) => p.score)}
                max={100}
                color={health.colour === "red" ? "--negative" : health.colour === "amber" ? "--caution" : "--positive"}
              />
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

export function ProjectHealth({ project, odoo }: { project: string; odoo: boolean }) {
  const found = useQuery({
    queryKey: ["project-health", project],
    queryFn: () => api.get<Health>(`/projects/${encodeURIComponent(project)}/health`),
    retry: false,
    staleTime: 60_000,
  });
  if (found.isPending) return <Skeleton height={120} />;
  if (!found.data) return null; // off on this panel, or not allowed
  return <ProjectHealthView project={project} health={found.data} odoo={odoo} />;
}
