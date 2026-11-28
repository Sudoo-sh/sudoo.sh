// The Demos page (/demos): "Book a demo" requests (src/sudoo/sales/demos.py). demos.manage sees the queue, books a
// free specialist (the day's free times come from the server: working hours and bookings, in the company's time
// zone) and sets the specialists' working hours; a specialist sees the demos booked for them.

import { CalendarCheck, CalendarClock, CalendarX, Check, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall } from "@/api/queries";
import {
  salesKeys,
  useDemoRequests,
  usePeople,
  useSales,
  useSlots,
  type DemoRequest,
  type Specialist,
} from "@/api/sales";
import { PeoplePicker } from "@/components/PeoplePicker";
import { Page, PageHead, useCan } from "@/components/Shell";
import { SalesGate, useSellingOpen } from "@/components/SalesNav";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Switch, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { ago } from "@/lib/format";
import { DEMOS_TOUR } from "@/lib/tour";
import { todayIn, zonedDateTime, zonedTime } from "@/lib/zoned";

const TONE = { new: "caution", scheduled: "accent", done: "positive", cancelled: undefined } as const;

export function DemosPage() {
  const t = useT(words).demos;
  const all = useT(words);
  const can = useCan();
  const toast = useToast();
  const open = useSellingOpen();
  const { data, isPending, isError, error, refetch } = useDemoRequests();
  const [booking, setBooking] = useState<DemoRequest | null>(null);
  const [cancelling, setCancelling] = useState<DemoRequest | null>(null);
  const [creating, setCreating] = useState(false);
  const [reason, setReason] = useState("");
  const manage = can("demos.manage");
  const zone = data?.meta.timezone ?? "UTC";
  const finish = useCall(
    ({ id, action, body }: { id: string; action: "done" | "cancel"; body?: object }) =>
      api.post(`/demo-requests/${encodeURIComponent(id)}/${action}`, body ?? {}),
    [salesKeys.demos],
  );
  const groups = useMemo(() => {
    const requests = data?.requests ?? [];
    const by = (start: string | null) => (start ? new Date(start).getTime() : 0);
    return [
      { id: "queue", title: t.queue, rows: requests.filter((r) => r.status === "new") },
      {
        id: "booked",
        title: t.booked,
        rows: requests.filter((r) => r.status === "scheduled").sort((a, b) => by(a.start) - by(b.start)),
      },
      { id: "past", title: t.past, rows: requests.filter((r) => r.status === "done" || r.status === "cancelled") },
    ].filter((group) => group.rows.length);
  }, [data, t]);

  return (
    <Page>
      <PageHead
        title={t.title}
        tour={DEMOS_TOUR}
        actions={
          manage && (
            <Button icon={<Plus />} disabled={!open} onClick={() => setCreating(true)}>
              {t.newRequest}
            </Button>
          )
        }
      >
        {manage ? t.lead : t.leadSpecialist} {all.common.timezone(zone)}
      </PageHead>
      <SalesGate />
      {isError && !data ? (
        <section className="card rise">
          <LoadFailed error={error} onRetry={refetch} />
        </section>
      ) : isPending ? (
        <section className="card rise">
          <div className="card-body">
            <Skeleton height={140} />
          </div>
        </section>
      ) : !groups.length ? (
        <section className="card rise" data-tour="demos-queue">
          <Empty icon={<CalendarClock />} title={t.none}>
            {t.noneText}
          </Empty>
        </section>
      ) : (
        groups.map((group, index) => (
          <section className="card rise" key={group.id} data-tour={index === 0 ? "demos-queue" : undefined}>
            <div className="card-head">
              <h2 className="spacer">{group.title}</h2>
              <Tag>{group.rows.length}</Tag>
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t.columns.who}</TableHead>
                  <TableHead>{t.columns.solution}</TableHead>
                  <TableHead>{group.id === "queue" ? t.columns.preferred : t.columns.when}</TableHead>
                  <TableHead className="hide-sm">{t.columns.with}</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {group.rows.map((request) => (
                  <TableRow key={request.id}>
                    <TableCell>
                      <div>
                        <bdi>{request.name}</bdi>
                        {request.company && (
                          <span className="muted">
                            {" "}
                            · <bdi>{request.company}</bdi>
                          </span>
                        )}
                      </div>
                      <div className="xsmall faint">
                        <span dir="ltr">{request.email}</span> · {t.source[request.source]} · {ago(request.created_at)}
                      </div>
                    </TableCell>
                    <TableCell>
                      <bdi>{request.solution}</bdi>
                      {request.note && <div className="xsmall faint">{request.note}</div>}
                    </TableCell>
                    <TableCell className="small">
                      {request.start ? (
                        <span className="nowrap">{zonedDateTime(request.start, zone)}</span>
                      ) : (
                        <bdi className="muted">{request.preferred || "—"}</bdi>
                      )}
                      <div>
                        <Tag tone={TONE[request.status]}>{t.status[request.status]}</Tag>
                      </div>
                    </TableCell>
                    <TableCell className="small hide-sm">
                      {request.assignee_name ? <bdi>{request.assignee_name}</bdi> : "—"}
                    </TableCell>
                    <TableCell className="actions nowrap">
                      {manage && (request.status === "new" || request.status === "scheduled") && (
                        <Button
                          size="sm"
                          variant={request.status === "new" ? "primary" : "soft"}
                          icon={<CalendarCheck />}
                          disabled={!open}
                          onClick={() => setBooking(request)}
                          data-tour={index === 0 ? "demos-book" : undefined}
                        >
                          {request.status === "new" ? t.book : t.move}
                        </Button>
                      )}{" "}
                      {request.status === "scheduled" && (
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<Check />}
                          disabled={!open}
                          onClick={() => finish.mutate({ id: request.id, action: "done" })}
                        >
                          {t.done}
                        </Button>
                      )}
                      {manage && (request.status === "new" || request.status === "scheduled") && (
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<CalendarX />}
                          aria-label={all.common.cancel}
                          disabled={!open}
                          onClick={() => {
                            setReason("");
                            setCancelling(request);
                          }}
                        />
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </section>
        ))
      )}
      {manage && <SpecialistsCard />}
      {booking && data && <BookModal request={booking} meta={data.meta} onClose={() => setBooking(null)} />}
      {creating && <NewRequest onClose={() => setCreating(false)} />}
      {cancelling && (
        <Modal
          title={t.cancelTitle}
          description={t.cancelText}
          onClose={() => setCancelling(null)}
          footer={
            <>
              <Button onClick={() => setCancelling(null)}>{all.common.cancel}</Button>
              <Button
                variant="danger"
                disabled={!reason.trim()}
                loading={finish.isPending}
                onClick={() =>
                  finish.mutate(
                    { id: cancelling.id, action: "cancel", body: { reason } },
                    {
                      onSuccess: () => setCancelling(null),
                      onError: (e) => toast("error", t.cancelTitle, errorText(e)),
                    },
                  )
                }
              >
                {t.cancelTitle.replace("?", "").replace("؟", "")}
              </Button>
            </>
          }
        >
          <Field label={all.common.reason}>
            <Textarea dir="auto" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </Modal>
      )}
    </Page>
  );
}

function BookModal({
  request,
  meta,
  onClose,
}: {
  request: DemoRequest;
  meta: { timezone: string; minutes: number; demo_instances: boolean; days_ahead: number };
  onClose: () => void;
}) {
  const t = useT(words).demos;
  const all = useT(words);
  const toast = useToast();
  const [day, setDay] = useState(() => todayIn(meta.timezone, 1));
  const [minutes, setMinutes] = useState(String(request.minutes ?? meta.minutes));
  const [start, setStart] = useState<string | null>(null);
  const [assignee, setAssignee] = useState<string | null>(null);
  const [instance, setInstance] = useState(false);
  const length = Number(minutes) || meta.minutes;
  const { data: slots, isPending } = useSlots(day, length, length >= 15 && length <= 480);
  const chosen = slots?.find((slot) => slot.start === start);
  const book = useCall(
    () =>
      api.post(`/demo-requests/${encodeURIComponent(request.id)}/schedule`, {
        assignee,
        start,
        minutes: length,
        demo_instance: instance,
      }),
    [salesKeys.demos, ["demo-requests", "slots"]],
  );
  return (
    <Modal
      title={t.bookTitle(request.name)}
      description={`${request.solution} · ${all.common.timezone(meta.timezone)}`}
      wide
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            icon={<CalendarCheck />}
            disabled={!start || !assignee}
            loading={book.isPending}
            onClick={() =>
              book.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.bookedToast);
                  onClose();
                },
                onError: (e) => toast("error", t.book, errorText(e)),
              })
            }
          >
            {t.book}
          </Button>
        </>
      }
    >
      <div className="sales-book">
        <div className="grid-2">
          <Field label={t.day}>
            <Input
              type="date"
              dir="ltr"
              value={day}
              min={todayIn(meta.timezone)}
              max={todayIn(meta.timezone, meta.days_ahead)}
              onChange={(e) => {
                setDay(e.target.value);
                setStart(null);
                setAssignee(null);
              }}
            />
          </Field>
          <Field label={t.length}>
            <Input dir="ltr" inputMode="numeric" value={minutes} onChange={(e) => setMinutes(e.target.value)} />
          </Field>
        </div>
        <Field label={t.times}>
          {isPending ? (
            <Skeleton height={80} />
          ) : !slots?.length ? (
            <Callout>{t.noTimes}</Callout>
          ) : (
            <div className="sales-slots" role="group" aria-label={t.times}>
              {slots.map((slot) => (
                <button
                  key={slot.start}
                  type="button"
                  aria-pressed={slot.start === start}
                  onClick={() => {
                    setStart(slot.start);
                    setAssignee(slot.free[0]?.name ?? null);
                  }}
                >
                  {zonedTime(slot.start, meta.timezone)}
                </button>
              ))}
            </div>
          )}
        </Field>
        {chosen && (
          <Field label={t.specialist}>
            <Segmented
              value={assignee ?? ""}
              onChange={setAssignee}
              options={chosen.free.map((person) => ({ value: person.name, label: person.display_name }))}
            />
          </Field>
        )}
        <div>
          <Switch
            checked={instance}
            onChange={setInstance}
            disabled={!meta.demo_instances || !request.product}
            label={t.demoInstance}
          />
          <p className="sales-switch-help">{meta.demo_instances ? t.demoInstanceHelp : t.demoInstanceOff}</p>
        </div>
      </div>
    </Modal>
  );
}

