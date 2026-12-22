// "Why it failed": the step that failed, the plain reason and only the lines that explain it (the server picks and
// cleans them, core/failure.py; a job's technical log is never sent), then the last lines of the step it kept, folded
// away (only for people who may read the branch's logs). For a repository the panel cannot read (a new
// private submodule, the main repository), the fix is right next to it: the panel's app first, otherwise a read-only
// access key, "Check again", and once every repository can be read, "Retry the update". Only people who manage the
// project (or code access) see those actions. Every message is in plain words, without tool names; administrators
// see the original technical reason folded under it when ERRORS_TECHNICAL_DETAILS is on (the server sends it then).

import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Check,
  CircleCheck,
  CircleX,
  Copy,
  FolderGit2,
  KeyRound,
  RefreshCw,
  RotateCw,
} from "lucide-react";
import { useState } from "react";
import { LearnMore } from "@/components/app/effects";
import { api, errorText } from "@/api/client";
import { useCall, useInstance } from "@/api/queries";
import { Link } from "react-router";
import type { Failure, FailureRule, GitHubAppState, RepoAccess, SubmoduleFailure } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/failure";
import { stepTitle } from "@/i18n/jobs";
import { BuildFix } from "./BuildFix";
import { useCan } from "./Session";
import { Button, Callout, CopyField, Tag } from "./app/basics";
import { MorphIcon } from "./app/motion";

/** The error details: a monospace box, left to right inside right-to-left pages, with a copy button. */
function Details({ lines, mark }: { lines: string[]; mark?: number }) {
  const t = useT(words);
  const [copied, setCopied] = useState(false);
  if (!lines.length) return null;
  const copy = async () => {
    await navigator.clipboard.writeText(lines.join("\n")).catch(() => undefined);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };
  return (
    <div className="why-details stack-sm">
      <div className="row">
        <h3 className="small">{t.details}</h3>
        <span className="spacer" />
        <Button
          size="sm"
          variant="ghost"
          icon={<MorphIcon icons={{ copy: <Copy />, done: <Check /> }} active={copied ? "done" : "copy"} />}
          onClick={copy}
          aria-label={t.copy}
          title={t.copy}
        >
          {copied ? t.copied : null}
        </Button>
      </div>
      <pre className="why-lines" dir="ltr" tabIndex={0}>
        {lines.map((line, i) => (
          <span key={i} id={`why-line-${i + 1}`} className={i + 1 === mark ? "why-mark" : undefined}>
            {line}
            {"\n"}
          </span>
        ))}
      </pre>
      <p className="xsmall faint">{t.detailsHint}</p>
    </div>
  );
}

/** The last lines of the failed step the job kept (secrets hidden), folded away: a monospace box, left to right
 *  inside right-to-left pages. The server sends them only to people who may read the branch's logs. */
function LastLines({ lines }: { lines: string[] }) {
  const t = useT(words);
  if (!lines.length) return null;
  return (
    <details className="why-last stack-sm">
      <summary className="small">{t.lastLines(lines.length)}</summary>
      <pre className="why-lines" dir="ltr" tabIndex={0}>
        {lines.join("\n")}
      </pre>
      <p className="xsmall faint">{t.lastLinesHint}</p>
    </details>
  );
}

/** The cause the panel recognised: a title, what it found in the log, an explanation and what to do. The text
 * comes from the locale files by the rule's id; a rule this web app does not know is shown in the server's English. */
