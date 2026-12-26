// The Subscriptions page (/subscriptions, subscriptions.manage): until when each customer may use what it bought
// (src/sudoo/sales/subscriptions.py). The last day is a calendar day in the company's time zone; the end itself
// (backup, then uninstall or pause) is done by the panel's timer.

import { CalendarDays, Plus, RefreshCw, Repeat, RotateCcw, StopCircle } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall, useProjects } from "@/api/queries";
import { salesKeys, useHeads, useSales, useSubscriptions, type Subscription, type Term } from "@/api/sales";
import { PeoplePicker } from "@/components/PeoplePicker";
import { dateTime } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Textarea } from "@/components/ui/textarea";
import { Page, PageHead } from "@/components/Shell";
import { SalesGate, useSellingOpen } from "@/components/SalesNav";
import {
  ActionsHead,
  Button,
  Callout,
  Empty,
  Field,
  LoadFailed,
  Segmented,
  Skeleton,
  Switch,
  Tag,
} from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { useConfirm } from "@/components/app/confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { SUBSCRIPTIONS_TOUR } from "@/lib/tour";
import { calendarDay } from "@/lib/zoned";

const TERMS: Term[] = ["monthly", "yearly", "2y", "lifetime"];
const TONE = {
  active: "positive",
  ending: "caution",
  ended: undefined,
  reactivating: "accent",
  cancelled: undefined,
} as const;