function NewRequest({ onClose }: { onClose: () => void }) {
  const t = useT(words).demos;
  const all = useT(words);
  const toast = useToast();
  const [form, setForm] = useState({
    name: "",
    email: "",
    company: "",
    language: "en",
    solution: "",
    note: "",
    preferred: "",
  });
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value });
  const create = useCall(() => api.post("/demo-requests", form), [salesKeys.demos]);
  return (
    <Modal
      title={t.newRequest}
      wide
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            disabled={!form.name.trim() || !form.email.trim() || !form.solution.trim()}
            loading={create.isPending}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.form.created);
                  onClose();
                },
                onError: (e) => toast("error", t.newRequest, errorText(e)),
              })
            }
          >
            {t.newRequest}
          </Button>
        </>
      }
    >
      <div className="grid-2">
        <Field label={t.form.name}>
          <Input dir="auto" autoFocus value={form.name} onChange={(e) => set("name")(e.target.value)} />
        </Field>
        <Field label={t.form.email}>
          <Input dir="ltr" type="email" value={form.email} onChange={(e) => set("email")(e.target.value)} />
        </Field>
        <Field label={t.form.company}>
          <Input dir="auto" value={form.company} onChange={(e) => set("company")(e.target.value)} />
        </Field>
        <Field label={t.form.solution}>
          <Input dir="auto" value={form.solution} onChange={(e) => set("solution")(e.target.value)} />
        </Field>
      </div>
      <Field label={t.form.language}>
        <Segmented
          value={form.language}
          onChange={set("language")}
          options={[
            { value: "en", label: "English" },
            { value: "ar", label: "العربية" },
          ]}
        />
      </Field>
      <Field label={t.form.note}>
        <Textarea dir="auto" value={form.note} onChange={(e) => set("note")(e.target.value)} />
      </Field>
      <Field label={t.form.preferred}>
        <Input dir="auto" value={form.preferred} onChange={(e) => set("preferred")(e.target.value)} />
      </Field>
    </Modal>
  );
}