function Cause({ rule }: { rule: FailureRule }) {
  const t = useT(words);
  const own = (t.rules as Record<string, { title: string; explanation: string; fix: string } | undefined>)[rule.id];
  const text = own ?? rule;
  const guide = rule.id === "docker_network_pool_exhausted" ? ADMIN_GUIDE_NETWORKS : null;
  const found = (Object.entries(rule.captured) as [keyof FailureRule["captured"], string][]).filter(([, v]) => v);
  return (
    <section className="why-cause stack-sm" aria-label={text.title} data-rule={rule.id}>
      <h3 className="small">{text.title}</h3>
      {rule.excerpt_line ? (
        <div className="row-wrap xsmall">
          <span>
            {t.ruleLabels.excerptLine} <code>{rule.excerpt_line}</code>
          </span>
          <Button
            size="sm"
            variant="ghost"
            onClick={() =>
              document.getElementById(`why-line-${rule.excerpt_line}`)?.scrollIntoView({ block: "nearest" })
            }
          >
            {t.ruleLabels.showLine}
          </Button>
        </div>
      ) : null}
      {found.length > 0 && (
        <div className="row-wrap xsmall">
          <b>{t.ruleLabels.found}:</b>
          {found.map(([key, value]) => (
            <span key={key}>
              {t.ruleLabels[key]}{" "}
              <bdi dir="ltr">
                <code>{value}</code>
              </bdi>
            </span>
          ))}
        </div>
      )}
      <p className="small">{text.explanation}</p>
      <p className="small">
        <b>{t.ruleLabels.whatToDo}:</b> {text.fix}
      </p>
      {guide && <LearnMore to={guide}>{t.adminGuide}</LearnMore>}
    </section>
  );
}

/** Where the administrator's guide explains widening the server's network address ranges. */
const ADMIN_GUIDE_NETWORKS = "/help/docs/ADMIN_GUIDE.md#docker-network-defaults";

/** The original technical reason, folded away: sent only to administrators with ERRORS_TECHNICAL_DETAILS on. */
export function TechnicalDetails({ text }: { text?: string | null }) {
  const t = useT(words);
  if (!text) return null;
  return (
    <details className="why-technical small">
      <summary>{t.technical}</summary>
      <code dir="ltr" className="xsmall">
        {text}
      </code>
    </details>
  );
}

type FailureWords = (typeof words)["en"];

/** A submodule the panel did not download, in the reader's language: why, and what to do. */
export function submoduleText(t: FailureWords, found: SubmoduleFailure): { reason: string; todo: string } {
  const s = t.submodule;
  const path = found.path ?? s.unnamed;
  switch (found.code) {
    case "other_project": {
      const name = found.project?.name ?? found.repository ?? "";
      return {
        reason: s.reason.other_project(path, found.repository ?? found.address ?? "", name),
        todo: found.home ? s.todo.other_project(name) : s.todo.other_project_no_home,
      };
    }
    case "private_address":
      return { reason: s.reason.private_address(path, found.host ?? ""), todo: s.todo.private_address };
    case "host_not_found":
      return { reason: s.reason.host_not_found(path, found.host ?? ""), todo: s.todo.host_not_found };
    case "bad_address":
      return { reason: s.reason.bad_address(path, found.address ?? ""), todo: s.todo.bad_address };
    default:
      return { reason: s.reason.too_deep(path), todo: s.todo.too_deep };
  }
}

/** The project settings card where another project can be allowed (components/SubmoduleProjects.tsx). */
export const submoduleSettingsLink = (home: string) =>
  `/projects/${encodeURIComponent(home)}/settings#submodule-projects`;

/** What a refused submodule needs: which one, the other project, what to do and, when the project can allow it, a
 *  button to that setting (shown to everyone who sees the failure; the setting itself checks who may change it). */
function SubmoduleCause({ found }: { found: SubmoduleFailure }) {
  const t = useT(words);
  const s = t.submodule;
  const text = submoduleText(t, found);
  return (
    <section className="why-cause stack-sm" aria-label={s.title} data-submodule={found.code}>
      <h3 className="small">{s.title}</h3>
      <div className="row-wrap xsmall">
        <b>{t.ruleLabels.found}:</b>
        {found.path && (
          <span>
            {s.path}{" "}
            <bdi dir="ltr">
              <code>{found.path}</code>
            </bdi>
          </span>
        )}
        {(found.repository || found.address) && (
          <span>
            {s.repository}{" "}
            <bdi dir="ltr">
              <code>{found.repository ?? found.address}</code>
            </bdi>
          </span>
        )}
        {found.project && (
          <span>
            {s.project} <bdi>{found.project.name}</bdi>
          </span>
        )}
        {found.host && found.code !== "other_project" && (
          <span>
            {s.host}{" "}
            <bdi dir="ltr">
              <code>{found.host}</code>
            </bdi>
          </span>
        )}
      </div>
      <p className="small">
        <b>{t.ruleLabels.whatToDo}:</b> {text.todo}
      </p>
      {found.code === "other_project" && found.home && (
        <div className="row-wrap">
          <Button asChild size="sm" variant="primary">
            <Link to={submoduleSettingsLink(found.home)} viewTransition>
              <FolderGit2 /> {s.open}
            </Link>
          </Button>
        </div>
      )}
    </section>
  );
}