export function SubscriptionsPage() {
  const t = useT(words).subscriptions;
  const all = useT(words);
  const toast = useToast();
  const open = useSellingOpen();
  const { data: sales } = useSales();
  const { data, isPending, isError, error, refetch } = useSubscriptions();
  const [editing, setEditing] = useState<Subscription | null>(null);
  const [asking, setAsking] = useState<{ item: Subscription; action: "renew" | "reactivate" } | null>(null);
  const [creating, setCreating] = useState(false);
  const [confirm, askDialog] = useConfirm();
  const stop = useCall(
    (id: string) => api.post(`/subscriptions/${encodeURIComponent(id)}/cancel`),
    [salesKeys.subscriptions],
  );
  return (
    <Page>
      {askDialog}
      <PageHead
        title={t.title}
        tour={SUBSCRIPTIONS_TOUR}
        actions={
          <Button icon={<Plus />} disabled={!open} onClick={() => setCreating(true)}>
            {t.new}
          </Button>
        }
      >
        {t.lead(sales?.timezone ?? "UTC")}
      </PageHead>
      <SalesGate />
      <section className="card rise" data-tour="subscriptions-list">
        {isError && !data ? (
          <LoadFailed error={error} onRetry={refetch} />
        ) : isPending ? (
          <div className="card-body">
            <Skeleton height={140} />
          </div>
        ) : !data.length ? (
          <Empty icon={<Repeat />} title={t.none}>
            {t.noneText}
          </Empty>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.columns.customer}</TableHead>
                <TableHead>{t.columns.solution}</TableHead>
                <TableHead>{t.columns.ends}</TableHead>
                <TableHead className="hide-sm">{t.columns.left}</TableHead>
                <TableHead>{t.columns.status}</TableHead>
                <ActionsHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((item, index) => (
                <TableRow key={item.id}>
                  <TableCell>
                    <bdi>{item.customer_name || item.customer || "—"}</bdi>
                    <div className="xsmall faint">
                      <bdi>{item.project}</bdi> · <span className="mono">{item.branch}</span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <bdi>{item.solution}</bdi>
                    <div className="xsmall faint">{all.terms[item.term]}</div>
                  </TableCell>
                  <TableCell className="nowrap small">
                    {item.ends_on ? calendarDay(item.ends_on) : t.lifetime}
                  </TableCell>
                  <TableCell className="small hide-sm tabular">
                    {item.status === "active" && item.days_left != null ? t.daysLeft(item.days_left) : "—"}
                  </TableCell>
                  <TableCell>
                    <Tag tone={TONE[item.status]}>{t.status[item.status]}</Tag>
                    {item.history.some((step) => step.action === "renewed") && <Tag>{t.renewedTag}</Tag>}
                    {(item.status === "ending" || item.status === "ended") && (
                      <div className="xsmall faint">
                        {(item.end.done ?? [])
                          .filter((step) => t.endSteps[step])
                          .map((step) => t.endSteps[step])
                          .join(" · ")}
                      </div>
                    )}
                    {item.end.error && <div className="xsmall negative">{t.endError(item.end.error)}</div>}
                  </TableCell>
                  <TableCell className="actions nowrap" data-tour={index === 0 ? "subscriptions-actions" : undefined}>
                    {item.status === "active" && item.ends_at && (
                      <>
                        <Button
                          size="sm"
                          variant="soft"
                          icon={<RefreshCw />}
                          disabled={!open}
                          onClick={() => setAsking({ item, action: "renew" })}
                        >
                          {t.renew}
                        </Button>{" "}
                      </>
                    )}
                    {item.status === "ended" &&
                      (item.reactivate_until && new Date(item.reactivate_until).getTime() > Date.now() ? (
                        <Button
                          size="sm"
                          variant="soft"
                          icon={<RotateCcw />}
                          disabled={!open}
                          onClick={() => setAsking({ item, action: "reactivate" })}
                        >
                          {t.reactivate}
                        </Button>
                      ) : (
                        item.reactivate_until && (
                          <span className="xsmall faint">{t.reactivateClosed(dateTime(item.reactivate_until))}</span>
                        )
                      ))}
                    {item.status === "active" && (
                      <>
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<CalendarDays />}
                          disabled={!open}
                          onClick={() => setEditing(item)}
                        >
                          {t.changeEnd}
                        </Button>{" "}
                        <Button
                          size="sm"
                          variant="ghost"
                          icon={<StopCircle />}
                          aria-label={t.stop}
                          disabled={!open}
                          onClick={() =>
                            void confirm({ title: t.stopTitle, text: t.stopText, action: t.stop, danger: true }).then(
                              (yes) => {
                                if (yes) stop.mutate(item.id, { onError: (e) => toast("error", t.stop, errorText(e)) });
                              },
                            )
                          }
                        />
                      </>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
      <HeadsCard />
      {editing && <ChangeEnd item={editing} onClose={() => setEditing(null)} />}
      {asking && <ReasonDialog item={asking.item} action={asking.action} onClose={() => setAsking(null)} />}
      {creating && <NewSubscription onClose={() => setCreating(false)} />}
    </Page>
  );
}

function ChangeEnd({ item, onClose }: { item: Subscription; onClose: () => void }) {
  const t = useT(words).subscriptions;
  const all = useT(words);
  const toast = useToast();
  const [day, setDay] = useState(item.ends_on ?? "");
  const [lifetime, setLifetime] = useState(!item.ends_on);
  const save = useCall(
    () => api.patch(`/subscriptions/${encodeURIComponent(item.id)}`, { ends_on: lifetime ? null : day }),
    [salesKeys.subscriptions],
  );
  return (
    <Modal
      title={t.changeEnd}
      description={t.changeEndText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            disabled={!lifetime && !day}
            loading={save.isPending}
            onClick={() =>
              save.mutate(undefined, {
                onSuccess: () => {
                  toast("success", all.common.saved);
                  onClose();
                },
                onError: (e) => toast("error", all.common.notSaved, errorText(e)),
              })
            }
          >
            {all.common.save}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.lastDay}>
          <Input type="date" dir="ltr" value={day} disabled={lifetime} onChange={(e) => setDay(e.target.value)} />
        </Field>
        <Switch checked={lifetime} onChange={setLifetime} label={t.noEnd} />
      </div>
    </Modal>
  );
}

function NewSubscription({ onClose }: { onClose: () => void }) {
  const t = useT(words).subscriptions;
  const o = useT(words).orders;
  const all = useT(words);
  const toast = useToast();
  const { data: projects } = useProjects();
  const [form, setForm] = useState({
    customer: "",
    customer_name: "",
    solution: "",
    modules: "",
    project: "",
    branch: "main",
    term: "monthly" as Term,
    starts_on: "",
  });
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value });
  const create = useCall(
    () =>
      api.post("/subscriptions", {
        ...form,
        customer: form.customer.trim(),
        branch: form.branch.trim(),
        modules: form.modules.split(/[\s,]+/).filter(Boolean),
      }),
    [salesKeys.subscriptions],
  );
  return (
    <Modal
      title={t.new}
      wide
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            loading={create.isPending}
            disabled={!form.customer_name.trim() || !form.solution.trim() || !form.modules.trim() || !form.project}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.created);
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
      <div className="grid-2">
        <Field label={o.form.customerName}>
          <Input
            dir="auto"
            autoFocus
            value={form.customer_name}
            onChange={(e) => set("customer_name")(e.target.value)}
          />
        </Field>
        <Field label={o.form.customer} hint={o.form.customerHint}>
          <Input dir="ltr" value={form.customer} onChange={(e) => set("customer")(e.target.value)} />
        </Field>
        <Field label={o.form.solution}>
          <Input dir="auto" value={form.solution} onChange={(e) => set("solution")(e.target.value)} />
        </Field>
        <Field label={o.form.modules} hint={o.form.modulesHint}>
          <Input dir="ltr" value={form.modules} onChange={(e) => set("modules")(e.target.value)} />
        </Field>
        <Field label={o.form.project}>
          <SelectBox value={form.project} onValueChange={set("project")} placeholder="-">
            {(projects?.projects ?? []).map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </SelectBox>
        </Field>
        <Field label={o.form.branch}>
          <Input dir="ltr" value={form.branch} onChange={(e) => set("branch")(e.target.value)} />
        </Field>
        <Field label={t.startsOn}>
          <Input type="date" dir="ltr" value={form.starts_on} onChange={(e) => set("starts_on")(e.target.value)} />
        </Field>
      </div>
      <Field label={o.term}>
        <Segmented
          value={form.term}
          onChange={set("term")}
          options={TERMS.map((value) => ({ value, label: all.terms[value] }))}
        />
      </Field>
      <Callout>{t.changeEndText}</Callout>
    </Modal>
  );
}

function ReasonDialog({
  item,
  action,
  onClose,
}: {
  item: Subscription;
  action: "renew" | "reactivate";
  onClose: () => void;
}) {
  const t = useT(words).subscriptions;
  const all = useT(words);
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [term, setTerm] = useState<Term | "">("");
  const run = useCall(
    () =>
      api.post(`/subscriptions/${encodeURIComponent(item.id)}/${pathPart(action)}`, {
        reason,
        ...(action === "renew" && term ? { term } : {}),
      }),
    [salesKeys.subscriptions],
  );
  return (
    <Modal
      title={action === "renew" ? t.renewTitle : t.reactivateTitle}
      description={
        action === "renew"
          ? t.renewText
          : t.reactivateText(item.reactivate_until ? dateTime(item.reactivate_until) : "")
      }
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            disabled={!reason.trim()}
            loading={run.isPending}
            onClick={() =>
              run.mutate(undefined, {
                onSuccess: () => {
                  toast("success", action === "renew" ? t.renewed : t.reactivated);
                  onClose();
                },
                onError: (e) => toast("error", action === "renew" ? t.renew : t.reactivate, errorText(e)),
              })
            }
          >
            {action === "renew" ? t.renew : t.reactivate}
          </Button>
        </>
      }
    >
      <div className="stack">
        <p className="small">
          <b>
            <bdi>{item.solution}</bdi>
          </b>{" "}
          · <bdi>{item.customer_name}</bdi>
        </p>
        {action === "renew" && (
          <Field label={all.orders.term}>
            <Segmented
              value={term}
              onChange={setTerm}
              options={[
                { value: "" as const, label: t.termKeep },
                ...TERMS.map((value) => ({ value, label: all.terms[value] })),
              ]}
            />
          </Field>
        )}
        <Field label={all.common.reason} hint={t.reasonHint}>
          <Textarea dir="auto" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </div>
    </Modal>
  );
}

function HeadsCard() {
  const t = useT(words).subscriptions.heads;
  const all = useT(words);
  const toast = useToast();
  const { data } = useHeads();
  const [drafts, setDrafts] = useState<Record<string, string[]>>({});
  const save = useCall(
    ({ project, heads }: { project: string; heads: string[] }) =>
      api.put(`/sales/heads/${encodeURIComponent(project)}`, { heads }),
    [["sales", "heads"]],
  );
  return (
    <section className="card rise">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text(data?.max ?? 2)}</div>
        </div>
      </div>
      <div className="card-body stack">
        {!data?.projects.length ? (
          <p className="small faint">{t.none}</p>
        ) : (
          data.projects.map((project) => {
            const current = drafts[project.project] ?? project.clients.filter((c) => c.head).map((c) => c.name);
            return (
              <div className="sales-heads-row" key={project.project}>
                <span className="sales-specialist-name">
                  <bdi>{project.name}</bdi>
                </span>
                <PeoplePicker
                  value={current}
                  onChange={(heads) => setDrafts({ ...drafts, [project.project]: heads.slice(0, data.max) })}
                  people={project.clients}
                  label={`${t.title}: ${project.name}`}
                  placeholder={all.common.picker.search}
                  removeLabel={all.common.picker.remove}
                  noneLabel={all.common.picker.none}
                />
                <Button
                  size="sm"
                  disabled={!drafts[project.project]}
                  loading={save.isPending}
                  onClick={() =>
                    save.mutate(
                      { project: project.project, heads: current },
                      {
                        onSuccess: () => {
                          setDrafts(
                            Object.fromEntries(Object.entries(drafts).filter(([key]) => key !== project.project)),
                          );
                          toast("success", t.saved);
                        },
                        onError: (e) => toast("error", all.common.notSaved, errorText(e)),
                      },
                    )
                  }
                >
                  {all.common.save}
                </Button>
              </div>
            );
          })
        )}
      </div>
    </section>
  );
}
