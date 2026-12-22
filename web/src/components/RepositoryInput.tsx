// The field where a form asks for a repository (New project, New instance, connecting an instance to a repository): an
// address typed or pasted, or one of the connected repositories below it, however each is connected
// (GET /github/repositories). Its last line connects another one, which is then chosen by itself.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, FolderGit2, Lock, Plug } from "lucide-react";
import { useRef, useState, type KeyboardEvent } from "react";
import { api } from "@/api/client";
import type { GitHubRepository } from "@/api/types";
import { ConnectRepository } from "@/components/ConnectRepository";
import { useCan } from "@/components/Session";
import { Tag } from "@/components/app/basics";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import { iso } from "@/i18n/plural";
import words from "@/i18n/repository-input";
import { useDebounced } from "@/lib/debounced";

const ADDRESS = /^(https:\/\/|git@)/;
const ASK_AGAIN_MS = 5000; // while GitHub has not told all of its repositories

export type Picked = Pick<GitHubRepository, "url" | "default_branch">;

function useRepositories(typed: string) {
  const search = useDebounced(typed, 250);
  const { data } = useQuery({
    queryKey: ["github-repositories", search],
    queryFn: () => api.page<GitHubRepository[]>(`/github/repositories?q=${encodeURIComponent(search)}`),
    staleTime: 60_000,
    retry: false,
    placeholderData: (before) => before,
    refetchInterval: (query) => (query.state.data?.meta?.complete === false ? ASK_AGAIN_MS : false),
  });
  return {
    loaded: !!data,
    repositories: data?.data ?? [],
    complete: data?.meta?.complete !== false,
    installations: (data?.meta?.installations ?? []) as { account: string; settings_url: string }[],
  };
}

export function RepositoryInput({
  value,
  onChange,
  onPick,
  onConnected,
  invalid,
}: {
  value: string;
  onChange: (value: string) => void;
  /** one of the list, or one connected just now (its default branch is not known yet) */
  onPick: (repository: Picked) => void;
  /** the repository in the field can be read since a moment ago */
  onConnected?: () => void;
  invalid?: boolean;
}) {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [connecting, setConnecting] = useState<{ repository?: string } | null>(null);
  const readable = useRef("");
  const box = useRef<HTMLDivElement>(null);
  const typed = value.trim();

  const move = (event: KeyboardEvent) => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const stops = [...box.current!.querySelectorAll<HTMLElement>("input, .repo-picker button")];
    const next = stops[stops.indexOf(document.activeElement as HTMLElement) + (event.key === "ArrowDown" ? 1 : -1)];
    if (!next) return;
    event.preventDefault();
    next.focus();
  };
  const pick = (repository: Picked) => {
    setOpen(false);
    onPick(repository);
  };
  const connect = (repository?: string) => {
    readable.current = "";
    setOpen(false);
    setConnecting({ repository });
  };
  return (
    <div
      ref={box}
      className="stack-sm"
      onKeyDown={connecting ? undefined : move}
      onBlur={(event) => {
        if (!box.current?.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <Input
        dir="ltr"
        autoFocus
        placeholder="https://github.com/acme/odoo-addons"
        value={value}
        aria-invalid={invalid}
        onChange={(event) => {
          onChange(event.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
      />
      {open && !ADDRESS.test(typed) && <RepositoryList typed={typed} onPick={pick} onConnect={connect} />}
      {connecting && (
        <ConnectRepository
          repository={connecting.repository}
          keepPage
          onReadable={(name) => (readable.current = name)}
          onClose={() => {
            setConnecting(null);
            if (!readable.current) return;
            void client.invalidateQueries({ queryKey: ["repository-setup"] });
            pick({ url: `https://github.com/${readable.current}`, default_branch: null });
            onConnected?.();
          }}
        />
      )}
    </div>
  );
}

function RepositoryList({
  typed,
  onPick,
  onConnect,
}: {
  typed: string;
  onPick: (repository: GitHubRepository) => void;
  onConnect: (repository?: string) => void;
}) {
  const t = useT(words);
  const can = useCan();
  const { loaded, repositories, complete, installations } = useRepositories(typed);
  const mayConnect = can("github.manage");
  if (!loaded) return null;
  return (
    <>
      {(repositories.length > 0 || mayConnect) && (
        <div className="repo-picker">
          {repositories.length > 0 ? (
            <ul aria-label={t.label}>
              {repositories.map((r) => (
                <li key={r.full_name}>
                  <Line
                    repository={r}
                    onChoose={() => (r.status === "unfinished" && r.can_connect ? onConnect(r.full_name) : onPick(r))}
                  />
                </li>
              ))}
            </ul>
          ) : (
            <p className="xsmall faint">{typed ? t.noMatch(typed) : t.none}</p>
          )}
          {mayConnect && (
            <button type="button" className="another" onClick={() => onConnect()}>
              <Plug /> {repositories.length || typed ? t.another : t.first}
            </button>
          )}
        </div>
      )}
      {!mayConnect && !repositories.length && typed && <p className="xsmall faint">{t.noMatch(typed)}</p>}
      {!complete && (
        <p className="xsmall faint" role="status">
          {t.incomplete}
        </p>
      )}
      {installations.length > 0 && (
        <p className="xsmall faint row-wrap" style={{ gap: 8 }}>
          {t.notListed}
          {installations.map((i) => (
            <a
              key={i.account}
              href={i.settings_url}
              target="_blank"
              rel="noreferrer"
              className="row"
              style={{ gap: 2 }}
            >
              <bdi>{i.account}</bdi> <ArrowUpRight size={12} className="flip-rtl" />
            </a>
          ))}
        </p>
      )}
    </>
  );
}

function Line({ repository: r, onChoose }: { repository: GitHubRepository; onChoose: () => void }) {
  const t = useT(words);
  return (
    <button type="button" onClick={onChoose}>
      <FolderGit2 />
      <span className="what">
        <span className="row">
          <bdi className="name truncate">{r.full_name}</bdi>
          {r.private && <Lock size={12} aria-label={t.private} />}
        </span>
        <span className="desc truncate">
          {r.connected_by === "public" && r.status !== "connected" ? t.notYet : t.by[r.connected_by]}
          {r.project && ` · ${t.usedBy(iso(r.project.name))}`}
          {r.description && (
            <>
              {" · "}
              <bdi>{r.description}</bdi>
            </>
          )}
        </span>
      </span>
      {r.status !== "connected" && (
        <Tag tone={r.status === "attention" ? "negative" : "caution"}>{t.status[r.status]}</Tag>
      )}
    </button>
  );
}
