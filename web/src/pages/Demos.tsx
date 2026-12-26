// The Demos page (/demos), the one place for demos: the demo instances (components/DemoInstances.tsx) and the
// "Book a demo" requests (src/sudoo/sales/demos.py), in two tabs when there are both. demos.manage sees the queue, books a
// free specialist (the day's free times come from the server: working hours and bookings, in the company's time
// zone) and sets the specialists' working hours; a specialist sees the demos booked for them.

import { CalendarCheck, CalendarClock, CalendarX, Check, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { api, errorText } from "@/api/client";
import { useCall, useProject } from "@/api/queries";
import type { DemoMeta, DemoSource } from "@/api/sales";
import { SelectBox } from "@/components/app/select";
import {
  salesKeys,
  useAvailability,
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
import { Link, useSearchParams } from "react-router";
import { useInstances } from "@/api/queries";
import { DemoInstances } from "@/components/DemoInstances";
import { demoInstanceRows } from "@/lib/demo-instances";
import { demoTabForKey } from "@/lib/demo-tab-keys";
import tabWords from "@/i18n/demo-instances";
import { ActionsHead, Button, Empty, Field, LoadFailed, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { ago } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { DEMOS_TOUR } from "@/lib/tour";
import { fromZonedInput, todayIn, toZonedInput, zonedDateTime, zonedTime } from "@/lib/zoned";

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
  const tw = useT(tabWords);
  const [params, setParams] = useSearchParams();
  const { data: instanceList } = useInstances();
  const demoRows = demoInstanceRows(data?.requests ?? [], instanceList ?? []);
  // tabs only when there are both: demo instances (or the panel can make them) and requests
  const tabbed = demoRows.length > 0 || Boolean(data?.meta.demo_instances);
  const wanted = params.get("tab");
  const tab: "instances" | "requests" =
    tabbed && (wanted === "instances" || (wanted !== "requests" && demoRows.length > 0)) ? "instances" : "requests";
  const showTab = (next: "instances" | "requests") =>
    setParams(
      (current) => {
        const copy = new URLSearchParams(current);
        copy.set("tab", next);
        return copy;
      },
      { replace: true },
    );
  const zone = data?.meta.timezone ?? "UTC";
  const finish = useCall(
    ({ id, action, body }: { id: string; action: "done" | "cancel"; body?: object }) =>
      api.post(`/demo-requests/${encodeURIComponent(id)}/${pathPart(action)}`, body ?? {}),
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
      {tabbed && (
        <div className="tabs demo-tabs" role="tablist" aria-label={tw.tabs.label}>
          {(["instances", "requests"] as const).map((id) => (
            <button
              key={id}
              type="button"
              role="tab"
              id={`demos-tab-${id}`}
              aria-selected={tab === id}
              aria-controls={`demos-panel-${id}`}
              tabIndex={tab === id ? 0 : -1}
              className={`tab ${tab === id ? "active" : ""}`}
              onClick={() => showTab(id)}
              onKeyDown={(event) => {
                const next = demoTabForKey(id, event.key);
                if (!next) return;
                event.preventDefault();
                if (next !== id) {
                  showTab(next);
                  document.getElementById(`demos-tab-${next}`)?.focus();
                }
              }}
            >
              {id === "instances" ? tw.tabs.instances : tw.tabs.requests}
              {id === "instances" && demoRows.length > 0 && <Tag>{demoRows.length}</Tag>}
              {id === "requests" && (data?.requests.length ?? 0) > 0 && <Tag>{data?.requests.length}</Tag>}
            </button>
          ))}
        </div>
      )}
      <div
        role={tabbed ? "tabpanel" : undefined}
        id={tabbed ? `demos-panel-${tab}` : undefined}
        aria-labelledby={tabbed ? `demos-tab-${tab}` : undefined}
        className="stack"
      >
        {tabbed && tab === "instances" ? (
          <DemoInstances requests={data?.requests ?? []} />
        ) : isError && !data ? (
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
                    <ActionsHead />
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
                          <span dir="ltr">{request.email}</span> · {t.source[request.source]} ·{" "}
                          {ago(request.created_at)}
                        </div>
                      </TableCell>
                      <TableCell>
                        <bdi>{request.label || request.solution}</bdi>
                        {request.note && <div className="xsmall faint">{request.note}</div>}
                        {request.instance && (
                          <div className="xsmall">
                            {t.demoInstanceMade}{" "}
                            <Link className="mono" to={`/i/${encodeURIComponent(request.instance)}`}>
                              {request.instance}
                            </Link>
                          </div>
                        )}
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
      </div>
      {manage && tab === "requests" && <SpecialistsCard />}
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

function BookModal({ request, meta, onClose }: { request: DemoRequest; meta: DemoMeta; onClose: () => void }) {
  const t = useT(words).demos;
  const all = useT(words);
  const toast = useToast();
  const zone = meta.timezone;
  // the fields show the company's wall clock; the server gets UTC
  const first = request.start ?? `${todayIn(zone, 1)}T09:00`;
  const [starts, setStarts] = useState(() => (request.start ? toZonedInput(request.start, zone) : first));
  const [ends, setEnds] = useState(() =>
    request.end
      ? toZonedInput(request.end, zone)
      : toZonedInput(
          new Date(new Date(fromZonedInput(first, zone) ?? Date.now()).getTime() + meta.minutes * 60_000).toISOString(),
          zone,
        ),
  );
  const [chosen, setChosen] = useState<string[]>(request.assignees ?? (request.assignee ? [request.assignee] : []));
  const [source, setSource] = useState<DemoSource>("none");
  const [project, setProject] = useState("");
  const [branch, setBranch] = useState("");
  const [version, setVersion] = useState("");
  const [edition, setEdition] = useState<"community" | "enterprise">("community");
  const offer = meta.demo_sources;
  const projectId = project || offer?.projects[0]?.id || "";
  const detail = useProject(source === "branch" ? projectId : "");
  const branchNames = (detail.data?.project.branches_list ?? [])
    .filter((b) => b.stage !== "production" && b.on_github !== false)
    .map((b) => b.name);
  const branchName = branchNames.includes(branch) ? branch : (branchNames[0] ?? "");
  const versions = offer?.versions ?? [];
  const chosenVersion = versions.includes(version) ? version : (versions.at(-1) ?? "");
  const picked =
    source === "branch"
      ? { project: projectId, branch: branchName, ...(version ? { version } : {}) }
      : source === "plain"
        ? { version: chosenVersion, edition }
        : {};
  const sourceReady =
    source === "none" ||
    source === "product" ||
    (source === "branch" && Boolean(projectId && branchName)) ||
    (source === "plain" && Boolean(chosenVersion));
  const [problem, setProblem] = useState<string | null>(null);
  const startIso = fromZonedInput(starts, zone);
  const endIso = fromZonedInput(ends, zone);
  const ordered = Boolean(startIso && endIso && startIso < endIso);
  const { data: free } = useAvailability(ordered ? startIso : null, ordered ? endIso : null, request.id);
  const length = startIso && endIso ? Math.round((Date.parse(endIso) - Date.parse(startIso)) / 60_000) : meta.minutes;
  const { data: slots } = useSlots(starts.slice(0, 10), ordered ? length : meta.minutes, Boolean(starts));
  const clock = (iso: string) => zonedTime(iso, zone);
  const states = Object.fromEntries(
    (free ?? []).map((person) => [
      person.name,
      person.free
        ? { hint: t.free }
        : {
            disabled: true,
            hint: person.busy ? t.busy(clock(person.busy[0]), clock(person.busy[1])) : t.outsideHours,
          },
    ]),
  );
  const people = (free ?? []).map(({ name, display_name }) => ({ name, display_name }));
  const book = useCall(
    () =>
      api.post(`/demo-requests/${encodeURIComponent(request.id)}/schedule`, {
        assignees: chosen,
        start: startIso,
        end: endIso,
        demo_source: source,
        ...picked,
      }),
    [salesKeys.demos, ["demo-requests", "slots"], ["demo-requests", "availability"]],
  );
  const moveStart = (value: string) => {
    // Ends follows Starts and keeps the length
    const keep = startIso && endIso ? Date.parse(endIso) - Date.parse(startIso) : meta.minutes * 60_000;
    setStarts(value);
    const next = fromZonedInput(value, zone);
    if (next) setEnds(toZonedInput(new Date(Date.parse(next) + Math.max(keep, 15 * 60_000)).toISOString(), zone));
    setProblem(null);
  };
  const suggestions = (slots ?? []).slice(0, 8);
  return (
    <Modal
      title={t.bookTitle(request.name)}
      description={`${request.label || request.solution} · ${all.common.timezone(zone)}`}
      wide
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{all.common.cancel}</Button>
          <Button
            variant="primary"
            icon={<CalendarCheck />}
            disabled={!ordered || !sourceReady || !chosen.length || chosen.some((name) => states[name]?.disabled)}
            loading={book.isPending}
            onClick={() =>
              book.mutate(undefined, {
                onSuccess: () => {
                  toast("success", t.bookedToast);
                  onClose();
                },
                onError: (e) => setProblem(errorText(e)),
              })
            }
          >
            {request.status === "scheduled" ? t.move : t.book}
          </Button>
        </>
      }
    >
      <div className="sales-book">
        <div>
          <div className="sales-when">
            <Field label={t.starts} hint={t.zoneHint(zone)}>
              <Input
                type="datetime-local"
                dir="ltr"
                step={60 * 5}
                value={starts}
                min={`${todayIn(zone)}T00:00`}
                max={`${todayIn(zone, meta.days_ahead)}T23:59`}
                onChange={(e) => moveStart(e.target.value)}
              />
            </Field>
            <Field label={t.ends} error={!ordered && starts && ends ? t.endsAfter : undefined}>
              <Input
                type="datetime-local"
                dir="ltr"
                step={60 * 5}
                value={ends}
                min={starts}
                aria-invalid={!ordered || undefined}
                onChange={(e) => {
                  setEnds(e.target.value);
                  setProblem(null);
                }}
              />
            </Field>
          </div>
          {suggestions.length > 0 && (
            <div className="sales-suggested">
              <span>{t.suggested}</span>
              {suggestions.map((slot) => (
                <button key={slot.start} type="button" onClick={() => moveStart(toZonedInput(slot.start, zone))}>
                  {clock(slot.start)}
                </button>
              ))}
            </div>
          )}
        </div>
        <Field label={t.specialistsLabel} hint={t.specialistsHint} error={problem ?? undefined}>
          <PeoplePicker
            value={chosen}
            onChange={(next) => {
              setChosen(next);
              setProblem(null);
            }}
            people={people}
            states={states}
            invalid={Boolean(problem)}
            label={t.specialistsLabel}
            placeholder={all.common.picker.search}
            removeLabel={all.common.picker.remove}
            noneLabel={all.common.picker.none}
          />
        </Field>
        <div className="stack-sm" data-testid="demo-source">
          <Field label={t.demoSource.label}>
            <Segmented
              value={source}
              onChange={(value) => setSource(value as DemoSource)}
              options={[
                { value: "none", label: t.demoSource.none },
                ...(["product", "branch", "plain"] as const)
                  .filter((name) => offer?.sources.includes(name))
                  .map((name) => ({
                    value: name,
                    label: t.demoSource[name],
                    disabled: name === "product" && !request.product,
                  })),
              ]}
            />
          </Field>
          <p className="sales-switch-help">
            {source === "product" && !request.product ? t.demoSource.productOff : t.demoSource.help[source]}
          </p>
          {source === "branch" &&
            (offer?.projects.length ? (
              <div className="grid-2">
                <Field label={t.demoSource.project}>
                  <SelectBox
                    value={projectId}
                    onValueChange={(value) => {
                      setProject(value);
                      setBranch("");
                    }}
                  >
                    {offer.projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name ?? p.id}
                      </option>
                    ))}
                  </SelectBox>
                </Field>
                <Field label={t.demoSource.branchLabel} hint={branchNames.length ? undefined : t.demoSource.noBranches}>
                  <SelectBox dir="ltr" value={branchName} onValueChange={setBranch}>
                    {branchNames.map((name) => (
                      <option key={name} value={name}>
                        {name}
                      </option>
                    ))}
                  </SelectBox>
                </Field>
                <Field label={t.demoSource.version}>
                  <SelectBox dir="ltr" value={version} onValueChange={setVersion}>
                    <option value="">{t.demoSource.versionOwn}</option>
                    {versions.map((v) => (
                      <option key={v} value={v}>
                        {v}
                      </option>
                    ))}
                  </SelectBox>
                </Field>
              </div>
            ) : (
              <p className="small muted">{t.demoSource.noProjects}</p>
            ))}
          {source === "plain" && (
            <div className="grid-2">
              <Field label={t.demoSource.version}>
                <SelectBox dir="ltr" value={chosenVersion} onValueChange={setVersion}>
                  {versions.map((v) => (
                    <option key={v} value={v}>
                      {v}
                    </option>
                  ))}
                </SelectBox>
              </Field>
              <Field label={t.demoSource.edition}>
                <Segmented
                  value={edition}
                  onChange={(value) => setEdition(value as "community" | "enterprise")}
                  options={[
                    { value: "community", label: "Community" },
                    { value: "enterprise", label: "Enterprise" },
                  ]}
                />
              </Field>
            </div>
          )}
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
            disabled={!form.name.trim() || !form.email.trim()}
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
