// The fix a failed build offers (projects/build_fixes.py): the change as a diff, the patch to copy and, when the panel
// may, "Open a pull request with this fix" (from a branch of the panel's own; never a push to the branch itself). Only
// people who may read the branch's logs get an answer (the server decides); nothing is shown when there is no fix.

import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Check, Copy, GitPullRequest } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import type { BuildFixOffer } from "@/api/types";
import { useT } from "@/i18n";
import words from "@/i18n/build-fix";
import { useCan } from "./Session";
import { Button, Callout } from "./app/basics";

/** The class of one line of a unified diff: an added, removed or hunk line, or none. */
export function diffLineClass(line: string): string | undefined {
  if (line.startsWith("+++") || line.startsWith("---")) return "fix-file";
  if (line.startsWith("+")) return "fix-add";
  if (line.startsWith("-")) return "fix-del";
  if (line.startsWith("@@")) return "fix-hunk";
  return undefined;
}

/** "Contents: write and Pull requests: write" from the permissions the GitHub App lacks. */
export function permissionNames(missing: string[], and: string): string {
  const names = missing.map((key) => {
    const words = key.replace(/_/g, " ");
    return `${words.charAt(0).toUpperCase()}${words.slice(1)}: write`;
  });
  return names.length > 1 ? `${names.slice(0, -1).join(", ")} ${and} ${names[names.length - 1]}` : (names[0] ?? "");
}

export function BuildFixView({
  offer,
  mayOpen,
  onOpen,
  opening,
  error,
}: {
  offer: BuildFixOffer;
  mayOpen: boolean;
  onOpen: () => void;
  opening: boolean;
  error?: unknown;
}) {
  const t = useT(words);
  const [copied, setCopied] = useState(false);
  const fix = offer.fix;
  if (!fix) return null;
  const text = t.kinds[fix.id] ?? fix;
  const copy = async () => {
    await navigator.clipboard.writeText(fix.patch).catch(() => undefined);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };
  const captured = Object.entries(fix.captured).filter(([, value]) => value);
  const pulls = offer.pull_requests;
  return (
    <section className="why-cause build-fix stack-sm" aria-label={t.title} data-fix={fix.id}>
      <h3 className="small">{t.title}</h3>
      <p className="small">
        <b>{text.title}.</b> {text.explanation}
      </p>
      {captured.length > 0 && (
        <div className="row-wrap xsmall">
          {captured.map(([key, value]) => (
            <span key={key}>
              {(t.captured as Record<string, string>)[key] ?? key}{" "}
              <bdi dir="ltr">
                <code>{value}</code>
              </bdi>
            </span>
          ))}
        </div>
      )}
      {fix.files.map((file) => (
        <pre key={file.path} className="why-lines fix-diff" dir="ltr" tabIndex={0} aria-label={file.path}>
          {file.diff.split("\n").map((line, i) => (
            <span key={i} className={diffLineClass(line)}>
              {line}
              {"\n"}
            </span>
          ))}
        </pre>
      ))}
      <p className="xsmall faint">{t.review}</p>
      <div className="row-wrap">
        <Button size="sm" icon={copied ? <Check /> : <Copy />} onClick={copy}>
          {copied ? t.copied : t.copyPatch}
        </Button>
        {offer.pull ? (
          <Button asChild size="sm" variant="primary">
            <a href={offer.pull.url} target="_blank" rel="noreferrer">
              <GitPullRequest /> {t.opened(offer.pull.number)} <ArrowUpRight className="flip-rtl" />
            </a>
          </Button>
        ) : (
          pulls.enabled &&
          pulls.allowed &&
          mayOpen && (
            <Button size="sm" variant="primary" icon={<GitPullRequest />} disabled={opening} onClick={onOpen}>
              {opening ? t.opening : t.open}
            </Button>
          )
        )}
      </div>
      {offer.pull && <p className="xsmall muted">{t.openedText}</p>}
      {!offer.pull && pulls.enabled && !pulls.allowed && pulls.missing.length > 0 && (
        <p className="xsmall muted">{t.missing(permissionNames(pulls.missing, t.and))}</p>
      )}
      {!offer.pull && !(pulls.enabled && pulls.allowed) && <p className="xsmall faint">{t.applyHint}</p>}
      {error ? <Callout tone="danger">{errorText(error)}</Callout> : null}
    </section>
  );
}

const fixUrl = (project: string, build: string) =>
  `/projects/${encodeURIComponent(project)}/builds/${encodeURIComponent(build)}/fix`;

export function BuildFix({ project, build }: { project: string; build: string }) {
  const can = useCan();
  const key = ["build-fix", project, build];
  const offer = useQuery({
    queryKey: key,
    queryFn: () => api.get<BuildFixOffer>(fixUrl(project, build)),
    retry: false,
    staleTime: 60_000,
  });
  const open = useCall(() => api.post(`${fixUrl(project, build)}/pull-request`, {}), [key]);
  if (!offer.data) return null;
  return (
    <BuildFixView
      offer={offer.data}
      mayOpen={can("instances.update")}
      onOpen={() => open.mutate(undefined)}
      opening={open.isPending}
      error={open.error}
    />
  );
}