function SpecialistsCard() {
  const t = useT(words).demos.specialists;
  const all = useT(words);
  const toast = useToast();
  const { data } = useSales();
  const { data: people } = usePeople(true);
  const [draft, setDraft] = useState<Specialist[] | null>(null);
  const rows = draft ?? data?.specialists ?? [];
  const save = useCall(
    () => api.put("/sales/specialists", { specialists: rows }),
    [salesKeys.overview, salesKeys.demos],
  );
  const nameOf = (name: string) => people?.find((p) => p.name === name)?.display_name ?? name;
  return (
    <section className="card rise" data-tour="demos-specialists">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text(data?.default_hours ?? "")}</div>
        </div>
      </div>
      <div className="card-body stack">
        <Field label={t.name}>
          <PeoplePicker
            value={rows.map((row) => row.name)}
            onChange={(names) =>
              setDraft(names.map((name) => rows.find((row) => row.name === name) ?? { name, hours: "" }))
            }
            people={people ?? []}
            label={t.title}
            placeholder={all.common.picker.search}
            removeLabel={all.common.picker.remove}
            noneLabel={all.common.picker.none}
          />
        </Field>
        {rows.map((row, index) => (
          <div className="sales-specialist" key={row.name}>
            <span className="sales-specialist-name">
              <bdi>{nameOf(row.name)}</bdi>
            </span>
            <Field label={t.hours}>
              <Input
                dir="ltr"
                placeholder={data?.default_hours}
                value={row.hours}
                onChange={(e) => setDraft(rows.map((r, i) => (i === index ? { ...r, hours: e.target.value } : r)))}
              />
            </Field>
          </div>
        ))}
        <div className="row">
          <span className="spacer" />
          <Button
            variant="primary"
            disabled={!draft}
            loading={save.isPending}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: () => {
                  setDraft(null);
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
