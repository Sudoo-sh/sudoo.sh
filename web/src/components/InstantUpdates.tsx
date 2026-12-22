// "Instant updates" on the GitHub access page: each repository's own webhook. Setting one up shows its address and
// its secret once, with the steps on GitHub; the list says whether its messages arrive (GET /push-messages).

import { ArrowUpRight, Copy, FolderGit2, KeyRound, Plus, Trash2, Zap } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall, usePushMessages } from "@/api/queries";
import type { PushRepository, PushSecret } from "@/api/types";
import { Button, Callout, CopyField, Empty, Field, Skeleton, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instant-updates";
import { ago } from "@/lib/format";

const KEY = [["push-messages"]] as const;
const TONE = {
  off: undefined,
  waiting: "accent",
  ready: "accent",
  working: "positive",
  missed: "caution",
  failing: "negative",
} as const;

function Steps({ made, onClose }: { made: PushSecret & { changed: boolean }; onClose: () => void }) {
  const t = useT(words);
  const c = useT(common).common;
  const toast = useToast();
  const url = made.changed ? made.page_url : made.new_page_url;
  const list = made.changed ? t.changeSteps : t.steps;
  // for somebody else with admin rights on the repository: the steps as text, never the secret
  const send = async () => {
    const lines = [
      t.sendOpen(url),
      ...list((text) => text)
        .slice(1)
        .map((step) => step.join("")),
    ];
    const text = [t.sendTitle(made.name), t.sendAddress(made.address), ...lines.map((line, n) => `${n + 1}. ${line}`)];
    await navigator.clipboard.writeText([...text, t.sendSecret].join("\n"));
    toast("success", t.stepsCopied, t.stepsCopiedText);
  };
  const word = (text: string) => (
    <b key={text} dir="ltr">
      {text}
    </b>
  );
  return (
    <Modal
      title={t.stepsTitle(made.name)}
      description={t.stepsText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.done}</Button>
          <Button asChild variant="primary">
            <a href={url} target="_blank" rel="noreferrer">
              {t.open} <ArrowUpRight className="flip-rtl" />
            </a>
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.address}>
          <CopyField value={made.address} block />
        </Field>
        <Field label={t.secret}>
          <CopyField value={made.secret} block />
        </Field>
        <Callout tone="warning">{t.once}</Callout>
        <ol className="instant-steps small">
          {list(word).map((step, n) => (
            <li key={n}>{step}</li>
          ))}
        </ol>
        <p className="small muted">{t.after}</p>
        <div className="stack-xs">
          <p className="small muted">{t.someoneElse}</p>
          <div>
            <Button size="sm" icon={<Copy />} onClick={() => void send()}>
              {t.copySteps}
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  );
}

function Details({ entry }: { entry: PushRepository }) {
  const t = useT(words);
  const via = entry.via === "app" ? t.viaApp : entry.via === "shared" ? t.viaShared : "";
  const refused = entry.last_refused;
  return (
    <div className="stack-xs small muted">
      {(entry.set_up || entry.last_push) && (
        <span>
          {entry.last_push ? t.lastPush(ago(entry.last_push.at), entry.last_push.branch) : t.noPush}
          {via && ` · ${via}`}
        </span>
      )}
      {entry.missed && <span>{t.missed(ago(entry.missed.at), entry.missed.branch)}</span>}
      {refused && <span>{t.lastRefused(ago(refused.at), t.reasons[refused.reason] ?? refused.reason)}</span>}
      {entry.address_changed && <span>{t.addressChanged}</span>}
      <span className="xsmall faint">{t.everyMinutes(String(entry.check_minutes))}</span>
    </div>
  );
}

