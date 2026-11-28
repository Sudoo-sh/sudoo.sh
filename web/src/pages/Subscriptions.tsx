// The Subscriptions page (/subscriptions, subscriptions.manage): until when each customer may use what it bought
// (src/sudoo/sales/subscriptions.py). The last day is a calendar day in the company's time zone; the end itself
// (backup, then uninstall or pause) is done by the panel's timer.

import { CalendarDays, Plus, Repeat, StopCircle } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall, useProjects } from "@/api/queries";
import { salesKeys, useSales, useSubscriptions, type Subscription, type Term } from "@/api/sales";
import { Page, PageHead } from "@/components/Shell";
import { SalesGate, useSellingOpen } from "@/components/SalesNav";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Switch, Tag } from "@/components/app/basics";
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
const TONE = { active: "positive", ending: "caution", ended: undefined, cancelled: undefined } as const;

export function SubscriptionsPage() {
  const t = useT(words).subscriptions;
  const all = useT(words);
  const toast = useToast();
  const open = useSellingOpen();
  const { data: sales } = useSales();
  const { data, isPending, isError, error, refetch } = useSubscriptions();
  const [editing, setEditing] = useState<Subscription | null>(null);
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
                <TableHead />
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
                    {item.status === "active" && (
                      <>
                        <Button
                          size="sm"
                          variant="soft"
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
      {editing && <ChangeEnd item={editing} onClose={() => setEditing(null)} />}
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
