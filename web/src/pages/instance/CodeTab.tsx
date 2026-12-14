// The Code tab of an instance's page (pages/Instance.tsx): the branch, its recent commits and the code actions.

import { ArrowUpRight, Check, Copy, GitCommitHorizontal, Layers, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { type Instance } from "@/api/types";
import { Button, Empty } from "@/components/app/basics";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { useConfirm } from "@/components/app/confirm";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { ago, fullDateTime } from "@/lib/format";
import { commitPage } from "@/lib/git";

type Commit = NonNullable<Instance["recent_commits"]>[number];

/** One commit: its message, then its short hash (a link to the commit when the repository's page is known, else a
 *  button that copies it), its author and when, as a relative time with the full date and time on hover. */
function CommitRow({ commit, latest, repository }: { commit: Commit; latest: boolean; repository: string | null }) {
  const t = useT(words).code;
  const c = useT(common).common;
  const [copied, setCopied] = useState(false);
  const date = /^\d{4}-\d\d-\d\dT/.test(commit.when) ? new Date(commit.when) : null;
  const valid = date && !Number.isNaN(date.getTime());
  const page = commitPage(repository, commit.full_sha || commit.sha);
  const copy = async () => {
    await navigator.clipboard.writeText(commit.full_sha || commit.sha).catch(() => undefined);
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  };
  return (
    <li className="commit">
      <span className={`node ${latest ? "done" : ""}`}>
        <GitCommitHorizontal />
      </span>
      <div className="commit-body">
        <div className="commit-message truncate" title={commit.subject}>
          <bdi>{commit.subject}</bdi>
        </div>
        <div className="commit-meta xsmall">
          {page ? (
            <a className="commit-sha" href={page} target="_blank" rel="noreferrer" dir="ltr" title={t.openCommit}>
              {commit.sha}
              <ArrowUpRight aria-hidden="true" />
            </a>
          ) : (
            <button
              type="button"
              className="commit-sha"
              dir="ltr"
              onClick={copy}
              title={copied ? c.copied : t.copyCommit}
              aria-label={copied ? c.copied : t.copyCommit}
            >
              {commit.sha}
              {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
            </button>
          )}
          <span className="faint" aria-hidden="true">
            ·
          </span>
          <bdi className="faint truncate">{commit.author}</bdi>
          <span className="faint" aria-hidden="true">
            ·
          </span>
          {valid ? (
            <time className="faint nowrap" dateTime={commit.when} title={fullDateTime(commit.when)}>
              {ago(commit.when)}
            </time>
          ) : (
            <span className="faint nowrap">{commit.when}</span>
          )}
        </div>
      </div>
    </li>
  );
}

export function CodeTab({
  instance,
  canAdd,
  canRemove,
  busy,
  onAdd,
  act,
}: {
  instance: Instance;
  canAdd: boolean;
  canRemove: boolean;
  busy: boolean;
  onAdd: () => void;
  act: (action: string, title: string, body?: Record<string, unknown>) => void;
}) {
  const all = useT(words);
  const t = all.code;
  const [confirm, askDialog] = useConfirm();
  return (
    <div className="grid-2" style={{ alignItems: "start" }}>
      {askDialog}
      <div className="card">
        <div className="card-head">
          <h2>{t.commits}</h2>
          <span className="sub mono">{instance.git.branch}</span>
        </div>
        {instance.recent_commits?.length ? (
          <ol className="timeline card-body">
            {instance.recent_commits.map((c, i) => (
              <CommitRow key={c.sha} commit={c} latest={i === 0} repository={instance.git.repository} />
            ))}
          </ol>
        ) : (
          <Empty icon={<GitCommitHorizontal />} title={t.noCommits}>
            {t.noCommitsText}
          </Empty>
        )}
      </div>
      <div className="card">
        <div className="card-head">
          <h2>{t.submodules}</h2>
          <span className="spacer" />
          {canAdd && (
            <Button size="sm" icon={<Plus />} disabled={busy || !instance.git.repository} onClick={onAdd}>
              {t.add}
            </Button>
          )}
        </div>
        {instance.submodules?.length ? (
          <Table>
            <TableBody>
              {instance.submodules.map((s) => (
                <TableRow key={s.path}>
                  <TableCell>
                    <div className="mono" dir="ltr">
                      {s.path}
                    </div>
                    <div className="xsmall faint truncate" dir="ltr">
                      {s.url}
                    </div>
                  </TableCell>
                  <TableCell className="mono xsmall">{s.sha}</TableCell>
                  <TableCell className="actions">
                    {canRemove && (
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<Trash2 />}
                        disabled={busy}
                        aria-label={t.remove}
                        onClick={() =>
                          void confirm(t.removeConfirm(s.path), { action: t.remove, danger: true }).then((yes) => {
                            if (yes) act("remove-submodule", all.jobs.removeSubmodule, { path: s.path });
                          })
                        }
                      />
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <Empty icon={<Layers />} title={t.noSubmodules}>
            {t.noSubmodulesText}
          </Empty>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- logs