/** For a repository the panel cannot read: which repositories it can read now, and how to give it access. */
function RepositoryFix({ instance, repository }: { instance: string; repository: string | null }) {
  const t = useT(words).fix;
  const can = useCan();
  const { data: found } = useInstance(instance);
  const url = found?.git.repository ?? null;
  const branch = found?.git.branch ?? null;
  const access = useQuery({
    queryKey: ["repository-access", url, branch],
    queryFn: () =>
      api.get<RepoAccess>(
        `/repositories/access?url=${encodeURIComponent(url!)}${branch ? `&branch=${encodeURIComponent(branch)}` : ""}`,
      ),
    enabled: !!url,
    staleTime: 0,
  });
  // where the GitHub App's installation is (reading it needs github.manage; the access report's own fix link
  // serves the others)
  const app = useQuery({
    queryKey: ["github-app"],
    queryFn: async () => {
      const answer = await api.page<GitHubAppState>("/github/app");
      return { ...answer.data, can_manage: Boolean(answer.meta?.can_manage) };
    },
    enabled: can("github.manage"),
    retry: false,
  });
  const [keys, setKeys] = useState<Record<string, { public_key: string; github_url: string }>>({});
  const createKey = useCall(
    (repo: string) => api.post<{ repo: string; public_key: string; github_url: string }>("/deploy-keys", { repo }),
    [["deploy-keys"]],
  );
  const retry = useCall(() => api.post(`/instances/${encodeURIComponent(instance)}/actions/update`, {}), [["jobs"]]);
  if (!can("projects.manage") && !can("github.manage")) return null;
  const report = access.data;
  const owner = (repository ?? "").split("/")[0]?.toLowerCase();
  const installation = app.data?.app?.installations.find((i) => i.account.toLowerCase() === owner);
  const appLink = installation?.settings_url ?? app.data?.app?.install_url ?? null;
  const missing = report?.repositories.filter((r) => !r.ok) ?? [];
  return (
    <section className="why-fix stack-sm" aria-label={t.title}>
      <h3 className="small">{t.title}</h3>
      {repository && (
        <p className="small">
          {t.intro(
            <bdi key="r" dir="ltr">
              <code>{repository}</code>
            </bdi>,
          )}
        </p>
      )}
      {report && (
        <ul className="why-repos stack-sm">
          {report.repositories.map((r) => (
            <li key={r.url} className="row small" style={{ flexWrap: "wrap" }}>
              {r.ok ? <CircleCheck size={16} color="var(--positive)" /> : <CircleX size={16} color="var(--negative)" />}
              <bdi className="truncate" dir="ltr">
                {r.url}
              </bdi>
              <Tag>{r.role === "main" ? t.main : t.submodule}</Tag>
              <span style={{ color: r.ok ? "var(--positive-ink)" : "var(--negative)" }}>
                {r.ok ? t.accessOk : t.noAccess}
              </span>
            </li>
          ))}
        </ul>
      )}
      {missing.length > 0 && (
        <ol className="why-ways stack-sm">
          <li>
            <b>{t.appTitle}</b>
            <p className="xsmall muted">{t.appText}</p>
            {missing.map((r) =>
              r.fix?.url ? (
                <Button key={r.url} asChild size="sm">
                  <a href={r.fix.url} target="_blank" rel="noreferrer">
                    {r.fix.label} <ArrowUpRight className="flip-rtl" />
                  </a>
                </Button>
              ) : null,
            )}
            {!missing.some((r) => r.fix?.url) && appLink && (
              <Button asChild size="sm">
                <a href={appLink} target="_blank" rel="noreferrer">
                  {t.openInstallation} <ArrowUpRight className="flip-rtl" />
                </a>
              </Button>
            )}
          </li>
          <li>
            <b>{t.keyTitle}</b>
            <p className="xsmall muted">{t.keyText}</p>
            {missing.map((r) => {
              const repo = r.repo ?? "";
              const made = keys[repo];
              return (
                <div key={r.url} className="stack-sm">
                  {made ? (
                    <>
                      <CopyField value={made.public_key} block />
                      <Button asChild size="sm">
                        <a href={made.github_url} target="_blank" rel="noreferrer">
                          {t.addOnGitHub} <ArrowUpRight className="flip-rtl" />
                        </a>
                      </Button>
                    </>
                  ) : (
                    can("github.manage") &&
                    repo && (
                      <Button
                        size="sm"
                        icon={<KeyRound />}
                        disabled={createKey.isPending}
                        onClick={() =>
                          createKey.mutate(repo, { onSuccess: (key) => setKeys((all) => ({ ...all, [repo]: key })) })
                        }
                      >
                        {t.createKey} <bdi dir="ltr">{repo}</bdi>
                      </Button>
                    )
                  )}
                </div>
              );
            })}
            {createKey.error && <Callout tone="danger">{errorText(createKey.error)}</Callout>}
          </li>
        </ol>
      )}
      <div className="row-wrap">
        <Button size="sm" icon={<RefreshCw />} disabled={access.isFetching || !url} onClick={() => access.refetch()}>
          {access.isFetching ? t.checking : t.checkAgain}
        </Button>
        {report?.all_ok && can("instances.update") && (
          <Button
            size="sm"
            variant="primary"
            icon={<RotateCw />}
            disabled={retry.isPending || retry.isSuccess}
            onClick={() => retry.mutate(undefined)}
          >
            {t.retry}
          </Button>
        )}
      </div>
      {report?.all_ok && (
        <p className="small" style={{ color: "var(--positive-ink)" }}>
          {t.allOk}
        </p>
      )}
      {retry.isSuccess && <p className="small muted">{t.retried}</p>}
      {retry.error && <Callout tone="danger">{errorText(retry.error)}</Callout>}
    </section>
  );
}

