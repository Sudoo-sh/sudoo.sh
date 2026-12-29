// The code access check of the create forms (the New instance page, a branch's Create instance dialog): as soon as a
// repository and a branch are chosen, the server checks that it can read the repository, that the branch exists and
// that every submodule's repository can be read (GET /repositories/access-check, repos/access_check.py; the result is
// kept a short while, CREATE_ACCESS_CHECK_CACHE_SECONDS). A problem is shown with its fix and "Check again", and the
// form keeps Create disabled ("blocking") until it is solved or while the first answer is on its way. A check that
// could not run does not block: the creation checks again first.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, CircleCheck, RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "@/api/client";
import type { AccessCheck, AccessProblem } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { ConnectRepositoryButton } from "@/components/ConnectRepository";
import { useCan } from "@/components/Session";
import { TechnicalDetails } from "@/components/WhyItFailed";
import { useT } from "@/i18n";
import words from "@/i18n/access-check";
import { looksLikeRepository } from "@/lib/connect-repository";
import { serverReason } from "@/lib/server-reasons";

const path = (url: string, branch: string, refresh = false) =>
  `/repositories/access-check?url=${encodeURIComponent(url)}&branch=${encodeURIComponent(branch)}` +
  (refresh ? "&refresh=true" : "");

/** The check for `url` and `branch` (nothing while either is empty): the answer, whether Create must wait, and
 *  "Check again" (asks the server anew, past its short memory). */
export function useCodeAccessCheck(url: string, branch: string) {
  const client = useQueryClient();
  const key = ["access-check", url, branch];
  const wanted = !!url && !!branch;
  const query = useQuery({
    queryKey: key,
    queryFn: () => api.get<AccessCheck>(path(url, branch)),
    enabled: wanted,
    staleTime: 60_000,
    retry: false,
  });
  const [again, setAgain] = useState(false);
  const checkAgain = () => {
    setAgain(true);
    api
      .get<AccessCheck>(path(url, branch, true))
      .then((found) => client.setQueryData(key, found))
      .catch(() => undefined)
      .finally(() => setAgain(false));
  };
  const data = wanted ? query.data : undefined;
  const pending = wanted && query.isPending && !query.isError;
  const problem = !!data && data.enabled && !data.ok;
  return {
    data,
    pending,
    failed: wanted && query.isError,
    checking: pending || again,
    blocking: pending || problem,
    checkAgain,
  };
}

export type CodeAccess = ReturnType<typeof useCodeAccessCheck>;

/** One problem in the reader's language (the server's own words for those this web app does not know). */
function problemText(t: (typeof words)["en"], found: AccessProblem): { message: string; hint: string } {
  const repository = found.repository ?? "";
  if (found.code === "access" && repository)
    return { message: t.problems.access(repository), hint: t.problems.accessHint };
  if (found.code === "branch" && repository)
    return { message: t.problems.branch(found.branch ?? "", repository), hint: t.problems.branchHint };
  if (found.code === "submodule_access" && repository && found.path)
    return {
      message: t.problems.submoduleAccess(found.path, repository),
      hint: t.problems.submoduleAccessHint(repository),
    };
  return { message: serverReason(found.message), hint: found.hint === found.message ? "" : serverReason(found.hint) };
}

/** The way out of a problem. A repository the panel cannot read is connected right here, by those who may. */
function Fix({ problem, onReady }: { problem: AccessProblem; onReady: () => void }) {
  const t = useT(words);
  const can = useCan();
  if (looksLikeRepository(problem.repository ?? "") && problem.code !== "branch" && can("github.manage"))
    return <ConnectRepositoryButton repository={problem.repository!} onReady={onReady} />;
  const fix = problem.fix;
  if (!fix?.url) return null;
  const label = fix.url === "/github" ? t.openCodeAccess : fix.label;
  return fix.url.startsWith("/") ? (
    <Button asChild size="sm">
      <Link to={fix.url} viewTransition>
        {label}
      </Link>
    </Button>
  ) : (
    <Button asChild size="sm">
      <a href={fix.url} target="_blank" rel="noreferrer">
        {label} <ArrowUpRight className="flip-rtl" />
      </a>
    </Button>
  );
}

/** What the check found, for the form: nothing before a branch is chosen, "checking", a positive line, or the
 *  problems with their fix and "Check again". */
export function CodeAccessNotice({ access }: { access: CodeAccess }) {
  const t = useT(words);
  if (access.pending) return <p className="small muted">{t.checking}</p>;
  if (access.failed) return <p className="small muted">{t.couldNotCheck}</p>;
  const data = access.data;
  if (!data || !data.enabled) return null;
  if (data.ok)
    return (
      <p className="small row" style={{ gap: 6 }} data-testid="code-access-ok">
        <CircleCheck size={16} color="var(--positive)" /> {t.ok}
      </p>
    );
  return (
    <div className="stack-sm" role="alert" data-testid="code-access-problem">
      <Callout tone="danger">
        <b>{t.title}</b>
        {data.problems.map((found, index) => {
          const text = problemText(t, found);
          return (
            <div key={`${found.code}-${index}`} className="stack-sm">
              <div>{text.message}</div>
              {text.hint && <div className="small">{text.hint}</div>}
              <TechnicalDetails text={found.technical} />
            </div>
          );
        })}
        <div className="small muted">{t.waiting}</div>
      </Callout>
      <div className="row-wrap" style={{ gap: 8 }}>
        {(() => {
          const found = data.problems.find((p) => p.fix?.url || (p.repository && p.code !== "branch"));
          return found ? <Fix problem={found} onReady={access.checkAgain} /> : null;
        })()}
        <Button size="sm" icon={<RefreshCw />} loading={access.checking} onClick={access.checkAgain}>
          {t.checkAgain}
        </Button>
      </div>
    </div>
  );
}
