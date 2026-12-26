// "Ask AI" where a build, a check or an instance failed: an installed plugin explains what went wrong (core:
// ask_ai/service.py). Nothing shows unless the panel says this person can ask here; when the month's budget is used up
// it says so. Nothing is sent before the person presses Ask, next to what will be sent and where. The answer is plain
// text: no links, HTML or Markdown of it are rendered, and the panel does nothing because of it.

import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { useState } from "react";
import { api, ApiError, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import type { AskAiQuestion, AskAiState } from "@/api/types";
import { Input } from "@/components/ui/input";
import { getLocale, useT } from "@/i18n";
import words from "@/i18n/ask-ai";
import { ago } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Button, Callout, Field, Spinner, Tag } from "./app/basics";

const POLL_MS = 1500;
const SPENT = ["budget", "questions"];

export type AskAiTarget = { project: string; kind: "build" | "check" | "instance"; target: string };

export function AskAi({ project, kind, target }: AskAiTarget) {
  const t = useT(words);
  const key = ["ask-ai", project, kind, target];
  const path = `/projects/${encodeURIComponent(project)}/ask-ai/${pathPart(kind)}/${encodeURIComponent(target)}`;
  const [asking, setAsking] = useState(false);
  const [text, setText] = useState("");
  const state = useQuery({
    queryKey: key,
    queryFn: () => api.get<AskAiState>(path),
    retry: false,
    refetchInterval: (query) => (query.state.data?.latest?.status === "running" ? POLL_MS : false),
  });
  const ask = useCall(
    () => api.post<AskAiQuestion>(path, { question: text.trim(), language: getLocale() === "ar" ? "ar" : "en" }),
    [key],
  );
  const stop = useCall((id: string) => api.post(`/ask-ai/questions/${pathPart(id)}/cancel`), [key]);
  const found = state.data;
  if (!found || state.error) return null;
  const spent = SPENT.includes(found.reason ?? "");
  if (!found.available && !spent) return null;
  const latest = found.latest;
  const running = latest?.status === "running";
  const refused = ask.error
    ? (ask.error instanceof ApiError && t.refused[ask.error.code ?? ""]) || errorText(ask.error)
    : null;
  return (
    <section className="ask-ai stack-sm" aria-label={t.button}>
      {latest && !running && <Outcome question={latest} name={found.helper ?? ""} />}
      {running && (
        <div className="row-wrap small" role="status">
          <Spinner />
          <span>{t.steps[latest.step] ?? t.steps.reading}</span>
          <Button size="sm" variant="ghost" loading={stop.isPending} onClick={() => stop.mutate(latest.id)}>
            {t.stop}
          </Button>
        </div>
      )}
      {spent && !running && <p className="small muted">{t.refused[found.reason!]}</p>}
      {found.available && !running && !asking && (
        <div>
          <Button size="sm" icon={<Sparkles />} onClick={() => setAsking(true)}>
            {latest ? t.again : t.button}
          </Button>
        </div>
      )}
      {found.available && !running && asking && (
        <div className="ask-ai-form stack-sm">
          <h3 className="small">{t.title}</h3>
          <p className="small">{t.sends(`${found.helper ?? ""} (${found.sent_to.join(", ")})`)}</p>
          <Field label={t.question} hint={t.questionHint}>
            <Input dir="auto" maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          </Field>
          {refused && (
            <Callout tone="warning">
              <b>{t.notAsked}</b>
              <div>{refused}</div>
            </Callout>
          )}
          <div className="row-wrap">
            <Button
              size="sm"
              variant="primary"
              loading={ask.isPending}
              onClick={() =>
                ask.mutate(undefined, {
                  onSuccess: () => {
                    setAsking(false);
                    setText("");
                  },
                })
              }
            >
              {t.send}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>
              {t.cancel}
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}

/** How a question ended: the answer, or the sentence that says why there is none. */
function Outcome({ question, name }: { question: AskAiQuestion; name: string }) {
  const t = useT(words);
  const { answer, reason } = question;
  const problem =
    question.status === "failed"
      ? (t.failed[reason ?? ""] ?? t.failed.plugin)
      : question.status === "stopped" && reason
        ? (t.stopped[reason] ?? t.stopped.off)
        : null;
  if (!answer) return problem ? <Callout tone="warning">{problem}</Callout> : null;
  const tokens = (question.usage?.input_tokens ?? 0) + (question.usage?.output_tokens ?? 0);
  return (
    <article className="ask-ai-answer stack-sm" data-testid="ask-ai-answer">
      <div className="row-wrap">
        <Sparkles size={16} aria-hidden />
        <h3 className="small">{t.answer(name)}</h3>
        {answer.confidence && <Tag>{t.confidence[answer.confidence]}</Tag>}
      </div>
      {question.status === "stopped" && <p className="small muted">{t.partial}</p>}
      {answer.outcome === "not_found" && <p className="small muted">{t.notFound}</p>}
      <p dir="auto">
        <b>{answer.summary}</b>
      </p>
      <Part title={t.cause} text={answer.cause} />
      <Part title={t.fix} text={answer.fix} />
      {answer.files.length > 0 && (
        <References
          title={t.files}
          items={answer.files.map((f) => ({
            at: f.path + (f.line ? `:${f.line}` : ""),
            code: true,
            note: f.note,
          }))}
        />
      )}
      {answer.lines.length > 0 && (
        <References
          title={t.lines}
          items={answer.lines.map((l) => ({ at: t.logLine(l.number), code: false, note: l.note }))}
        />
      )}
      {answer.patch && (
        <details>
          <summary className="small">{t.patch}</summary>
          <pre className="why-lines" dir="ltr" tabIndex={0}>
            {answer.patch}
          </pre>
        </details>
      )}
      <p className="xsmall faint">
        {t.generated} {t.by(question.user, ago(question.started_at))}. {tokens > 0 && `${t.tokens(String(tokens))}.`}
      </p>
    </article>
  );
}

function Part({ title, text }: { title: string; text: string }) {
  if (!text) return null;
  return (
    <div>
      <h4 className="small">{title}</h4>
      <p className="small ask-ai-text" dir="auto">
        {text}
      </p>
    </div>
  );
}

function References({ title, items }: { title: string; items: { at: string; code: boolean; note: string }[] }) {
  return (
    <div>
      <h4 className="small">{title}</h4>
      <ul className="small">
        {items.map((item, i) => (
          <li key={i}>
            {item.code ? (
              <bdi dir="ltr">
                <code>{item.at}</code>
              </bdi>
            ) : (
              item.at
            )}
            {item.note && (
              <>
                {": "}
                <bdi>{item.note}</bdi>
              </>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
