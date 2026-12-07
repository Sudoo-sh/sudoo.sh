// The Suggestions page (/suggestions): ideas from everyone of the company (src/sudoo/sales/suggestions.py), most
// votes first. Everyone submits, votes and comments; leads set the status with a reply. Client accounts never see it.

import { Avatar } from "@/components/Avatar";
import { Lightbulb, MessageSquare, Plus, Reply, Trash2, ChevronUp } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import {
  salesKeys,
  usePeople,
  useSales,
  useSuggestions,
  type Suggestion,
  type SuggestionKind,
  type SuggestionStatus,
} from "@/api/sales";
import { Page, PageHead, useCan } from "@/components/Shell";
import { PeoplePicker } from "@/components/PeoplePicker";
import { Button, Empty, Field, LoadFailed, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { ago } from "@/lib/format";
import { SUGGESTIONS_TOUR } from "@/lib/tour";

const KINDS: SuggestionKind[] = ["feature", "product", "starter_data", "other"];
const STATUSES: SuggestionStatus[] = ["new", "planned", "done", "declined"];
const TONE = { new: undefined, planned: "accent", done: "positive", declined: "negative" } as const;

export function SuggestionsPage() {
  const t = useT(words).suggestions;
  const { data, isPending, isError, error, refetch } = useSuggestions();
  const [filter, setFilter] = useState<SuggestionStatus | "">("");
  const [creating, setCreating] = useState(false);
  const shown = (data?.items ?? []).filter((item) => !filter || item.status === filter);
  const can = useCan();
  return (
    <Page>
      <PageHead
        title={t.title}
        tour={SUGGESTIONS_TOUR}
        actions={
          <Button variant="primary" icon={<Plus />} onClick={() => setCreating(true)} data-tour="suggestions-new">
            {t.new}
          </Button>
        }
      >
        {t.lead}
      </PageHead>
      <div data-tour="suggestions-filter">
        <Segmented
          value={filter}
          onChange={setFilter}
          options={[
            { value: "" as const, label: t.filterAll },
            ...STATUSES.map((value) => ({ value, label: t.status[value] })),
          ]}
        />
      </div>
      {isError && !data ? (
        <section className="card rise">
          <LoadFailed error={error} onRetry={refetch} />
        </section>
      ) : isPending ? (
        <Skeleton height={160} />
      ) : !shown.length ? (
        <section className="card rise">
          <Empty
            icon={<Lightbulb />}
            title={t.none}
            action={
              <Button icon={<Plus />} onClick={() => setCreating(true)}>
                {t.new}
              </Button>
            }
          >
            {t.noneText}
          </Empty>
        </section>
      ) : (
        <div className="sales-board">
          {shown.map((item, index) => (
            <Idea key={item.id} item={item} lead={data.lead} first={index === 0} />
          ))}
        </div>
      )}
      {can("suggestions.manage") && <LeadsCard />}
      {creating && <NewSuggestion onClose={() => setCreating(false)} />}
    </Page>
  );
}

function Idea({ item, lead, first }: { item: Suggestion; lead: boolean; first: boolean }) {
  const t = useT(words).suggestions;
  const toast = useToast();
  const [comment, setComment] = useState("");
  const [open, setOpen] = useState(false);
  const [answering, setAnswering] = useState(false);
  const [confirm, askDialog] = useConfirm();
  const path = `/suggestions/${encodeURIComponent(item.id)}`;
  const refresh = [salesKeys.suggestions];
  const vote = useCall((on: boolean) => api.post(`${path}/vote`, { on }), refresh);
  const say = useCall(() => api.post(`${path}/comments`, { text: comment }), refresh);
  const remove = useCall(() => api.del(path), refresh);
  return (
    <article className="card rise sales-idea card-body" data-tour={first ? "suggestions-card" : undefined}>
      {askDialog}
      <button
        type="button"
        className="sales-vote"
        aria-pressed={item.voted}
        aria-label={item.voted ? t.voted : t.vote}
        onClick={() => vote.mutate(!item.voted)}
      >
        <ChevronUp />
        <b>{item.votes}</b>
      </button>
      <div>
        <div className="row-wrap">
          <h3 className="spacer">
            <bdi>{item.title}</bdi>
          </h3>
          <Tag>{t.kinds[item.kind]}</Tag>
          <Tag tone={TONE[item.status]}>{t.status[item.status]}</Tag>
        </div>
        <div className="xsmall faint row" style={{ gap: 6 }}>
          <Avatar name={item.by_name} picture={item.by_picture_url} size={20} className="avatar avatar-sm" />
          <span>
            <bdi>{item.by_name}</bdi> · {ago(item.at)} · {t.votes(item.votes)}
          </span>
        </div>
        {item.body && (
          <p className="small" dir="auto" style={{ whiteSpace: "pre-wrap" }}>
            {item.body}
          </p>
        )}
        {item.reply && (
          <div className="sales-reply">
            <div className="xsmall faint">{t.leadReply(item.reply.by_name)}</div>
            <div dir="auto">{item.reply.text}</div>
          </div>
        )}
        <div className="row-wrap" style={{ marginTop: 8 }}>
          <Button size="sm" variant="ghost" icon={<MessageSquare />} onClick={() => setOpen(!open)}>
            {t.comments(item.comments.length)}
          </Button>
          {lead && (
            <Button size="sm" variant="ghost" icon={<Reply />} onClick={() => setAnswering(true)}>
              {t.answer}
            </Button>
          )}
          {(lead || (item.mine && item.status === "new")) && (
            <Button
              size="sm"
              variant="ghost"
              icon={<Trash2 />}
              onClick={() =>
                void confirm({ title: t.removeTitle, text: item.title, action: t.remove, danger: true }).then((yes) => {
                  if (yes) remove.mutate(undefined, { onError: (e) => toast("error", t.remove, errorText(e)) });
                })
              }
            >
              {t.remove}
            </Button>
          )}
        </div>
        {open && (
          <div className="sales-comments">
            {item.comments.map((c) => (
              <div key={c.id}>
                <Avatar name={c.by_name} picture={c.by_picture_url} size={20} className="avatar avatar-sm" />{" "}
                <b>
                  <bdi>{c.by_name}</bdi>
                </b>{" "}
                <span className="faint">{ago(c.at)}</span>
                <div dir="auto">{c.text}</div>
              </div>
            ))}
            <div className="row">
              <Input
                dir="auto"
                className="spacer"
                placeholder={t.commentPlaceholder}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
              />
              <Button
                size="sm"
                disabled={!comment.trim()}
                loading={say.isPending}
                onClick={() => say.mutate(undefined, { onSuccess: () => setComment("") })}
              >
                {t.comment}
              </Button>
            </div>
          </div>
        )}
      </div>
      {answering && <Answer item={item} onClose={() => setAnswering(false)} />}
    </article>
  );
}

function Answer({ item, onClose }: { item: Suggestion; onClose: () => void }) {
  const t = useT(words).suggestions;
  const all = useT(words);
  const toast = useToast();
  const [status, setStatus] = useState<SuggestionStatus>(item.status === "new" ? "planned" : item.status);
  const [reply, setReply] = useState(item.reply?.text ?? "");
  const save = useCall(
    () => api.post(`/suggestions/${encodeURIComponent(item.id)}/status`, { status, reply }),
    [salesKeys.suggestions],
  );
  return (
    <Modal
      title={t.answerTitle}
      description={item.title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            disabled={status !== "new" && !reply.trim()}
            loading={save.isPending}
            onClick={() =>
              save.mutate(undefined, { onSuccess: onClose, onError: (e) => toast("error", t.answer, errorText(e)) })
            }
          >
            {all.common.save}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Segmented
          value={status}
          onChange={setStatus}
          options={STATUSES.map((value) => ({ value, label: t.status[value] }))}
        />
        <Field label={t.reply} hint={t.replyHint}>
          <Textarea dir="auto" autoFocus value={reply} onChange={(e) => setReply(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}

function NewSuggestion({ onClose }: { onClose: () => void }) {
  const t = useT(words).suggestions;
  const all = useT(words);
  const toast = useToast();
  const [form, setForm] = useState({ title: "", body: "", kind: "feature" as SuggestionKind });
  const create = useCall(() => api.post("/suggestions", form), [salesKeys.suggestions]);
  return (
    <Modal
      title={t.new}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            disabled={!form.title.trim()}
            loading={create.isPending}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.form.created);
                  onClose();
                },
                onError: (e) => toast("error", t.new, errorText(e)),
              })
            }
          >
            {t.new}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.form.title}>
          <Input
            dir="auto"
            autoFocus
            maxLength={140}
            value={form.title}
            onChange={(e) => setForm({ ...form, title: e.target.value })}
          />
        </Field>
        <Field label={t.form.kind}>
          <Segmented
            value={form.kind}
            onChange={(kind) => setForm({ ...form, kind })}
            options={KINDS.map((value) => ({ value, label: t.kinds[value] }))}
          />
        </Field>
        <Field label={t.form.body}>
          <Textarea
            dir="auto"
            rows={5}
            value={form.body}
            onChange={(e) => setForm({ ...form, body: e.target.value })}
          />
        </Field>
      </div>
    </Modal>
  );
}

function LeadsCard() {
  const t = useT(words).suggestions.leads;
  const all = useT(words);
  const toast = useToast();
  const { data } = useSales();
  const { data: people } = usePeople(true);
  const [chosen, setChosen] = useState<string[] | null>(null);
  const leads = chosen ?? data?.leads ?? [];
  const save = useCall(() => api.put("/sales/leads", { leads }), [salesKeys.overview, salesKeys.suggestions]);
  return (
    <section className="card rise">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        <PeoplePicker
          value={leads}
          onChange={setChosen}
          people={people ?? []}
          label={t.title}
          placeholder={all.common.picker.search}
          removeLabel={all.common.picker.remove}
          noneLabel={all.common.picker.none}
        />
        <div className="row">
          <span className="spacer" />
          <Button
            variant="primary"
            disabled={chosen === null}
            loading={save.isPending}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: () => {
                  setChosen(null);
                  toast("success", all.common.saved);
                },
                onError: (e) => toast("error", all.common.notSaved, errorText(e)),
              })
            }
          >
            {all.common.save}
          </Button>
        </div>
      </div>
    </section>
  );
}
