// The client portal's side of selling (src/sudoo/web/v1/subscriptions.py and demo_requests.py, /client/...): the
// Subscriptions page, where the head of the customer company finds the "subscription ended" page and the others a
// short notice (the server decides who is the head), the banner on every portal page, and Book a demo.

import { CalendarPlus, CircleSlash, Mail, Phone, Repeat } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import { salesKeys, useClientDemos, useClientSubscriptions } from "@/api/sales";
import { Button, Callout, Empty, Field, Skeleton, Tag } from "./app/basics";
import { useToast } from "./app/overlay";
import { Input } from "./ui/input";
import { Textarea } from "./ui/textarea";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { dateTime } from "@/lib/format";
import { PageTitle } from "@/components/app/effects";

function day(value: string | null | undefined): string {
  return value ? dateTime(value) : "—";
}

/** On every portal page: an ended subscription, as a link for the head and as a short notice for the others. */
export function SubscriptionBanner() {
  const t = useT(words).portal;
  const { data } = useClientSubscriptions();
  const ended = data?.items.find((item) => item.ended);
  if (!ended) return null;
  return (
    <Callout tone="warning">
      {ended.head ? (
        <>
          {t.endedTitle}: <bdi>{ended.solution}</bdi>. <Link to="/subscriptions">{t.subscriptions}</Link>
        </>
      ) : (
        t.notice(ended.solution)
      )}
    </Callout>
  );
}

export function PortalSubscriptionsPage() {
  const t = useT(words).portal;
  const s = useT(words).subscriptions;
  const terms = useT(words).terms;
  const { data, isPending } = useClientSubscriptions();
  const endedForHead = data?.items.filter((item) => item.head && item.ended) ?? [];
  const others = data?.items.filter((item) => !(item.head && item.ended)) ?? [];
  return (
    <main className="page portal-page" tabIndex={-1}>
      <div className="page-head">
        <div className="titles">
          <h1>
            <PageTitle>{t.subscriptions}</PageTitle>
          </h1>
        </div>
      </div>
      {isPending ? (
        <Skeleton height={160} />
      ) : (
        <>
          {endedForHead.map((item) => (
            <section className="card rise sales-ended" key={item.id}>
              <span className="sales-ended-mark">
                <CircleSlash />
              </span>
              <h2>{t.endedTitle}</h2>
              <p>{t.endedText(item.solution, day(item.ended_at ?? item.ends_at))}</p>
              {item.reactivate_until && new Date(item.reactivate_until).getTime() > Date.now() && (
                <p className="small">{t.reactivateUntil(day(item.reactivate_until))}</p>
              )}
              {data && (data.contact.email || data.contact.phone) && (
                <div className="row-wrap" style={{ justifyContent: "center" }}>
                  {data.contact.name && <b>{data.contact.name}</b>}
                  {data.contact.email && (
                    <Button asChild variant="primary" size="sm">
                      <a href={`mailto:${data.contact.email}`}>
                        <Mail /> <span dir="ltr">{data.contact.email}</span>
                      </a>
                    </Button>
                  )}
                  {data.contact.phone && (
                    <Button asChild size="sm">
                      <a href={`tel:${data.contact.phone}`}>
                        <Phone /> <span dir="ltr">{data.contact.phone}</span>
                      </a>
                    </Button>
                  )}
                </div>
              )}
            </section>
          ))}
          <section className="card rise">
            <div className="card-head">
              <h2>{t.active}</h2>
            </div>
            {!others.length && !endedForHead.length ? (
              <Empty icon={<Repeat />} title={t.noneSubscriptions}>
                {t.noneSubscriptionsText}
              </Empty>
            ) : (
              <div className="card-body stack-sm">
                {others.map((item) =>
                  item.head ? (
                    <div className="row-wrap" key={item.id}>
                      <b className="spacer">
                        <bdi>{item.solution}</bdi>
                      </b>
                      {item.term && <Tag>{terms[item.term]}</Tag>}
                      <span className="small muted">{item.ends_at ? t.endsOn(day(item.ends_at)) : t.lifetimeText}</span>
                      <Tag tone={item.status === "active" ? "positive" : "caution"}>{s.status[item.status]}</Tag>
                    </div>
                  ) : (
                    <div className="row-wrap" key={item.id}>
                      <b className="spacer">
                        <bdi>{item.solution}</bdi>
                      </b>
                      {item.ended ? (
                        <span className="small muted">{t.notice(item.solution)}</span>
                      ) : (
                        <Tag tone="positive">{s.status[item.status]}</Tag>
                      )}
                    </div>
                  ),
                )}
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}

export function PortalDemoPage() {
  const t = useT(words).portal;
  const d = useT(words).demos;
  const toast = useToast();
  const { data, isPending } = useClientDemos();
  const [form, setForm] = useState({ solution: "", note: "", preferred: "" });
  const ask = useCall(() => api.post("/client/demo-requests", form), [salesKeys.clientDemos]);
  return (
    <main className="page portal-page" tabIndex={-1}>
      <div className="page-head">
        <div className="titles">
          <h1>
            <PageTitle>{t.demo}</PageTitle>
          </h1>
          <p>{t.demoLead}</p>
        </div>
      </div>
      <section className="card rise">
        <div className="card-body stack">
          <Field label={d.form.solution}>
            <Input dir="auto" value={form.solution} onChange={(e) => setForm({ ...form, solution: e.target.value })} />
          </Field>
          <Field label={d.form.note}>
            <Textarea dir="auto" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
          </Field>
          <Field label={d.form.preferred}>
            <Input
              dir="auto"
              value={form.preferred}
              onChange={(e) => setForm({ ...form, preferred: e.target.value })}
            />
          </Field>
          <div className="row">
            <span className="spacer" />
            <Button
              variant="primary"
              icon={<CalendarPlus />}
              disabled={data?.selling === false}
              loading={ask.isPending}
              onClick={() =>
                ask.mutate(undefined, {
                  onSuccess: () => {
                    toast("success", t.asked);
                    setForm({ solution: "", note: "", preferred: "" });
                  },
                  onError: (e) => toast("error", t.ask, errorText(e)),
                })
              }
            >
              {t.ask}
            </Button>
          </div>
        </div>
      </section>
      <section className="card rise">
        <div className="card-head">
          <h2>{t.yourRequests}</h2>
        </div>
        {isPending ? (
          <div className="card-body">
            <Skeleton height={80} />
          </div>
        ) : !data?.items.length ? (
          <Empty icon={<CalendarPlus />} title={t.noneRequests} />
        ) : (
          <div className="card-body stack-sm">
            {data.items.map((item) => (
              <div className="row-wrap" key={item.id}>
                <b className="spacer">
                  <bdi>{item.label || item.solution}</bdi>
                </b>
                <span className="small muted">
                  {item.start && item.assignee_name
                    ? t.bookedFor(dateTime(item.start), item.assignee_name)
                    : item.preferred}
                </span>
                <Tag tone={item.status === "scheduled" ? "accent" : item.status === "done" ? "positive" : undefined}>
                  {d.status[item.status]}
                </Tag>
              </div>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
