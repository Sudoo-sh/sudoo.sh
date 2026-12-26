// The merge review (GET /projects/<id>/merge-review, web/v1/branch_flows.py): what merging one branch into another
// brings, before anyone merges it. Opened by dropping a branch onto another in the workspace, or by Merge into in a
// branch's menu. It reads only: commits, files, modules, whether it merges cleanly, the target's latest build, and for
// a production target the pre-promotion checklist. Then the pre-filled pull request page on GitHub and the git
// commands; and, only where the panel's settings and the GitHub App allow it, Open a pull request and Merge.

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, GitMerge, GitPullRequest } from "lucide-react";
import { useState } from "react";
import { api, ApiError, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { MergeAction, MergeDone, MergeReview, ProjectBranch, ProjectDetail, PullRequestOpened } from "@/api/types";
import { CommandField } from "@/components/BranchCommands";
import { CompareResult } from "@/components/BranchCompare";
import { ChecklistItem, PromotionChecklist } from "@/components/PromotionChecklist";
import { StageTag } from "@/components/StageTag";
import { Button, Callout, Field, Skeleton, Switch, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { useT } from "@/i18n";
import appWords from "@/i18n/app-projects";
import common from "@/i18n/common";
import words from "@/i18n/branch-flows";
import { pathPart } from "@/lib/path-part";

export const mergeReviewKey = (project: string, source: string, target: string) =>
  ["project", project, "merge-review", source, target] as const;

export function useMergeReview(project: string, source: string, target: string) {
  return useQuery({
    queryKey: mergeReviewKey(project, source, target),
    queryFn: () =>
      api.get<MergeReview>(
        `/projects/${encodeURIComponent(project)}/merge-review?source=${encodeURIComponent(source)}&target=${encodeURIComponent(target)}`,
      ),
    enabled: Boolean(source && target && source !== target),
    staleTime: 15_000,
    retry: false,
  });
}

/** The branch a branch is merged into by default: development and staging into production... the next stage up. */
export function defaultTarget(branches: ProjectBranch[], source: ProjectBranch): string {
  const others = branches.filter((b) => b.name !== source.name && b.on_github !== false);
  const wanted = source.stage === "development" ? "staging" : "production";
  return (
    others.find((b) => b.stage === wanted)?.name ??
    others.find((b) => b.stage === "production")?.name ??
    others[0]?.name ??
    ""
  );
}

const MERGEABLE_TONE = { clean: "positive", conflicts: "negative", unknown: undefined, up_to_date: undefined } as const;

function Why({ action }: { action: MergeAction }) {
  return action.message ? <p className="small muted">{action.message}</p> : null;
}

export function MergeReviewDialog({
  project,
  source,
  target: firstTarget,
  onClose,
}: {
  project: ProjectDetail;
  source: ProjectBranch;
  target?: string;
  onClose: () => void;
}) {
  const t = useT(words).merge;
  const c = useT(common).common;
  const app = useT(appWords).change;
  const toast = useToast();
  const names = project.branches_list.filter((b) => b.name !== source.name && b.on_github !== false).map((b) => b.name);
  const [target, setTarget] = useState(
    firstTarget && names.includes(firstTarget) ? firstTarget : defaultTarget(project.branches_list, source),
  );
  const [understood, setUnderstood] = useState(false);
  const [opened, setOpened] = useState<PullRequestOpened | null>(null);
  const query = useMergeReview(project.id, source.name, target);
  const review = query.data;
  const refresh = [keys.project(project.id), mergeReviewKey(project.id, source.name, target)];
  const openPr = useCall(
    () =>
      api.post<PullRequestOpened>(`/projects/${pathPart(project.id)}/merge-review/pull-request`, {
        source: source.name,
        target,
      }),
    refresh,
  );
  const merge = useCall(
    () =>
      api.post<MergeDone>(`/projects/${pathPart(project.id)}/merge-review/merge`, {
        source: source.name,
        target,
        head_sha: review?.source.sha,
        ...(review?.production ? { confirm_production: true } : {}),
      }),
    refresh,
  );
  const blockedByProduction = Boolean(review?.production) && !understood;
  const failed = (title: string) => (error: Error) => {
    toast("error", title, errorText(error));
    if (error instanceof ApiError && error.extra.moved) void query.refetch();
  };
  const compared = review && {
    ...review,
    base: { branch: review.target.branch, sha: review.target.sha },
    head: { branch: review.source.branch, sha: review.source.sha },
    source: "git" as const,
    github_url: review.links.compare,
    odoo_series: "",
  };
  return (
    <Modal
      wide
      title={t.title(source.name, target || "…")}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.close}</Button>
          {review?.actions.pull_request.available && !opened && (
            <Button
              icon={<GitPullRequest />}
              loading={openPr.isPending}
              disabled={review.mergeable.state === "up_to_date"}
              onClick={() =>
                openPr.mutate(undefined, {
                  onSuccess: (made) => {
                    setOpened(made);
                    toast("success", t.prOpened(made.number));
                  },
                  onError: failed(t.prFailed),
                })
              }
            >
              {t.openPr}
            </Button>
          )}
          {review?.actions.merge.available && (
            <Button
              variant={review.production ? "danger" : "primary"}
              icon={<GitMerge />}
              loading={merge.isPending}
              disabled={blockedByProduction || review.mergeable.state !== "clean"}
              onClick={() =>
                merge.mutate(undefined, {
                  onSuccess: (done) => {
                    toast("success", done.merged ? t.merged : t.nothing, done.message);
                    onClose();
                  },
                  onError: failed(t.mergeFailed),
                })
              }
            >
              {t.mergeButton}
            </Button>
          )}
        </>
      }
    >
      <div className="stack">
        {names.length === 0 ? (
          <Callout tone="info">{t.noTarget}</Callout>
        ) : (
          <Field label={t.into}>
            <SelectBox dir="ltr" value={target} onValueChange={setTarget} aria-label={t.into}>
              {names.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </SelectBox>
          </Field>
        )}
        {query.isPending && target ? (
          <div className="stack" aria-busy="true" aria-label={t.loading}>
            <Skeleton height={64} />
            <Skeleton height={120} />
          </div>
        ) : query.error ? (
          <Callout tone="warning">
            {t.failed}: {errorText(query.error)}
          </Callout>
        ) : review && compared ? (
          <>
            <div className="row wrap" data-testid="merge-state">
              <StageTag stage={review.target.stage} />
              <Tag tone={MERGEABLE_TONE[review.mergeable.state]}>
                {review.mergeable.state === "conflicts"
                  ? t.mergeable.conflicts(review.mergeable.conflicts.length)
                  : t.mergeable[review.mergeable.state]}
              </Tag>
            </div>
            {review.mergeable.conflicts.length > 0 && (
              <ul className="bc-modules" aria-label={t.mergeable.conflicts(review.mergeable.conflicts.length)}>
                {review.mergeable.conflicts.map((file) => (
                  <li key={file}>
                    <bdi className="bc-name" dir="ltr">
                      {file}
                    </bdi>
                  </li>
                ))}
              </ul>
            )}
            <section className="pc" aria-label={t.targetBuild(target)}>
              <h3>{t.targetBuild(target)}</h3>
              <ul className="pc-list">
                <ChecklistItem item={review.target_build} onBackup={() => void query.refetch()} />
              </ul>
            </section>
            <CompareResult data={compared} app={!!project.code} />
            {review.production && <PromotionChecklist project={project} branch={source} merge />}
            <section className="bc-section stack-sm">
              <div className="row wrap">
                <Button
                  asChild
                  icon={<ArrowUpRight />}
                  variant={review.actions.pull_request.available ? undefined : "primary"}
                >
                  <a href={review.links.pull_request} target="_blank" rel="noreferrer">
                    {t.onGitHub}
                  </a>
                </Button>
                <Button asChild variant="ghost" icon={<ArrowUpRight />}>
                  <a href={review.links.compare} target="_blank" rel="noreferrer">
                    {t.compare}
                  </a>
                </Button>
              </div>
              <p className="small muted">{t.onGitHubText}</p>
              <Why action={review.actions.pull_request} />
              {review.actions.merge.state === "production" ? (
                <p className="small muted">{t.production}</p>
              ) : (
                <Why action={review.actions.merge} />
              )}
              {opened && (
                <Callout tone="success">
                  {t.prOpened(opened.number)}{" "}
                  <a href={opened.url} target="_blank" rel="noreferrer">
                    {t.openPrLink}
                  </a>
                </Callout>
              )}
            </section>
            <section className="bc-section stack-sm">
              <h3>{t.withGit}</h3>
              <CommandField command={review.commands} />
            </section>
            <p className="small muted">
              {t.rollback} {project.code ? app.afterMerge : t.builds}
            </p>
            {review.production && review.actions.merge.available && (
              <Switch checked={understood} onChange={setUnderstood} label={t.productionConfirm} />
            )}
          </>
        ) : null}
      </div>
    </Modal>
  );
}