export function InstantUpdates() {
  const { data, isPending } = usePushMessages();
  const toast = useToast();
  const [adding, setAdding] = useState(false);
  const [repo, setRepo] = useState("");
  const [made, setMade] = useState<(PushSecret & { changed: boolean }) | null>(null);
  const setUp = useCall((name: string) => api.post<PushSecret>("/push-messages", { repo: name }), KEY);
  const rotate = useCall((rid: string) => api.post<PushSecret>(`/push-messages/${rid}/secret`), KEY);
  const remove = useCall((rid: string) => api.del(`/push-messages/${rid}`), KEY);
  const t = useT(words);
  const c = useT(common).common;
  const [confirm, askDialog] = useConfirm();
  const failed = (error: unknown) => toast("error", t.notDone, errorText(error));
  const start = (name: string) =>
    setUp.mutate(name, {
      onSuccess: (answer) => {
        setAdding(false);
        setRepo("");
        setMade({ ...answer, changed: false });
      },
      onError: failed,
    });
  const newSecret = async (entry: PushRepository) => {
    if (await confirm(t.confirmSecret(entry.name), { action: t.newSecret }))
      rotate.mutate(entry.repo, {
        onSuccess: (answer) => setMade({ ...answer, changed: true }),
        onError: failed,
      });
  };
  const end = async (entry: PushRepository) => {
    if (await confirm(t.confirmRemove(entry.name), { action: t.remove, danger: true }))
      remove.mutate(entry.repo, { onSuccess: () => toast("success", t.removed), onError: failed });
  };
  return (
    <section className="card rise" id="instant-updates" data-testid="instant-updates">
      {askDialog}
      <div className="card-head">
        <Zap />
        <h2>{t.title}</h2>
        <span className="sub">{t.sub}</span>
        <span className="spacer" />
        <Button size="sm" icon={<Plus />} onClick={() => setAdding(true)}>
          {t.another}
        </Button>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {data?.addressMayChange && <Callout tone="warning">{t.mayChange}</Callout>}
        {isPending ? (
          <Skeleton height={120} />
        ) : !data?.repositories.length ? (
          <Empty icon={<FolderGit2 />} title={t.none}>
            {t.noneText}
          </Empty>
        ) : (
          <ul className="instant-list">
            {data.repositories.map((entry) => (
              <li key={entry.repo}>
                <div className="stack-xs">
                  <span className="row-wrap">
                    <span className="mono" dir="ltr">
                      {entry.name}
                    </span>
                    <Tag tone={TONE[entry.state]}>{t.states[entry.state]}</Tag>
                  </span>
                  <Details entry={entry} />
                </div>
                <div className="row-wrap">
                  {entry.set_up ? (
                    <>
                      <Button asChild variant="ghost" size="sm">
                        <a href={entry.page_url} target="_blank" rel="noreferrer">
                          {t.page} <ArrowUpRight className="flip-rtl" />
                        </a>
                      </Button>
                      <Button
                        size="sm"
                        icon={<KeyRound />}
                        loading={rotate.isPending && rotate.variables === entry.repo}
                        onClick={() => void newSecret(entry)}
                      >
                        {t.newSecret}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        icon={<Trash2 />}
                        aria-label={t.remove}
                        onClick={() => void end(entry)}
                      />
                    </>
                  ) : (
                    <Button
                      size="sm"
                      icon={<Zap />}
                      loading={setUp.isPending && setUp.variables === entry.name}
                      onClick={() => start(entry.name)}
                    >
                      {t.setUp}
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
      {adding && (
        <Modal
          title={t.addTitle}
          onClose={() => setAdding(false)}
          footer={
            <>
              <Button onClick={() => setAdding(false)}>{c.cancel}</Button>
              <Button
                variant="primary"
                icon={<Zap />}
                loading={setUp.isPending}
                disabled={!repo.trim()}
                onClick={() => start(repo.trim())}
              >
                {t.setUp}
              </Button>
            </>
          }
        >
          <Field label={t.repository} hint={<span dir="ltr">{t.repositoryHint}</span>}>
            <Input dir="ltr" autoFocus value={repo} onChange={(e) => setRepo(e.target.value)} />
          </Field>
        </Modal>
      )}
      {made && <Steps made={made} onClose={() => setMade(null)} />}
    </section>
  );
}
