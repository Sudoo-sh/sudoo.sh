// "Repositories" on the Code access page: every repository with how it is connected and whether its pushes arrive
// (GET /push-messages). One way per repository: the line and its menu show only that one, and "Change how it's
// connected" the other (components/ConnectRepository.tsx).

import { ArrowUpRight, Copy, Ellipsis, FolderGit2, KeyRound, Plug, Plus, Repeat, Trash2, X, Zap } from "lucide-react";
import { api, errorText } from "@/api/client";
import { useCall, useDeployKeys, usePushMessages } from "@/api/queries";
import type { PushRepository } from "@/api/types";
import { ConnectRepository, type ConnectRepositoryProps } from "@/components/ConnectRepository";
import { Button, Callout, Empty, Skeleton, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { Menu, MenuItem, MenuSeparator, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import words from "@/i18n/connect-repository";
import keyWords from "@/i18n/github";
import pushWords from "@/i18n/instant-updates";
import { ago } from "@/lib/format";

const LISTS = [["push-messages"], ["deploy-keys"]] as const;
const TONE = { connected: "positive", unfinished: "caution", attention: "negative" } as const;

export type Opened = Pick<ConnectRepositoryProps, "repository" | "change" | "renew" | "asked">;

/** Why it needs attention; then, smaller, how it is connected and what is known about its pushes. */
function Details({ entry }: { entry: PushRepository }) {
  const t = useT(pushWords);
  const l = useT(words).list;
  const via = entry.via === "app" ? t.viaApp : entry.via === "shared" ? t.viaShared : "";
  const refused = entry.last_refused;
  const atOnce = entry.app_tells || entry.state === "working" || entry.state === "ready";
  const how = entry.connected_by !== "public" || entry.status !== "connected" ? l.by[entry.connected_by] : l.public;
  return (
    <div className="stack-xs small">
      {entry.problem === "unread" && <span>{l.unread}</span>}
      {entry.problem === "missed" && entry.missed && <span>{t.missed(ago(entry.missed.at), entry.missed.branch)}</span>}
      {refused && <span>{t.lastRefused(ago(refused.at), t.reasons[refused.reason] ?? refused.reason)}</span>}
      {entry.address_changed && <span>{t.addressChanged}</span>}
      <span className="muted">
        {how}
        {atOnce && entry.status === "connected" && ` · ${l.atOnce}`}
      </span>
      <span className="xsmall faint">
        {entry.last_push
          ? `${t.lastPush(ago(entry.last_push.at), entry.last_push.branch)}${via && ` · ${via}`} · `
          : entry.set_up || entry.app_tells
            ? `${t.noPush} · `
            : ""}
        {t.everyMinutes(String(entry.check_minutes))}
      </span>
    </div>
  );
}

/** The one thing to do next about a connection, if anything. */
function nextStep(entry: PushRepository, all: (typeof words)["en"]): [string, Partial<Opened>] | null {
  const t = all.list;
  if (entry.setup === "github" || entry.setup === "key") return [t.finish, {}];
  if (entry.problem === "unread") return [t.again, { change: entry.connected_by !== "public" }];
  if (entry.problem === "refused" || entry.problem === "address") return [t.newSecret, { renew: true }];
  if (entry.status === "unfinished") return [all.connectThis, {}];
  return (entry.state === "off" || entry.setup === "messages") && !entry.app_tells && !entry.problem
    ? [t.getPushes, {}]
    : null;
}

export function Repositories({ opened, onOpen }: { opened: Opened | null; onOpen: (opened: Opened | null) => void }) {
  const { data, isPending } = usePushMessages();
  const { data: keys } = useDeployKeys();
  const toast = useToast();
  const removeKey = useCall((rid: string) => api.del(`/deploy-keys/${rid}`), LISTS);
  const removePushes = useCall((rid: string) => api.del(`/push-messages/${rid}`), LISTS);
  const stop = useCall((rid: string) => api.del(`/repository-setup/${rid}`), LISTS);
  const all = useT(words);
  const t = all.list;
  const p = useT(pushWords);
  const k = useT(keyWords).keys;
  const [confirm, askDialog] = useConfirm();
  const failed = (error: unknown) => toast("error", p.notDone, errorText(error));
  const ask = async (question: string, action: string, run: typeof stop, entry: PushRepository, told: string) => {
    if (await confirm(question, { action, danger: true }))
      run.mutate(entry.repo, { onSuccess: () => toast("success", told), onError: failed });
  };

  const line = (entry: PushRepository) => {
    const key = keys?.find((found) => found.repo === entry.repo);
    const next = nextStep(entry, all);
    return (
      <li key={entry.repo}>
        <div className="stack-xs">
          <span className="row-wrap">
            <span className="mono" dir="ltr">
              {entry.name}
            </span>
            <Tag tone={TONE[entry.status]}>{t.status[entry.status]}</Tag>
          </span>
          <Details entry={entry} />
        </div>
        <div className="row-wrap">
          {next && (
            <Button
              size="sm"
              variant={entry.status === "connected" ? "default" : "primary"}
              icon={next[0] === t.getPushes ? <Zap /> : <Plug />}
              onClick={() => onOpen({ repository: entry.name, ...next[1] })}
            >
              {next[0]}
            </Button>
          )}
          <Menu
            trigger={() => <Button size="sm" variant="ghost" icon={<Ellipsis />} aria-label={t.more(entry.name)} />}
          >
            {() => (
              <>
                {(entry.connected_by !== "public" || entry.set_up) && (
                  <MenuItem onSelect={() => onOpen({ repository: entry.name, change: true })}>
                    <Repeat className="flip-rtl" /> {t.change}
                  </MenuItem>
                )}
                {entry.set_up && (
                  <MenuItem onSelect={() => onOpen({ repository: entry.name, renew: true })}>
                    <KeyRound /> {t.newSecret}
                  </MenuItem>
                )}
                {key && (
                  <MenuItem
                    onSelect={() =>
                      void navigator.clipboard
                        .writeText(key.public_key)
                        .then(() => toast("success", all.code.copied), failed)
                    }
                  >
                    <Copy /> {t.copyKey}
                  </MenuItem>
                )}
                {key && (
                  <MenuItem asChild>
                    <a href={key.github_url.replace(/\/new$/, "")} target="_blank" rel="noreferrer">
                      <ArrowUpRight className="flip-rtl" /> {t.keyPage}
                    </a>
                  </MenuItem>
                )}
                {(entry.set_up || !key) && (
                  <MenuItem asChild>
                    <a href={entry.page_url} target="_blank" rel="noreferrer">
                      <ArrowUpRight className="flip-rtl" /> {t.hookPage}
                    </a>
                  </MenuItem>
                )}
                {(entry.setup || entry.set_up || key) && <MenuSeparator />}
                {entry.setup && (
                  <MenuItem
                    onSelect={() => void ask(t.confirmDismiss(entry.name), t.dismiss, stop, entry, t.dismissed)}
                  >
                    <X /> {t.dismiss}
                  </MenuItem>
                )}
                {entry.set_up && (
                  <MenuItem
                    danger
                    onSelect={() => void ask(p.confirmRemove(entry.name), p.remove, removePushes, entry, p.removed)}
                  >
                    <Zap /> {t.stopPushes}
                  </MenuItem>
                )}
                {key && (
                  <MenuItem
                    danger
                    onSelect={() => void ask(k.confirmDelete(entry.name), t.deleteKey, removeKey, entry, k.deleted)}
                  >
                    <Trash2 /> {t.deleteKey}
                  </MenuItem>
                )}
              </>
            )}
          </Menu>
        </div>
      </li>
    );
  };

  return (
    <section className="card rise" id="repositories" data-tour="github-keys" data-testid="repositories">
      {askDialog}
      <div className="card-head">
        <FolderGit2 />
        <h2>{t.title}</h2>
        <span className="spacer" />
        <Button size="sm" variant="primary" icon={<Plus />} onClick={() => onOpen({})}>
          {all.connect}
        </Button>
      </div>
      <div className="card-body stack">
        {data?.addressMayChange && <Callout tone="warning">{p.mayChange}</Callout>}
        {isPending ? (
          <Skeleton height={120} />
        ) : !data?.repositories.length ? (
          <Empty icon={<FolderGit2 />} title={t.none}>
            {t.noneText}
          </Empty>
        ) : (
          <ul className="instant-list">{data.repositories.map(line)}</ul>
        )}
      </div>
      {opened && <ConnectRepository {...opened} onClose={() => onOpen(null)} />}
    </section>
  );
}