/** "Why it failed" of a job or a build. `instance`: offer the fix for a repository the panel cannot read. `build`: a
 *  failed build of a project, which may offer a ready change that fixes it (components/BuildFix.tsx). */
export function WhyItFailed({
  failure,
  fallback,
  instance,
  build,
}: {
  failure?: Failure | null;
  fallback?: string | null;
  instance?: string | null;
  build?: { project: string; id: string } | null;
}) {
  const t = useT(words);
  const reason = failure?.reason || fallback || t.noReason;
  // the server's reason is the rule's own title and explanation: the card below says it (in the reader's language)
  const rule = failure?.rule;
  const reasonIsTheRule = !!rule && reason === `${rule.title}. ${rule.explanation}`;
  const submodule = failure?.submodule ?? null;
  return (
    <section className="why-failed stack-sm" aria-label={t.title}>
      <Callout tone="danger">
        <b>{t.title}</b>
        {failure?.step && (
          <div className="small">
            {t.step}: <b>{stepTitle(failure.step)}</b>
          </div>
        )}
        {submodule ? <div>{submoduleText(t, submodule).reason}</div> : !reasonIsTheRule && <div>{reason}</div>}
        {failure?.fix?.url && (
          <div>
            {failure.fix.url.startsWith("/") ? (
              <Link to={failure.fix.url} viewTransition>
                {failure.fix.url === "/github" ? t.openCodeAccess : failure.fix.label}
              </Link>
            ) : (
              <a href={failure.fix.url} target="_blank" rel="noreferrer">
                {failure.fix.label} <ArrowUpRight size={12} className="flip-rtl" />
              </a>
            )}
          </div>
        )}
        <TechnicalDetails text={failure?.technical} />
      </Callout>
      {submodule && <SubmoduleCause found={submodule} />}
      {failure?.rule && !submodule && <Cause rule={failure.rule} />}
      {build && failure && !submodule && failure.kind !== "repository" && (
        <BuildFix project={build.project} build={build.id} />
      )}
      {failure && <Details lines={failure.details} mark={failure.rule?.excerpt_line} />}
      {failure?.lines && <LastLines lines={failure.lines} />}
      {failure?.kind === "repository" && instance && (
        <RepositoryFix instance={instance} repository={failure.repository} />
      )}
    </section>
  );
}
