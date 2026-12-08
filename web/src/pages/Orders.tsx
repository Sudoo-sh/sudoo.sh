// The Orders page (/orders) and an order's page (/orders/<id>): the approval chain of customers' orders
// (src/sudoo/sales/orders.py). A layer member sees the orders of their own layers, cut by the server to their part
// (finance: payment and terms; technical: modules and branch); orders.manage sees everything, enters orders and
// sets the layers and the company's name and logo on customers' e-mails.

import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Circle,
  ClipboardCheck,
  Loader2,
  XCircle,
  Plus,
  RotateCcw,
  Trash2,
  Undo2,
  Upload,
  Wrench,
  X,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ApiError, api, errorText } from "@/api/client";
import { useCall, useProjects } from "@/api/queries";
import {
  salesKeys,
  useBrand,
  useOrder,
  useOrders,
  usePeople,
  useSales,
  type Layer,
  type LayerKind,
  type Order,
  type Term,
  type TimelineStep,
} from "@/api/sales";
import { Page, PageHead, useCan } from "@/components/Shell";
import { SalesGate, useSellingOpen } from "@/components/SalesNav";
import { PeoplePicker } from "@/components/PeoplePicker";
import { Button, Callout, Empty, Field, LoadFailed, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useT } from "@/i18n";
import words from "@/i18n/sales";
import { ago, dateTime, duration } from "@/lib/format";
import { counts, matches, tileOf, type Tile } from "@/lib/orderQueue";
import { LifecycleBar, OrderTiles, PlacementChoice } from "@/components/OrderQueue";
import { ORDERS_TOUR } from "@/lib/tour";
import { useProducts } from "@/api/products";
import { usePlacement } from "@/api/sales";

const TERMS: Term[] = ["monthly", "yearly", "2y", "lifetime"];
const TONE: Record<string, "accent" | "positive" | "caution" | "negative" | undefined> = {
  pending: "accent",
  returned: "caution",
  approved: "positive",
  waiting_capacity: "caution",
  installing: "accent",
  installed: "positive",
  install_failed: "negative",
  cancelled: undefined,
};

function StatusTag({ order }: { order: Order }) {
  const t = useT(words).orders;
  return <Tag tone={TONE[order.status]}>{t.status[order.status] ?? order.status}</Tag>;
}

export function OrdersPage() {
  const t = useT(words).orders;
  const can = useCan();
  const navigate = useNavigate();
  const { data, isPending, isError, error, refetch } = useOrders();
  const [creating, setCreating] = useState(false);
  const open = useSellingOpen();
  const manage = can("orders.manage");
  const [query, setQuery] = useState("");
  const [tile, setTile] = useState<Tile | null>(null);
  const [status, setStatus] = useState("");
  const all = data?.orders ?? [];
  const shown = all.filter(
    (order) => matches(order, query) && (!tile || tileOf(order) === tile) && (!status || order.status === status),
  );
  return (
    <Page>
      <PageHead
        title={t.title}
        tour={ORDERS_TOUR}
        actions={
          manage && (
            <Button
              variant="primary"
              icon={<Plus />}
              disabled={!open}
              onClick={() => setCreating(true)}
              data-tour="orders-new"
            >
              {t.new}
            </Button>
          )
        }
      >
        {manage ? t.lead : t.leadMember}
      </PageHead>
      <SalesGate />
      {manage && data && all.length > 0 && (
        <>
          <OrderTiles counts={counts(all)} active={tile} onPick={setTile} />
          <div className="row-wrap" style={{ gap: 8 }}>
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={t.queue.search}
              aria-label={t.queue.search}
              style={{ maxWidth: 420 }}
            />
            <SelectBox value={status} onValueChange={setStatus} aria-label={t.queue.allStatuses}>
              <option value="">{t.queue.allStatuses}</option>
              {Object.keys(t.status).map((key) => (
                <option key={key} value={key}>
                  {t.status[key]}
                </option>
              ))}
            </SelectBox>
            <span className="small muted">{t.queue.shown(shown.length, all.length)}</span>
          </div>
        </>
      )}
      <section className="card rise" data-tour="orders-list">
        {isError && !data ? (
          <LoadFailed error={error} onRetry={refetch} />
        ) : isPending ? (
          <div className="card-body">
            <Skeleton height={140} />
          </div>
        ) : !data.orders.length ? (
          <Empty icon={<ClipboardCheck />} title={t.none}>
            {manage ? t.noneText : t.noneMember}
          </Empty>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.columns.customer}</TableHead>
                <TableHead>{t.columns.solution}</TableHead>
                <TableHead>{t.columns.status}</TableHead>
                <TableHead className="hide-sm">{t.columns.waiting}</TableHead>
                <TableHead className="hide-sm">{t.columns.entered}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((order) => (
                <TableRow
                  key={order.id}
                  className="sales-row"
                  tabIndex={0}
                  onClick={() => navigate(`/orders/${order.id}`, { viewTransition: true })}
                  onKeyDown={(event) => event.key === "Enter" && navigate(`/orders/${order.id}`)}
                >
                  <TableCell>
                    <bdi>{order.customer_name}</bdi>
                  </TableCell>
                  <TableCell>
                    <bdi>{order.solution}</bdi>
                    {order.kind && order.kind !== "new" && (
                      <>
                        {" "}
                        <Tag>{t.kindNames[order.kind]}</Tag>
                      </>
                    )}
                    {order.trial_ends_at && (
                      <>
                        {" "}
                        <Tag>{t.trial}</Tag>
                      </>
                    )}
                  </TableCell>
                  <TableCell>
                    <span className="row-wrap" style={{ gap: 4 }}>
                      {order.can_decide && <span className="sales-turn">{t.yourTurn}</span>}
                      <StatusTag order={order} />
                    </span>
                    {manage && <LifecycleBar order={order} />}
                  </TableCell>
                  <TableCell className="small muted hide-sm">
                    {order.waiting_for ? <bdi>{order.waiting_for.name}</bdi> : "—"}
                  </TableCell>
                  <TableCell className="small muted hide-sm nowrap">{ago(order.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </section>
      {manage && <LayersCard />}
      {manage && <BrandCard />}
      {creating && <NewOrder onClose={() => setCreating(false)} />}
    </Page>
  );
}

function Timeline({ steps, staff }: { steps: TimelineStep[]; staff: boolean }) {
  const t = useT(words).orders;
  return (
    <section className="card rise" data-testid="order-timeline">
      <div className="card-head">
        <h2>{t.timeline}</h2>
        <span className="muted">{t.timelineHint}</span>
      </div>
      <div className="card-body">
        <ol className="stack" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {steps.map((step) => {
            const Icon =
              step.state === "done"
                ? CheckCircle2
                : step.state === "failed"
                  ? XCircle
                  : step.state === "running"
                    ? Loader2
                    : Circle;
            const tone =
              step.state === "done" ? "positive" : step.state === "failed" || step.stuck ? "negative" : "muted";
            return (
              <li key={step.id} data-state={step.state} style={{ display: "flex", gap: 10, alignItems: "baseline" }}>
                <Icon className={tone} size={16} aria-label={t.stepStates[step.state]} style={{ flex: "none" }} />
                <span>
                  <b>
                    {step.id.startsWith("approval_")
                      ? t.stepApproval(step.name.replace(/^Approval: /, ""))
                      : (t.stepNames[step.id] ?? step.name)}
                  </b>{" "}
                  <span className="muted">
                    {t.stepStates[step.state]}
                    {step.state === "running" && step.running_for != null && (
                      <> {t.stepRunning(duration(step.running_for))}</>
                    )}
                    {step.stuck && (
                      <>
                        , <b className="negative">{t.stepStuck}</b>
                      </>
                    )}
                    {step.retries > 0 && <>, {t.stepRetries(step.retries)}</>}
                    {!step.observed && <>, {t.inferred}</>}
                    {step.ended_at && step.observed && <>, {ago(step.ended_at)}</>}
                  </span>
                  {staff && step.detail && <div className="muted">{step.detail}</div>}
                </span>
              </li>
            );
          })}
        </ol>
      </div>
    </section>
  );
}

function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="sales-facts">
      {rows
        .filter(([, value]) => value !== "" && value != null)
        .map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
    </dl>
  );
}

export function OrderPage() {
  const { id = "" } = useParams();
  const t = useT(words).orders;
  const all = useT(words);
  const can = useCan();
  const toast = useToast();
  const { data: order, isPending, error, refetch } = useOrder(id);
  const open = useSellingOpen();
  const refresh = [salesKeys.orders, salesKeys.order(id)];
  const decide = useCall(
    ({
      action,
      reason,
      ...where
    }: {
      action: "approve" | "return";
      reason?: string;
      server?: string;
      override?: boolean;
    }) => api.post<Order>(`/orders/${encodeURIComponent(id)}/${action}`, { version: order?.version, reason, ...where }),
    refresh,
  );
  const manageCall = useCall(
    ({ action, body }: { action: "resubmit" | "cancel" | "install" | "retry"; body?: object }) =>
      api.post(`/orders/${encodeURIComponent(id)}/${action}`, body ?? {}),
    refresh,
  );
  const [asking, setAsking] = useState<null | "return" | "cancel">(null);
  const [reason, setReason] = useState("");
  // where the instance goes: the choice at the last approval, or at Try again (sales/placement.py)
  const seesTechnical = order?.view === "all" || order?.view === "technical";
  const retrying = can("orders.manage") && order?.status === "waiting_capacity";
  const placing = usePlacement(id, Boolean(seesTechnical && (order?.can_decide || retrying)));
  const [picked, setPicked] = useState("");
  const [anyway, setAnyway] = useState(false);
  const where = placing.data && placing.data.mode !== "automatic" ? placing.data : null;
  const editable = Boolean(where && (where.can_choose || (retrying && !order?.can_decide)));
  const server = picked || where?.suggested || "";
  const chosen = where?.servers?.find((row) => row.id === server);
  const shut = Boolean(chosen?.over && where?.full_action === "block");
  const stuck = editable && Boolean(chosen?.warn) && !anyway;
  const failed = (e: unknown) => {
    if (e instanceof ApiError && e.status === 409) {
      toast("info", t.conflict);
      void refetch();
    } else toast("error", t.approve, errorText(e));
  };
  const back = (
    <div className="row">
      <Button asChild variant="ghost" size="sm">
        <Link to="/orders" viewTransition>
          <ArrowLeft className="flip-rtl" /> {t.back}
        </Link>
      </Button>
    </div>
  );
  if (isPending)
    return (
      <Page>
        <Skeleton height={240} />
      </Page>
    );
  if (!order)
    return (
      <Page>
        {back}
        <section className="card rise">
          {error instanceof ApiError && error.status === 404 ? (
            <Empty icon={<ClipboardCheck />} title={t.notFound} />
          ) : (
            <LoadFailed error={error} onRetry={refetch} />
          )}
        </section>
      </Page>
    );
  const manage = can("orders.manage");
  return (
    <Page>
      {back}
      <PageHead
        title={
          <>
            <bdi>{order.solution}</bdi> · <bdi>{order.customer_name}</bdi>
          </>
        }
        actions={
          <>
            {order.can_decide && (
              <>
                <Button icon={<Undo2 />} disabled={!open} onClick={() => setAsking("return")}>
                  {t.giveBack}
                </Button>
                <Button
                  variant="primary"
                  icon={<Check />}
                  loading={decide.isPending}
                  disabled={!open || (where?.can_choose === true && (stuck || shut))}
                  onClick={() =>
                    decide.mutate(
                      { action: "approve", ...(where?.can_choose ? { server, override: anyway } : {}) },
                      { onSuccess: () => toast("success", t.approved), onError: failed },
                    )
                  }
                >
                  {t.approve}
                </Button>
              </>
            )}
            {manage && order.status === "returned" && (
              <Button
                icon={<RotateCcw />}
                disabled={!open}
                onClick={() =>
                  manageCall.mutate(
                    { action: "resubmit" },
                    { onError: (e) => toast("error", t.resubmit, errorText(e)) },
                  )
                }
              >
                {t.resubmit}
              </Button>
            )}
            {manage && (order.status === "waiting_capacity" || order.provision?.attention) && (
              <Button
                variant="primary"
                icon={<RotateCcw />}
                loading={manageCall.isPending}
                onClick={() =>
                  manageCall.mutate(
                    { action: "retry", body: editable ? { server, override: anyway } : {} },
                    {
                      onSuccess: () => toast("success", t.retryStarted),
                      onError: (e) => toast("error", t.retry, errorText(e)),
                    },
                  )
                }
              >
                {t.retry}
              </Button>
            )}
            {manage && (order.status === "approved" || order.status === "install_failed") && (
              <Button
                icon={<Wrench />}
                disabled={!open}
                onClick={() =>
                  manageCall.mutate(
                    { action: "install" },
                    {
                      onSuccess: () => toast("success", t.installStarted),
                      onError: (e) => toast("error", t.install, errorText(e)),
                    },
                  )
                }
              >
                {t.install}
              </Button>
            )}
            {manage &&
              ["pending", "returned", "approved", "waiting_capacity", "install_failed"].includes(order.status) && (
                <Button variant="ghost" icon={<Trash2 />} disabled={!open} onClick={() => setAsking("cancel")}>
                  {t.cancelOrder}
                </Button>
              )}
          </>
        }
      >
        <StatusTag order={order} />{" "}
        {order.waiting_for && (
          <span className="muted">
            {all.orders.columns.waiting}: <bdi>{order.waiting_for.name}</bdi>
          </span>
        )}
      </PageHead>
      <SalesGate />
      {where && (
        <PlacementChoice
          placement={where}
          server={server}
          override={anyway}
          onServer={(next) => {
            setPicked(next);
            setAnyway(false);
          }}
          onOverride={setAnyway}
          editable={editable}
        />
      )}
      {order.placement && !where && (
        <p className="muted">
          {t.placement.chosenBy(order.placement.name, order.placement.by)}
          {order.placement.overridden ? ` (${t.placement.overridden})` : ""}
        </p>
      )}
      {order.provision?.attention && (
        <Callout tone="danger">
          <b>{t.attentionTitle}</b> {order.provision.reason}
        </Callout>
      )}
      {order.status === "waiting_capacity" && (
        <Callout tone="warning">
          <b>{t.waitingTitle}</b> {order.provision?.reason ?? t.waitingNoReason}{" "}
          <span className="muted">
            {order.provision?.since && <>{t.waitingSince(ago(order.provision.since))} </>}
            {order.provision?.tries ? t.waitingTries(order.provision.tries) : null}
          </span>
        </Callout>
      )}
      {order.timeline && order.timeline.length > 0 && <Timeline steps={order.timeline} staff={Boolean(manage)} />}
      {order.view === "finance" && <Callout>{t.viewFinance}</Callout>}
      {order.view === "technical" && <Callout>{t.viewTechnical}</Callout>}
      <div className={order.finance && order.modules ? "grid-2" : "stack"}>
        {order.finance && (
          <section className="card rise">
            <div className="card-head">
              <h2>{t.finance}</h2>
            </div>
            <div className="card-body">
              <Facts
                rows={[
                  [
                    t.amount,
                    order.finance.amount && (
                      <span className="tabular" dir="ltr">
                        {order.finance.amount} {order.finance.currency}
                      </span>
                    ),
                  ],
                  [t.term, all.terms[order.finance.term]],
                  [t.updates, order.finance.updates === "follow" ? t.updatesFollow : t.updatesStay],
                  [t.payment, order.finance.payment === "trial" ? t.trial : <bdi key="p">{order.finance.payment}</bdi>],
                  [t.trialEnds, order.trial_ends_at && dateTime(order.trial_ends_at)],
                  [
                    t.options,
                    order.finance.options?.length ? (
                      <span key="o" className="row-wrap" style={{ gap: 4 }}>
                        {order.finance.options.map((option) => (
                          <Tag key={option} mono>
                            {option}
                          </Tag>
                        ))}
                      </span>
                    ) : null,
                  ],
                  [t.reference, <bdi key="r">{order.finance.reference}</bdi>],
                  [
                    t.panelSubscription,
                    order.panel_subscription && <span className="mono">{order.panel_subscription}</span>,
                  ],
                ]}
              />
            </div>
          </section>
        )}
        {order.modules && (
          <section className="card rise">
            <div className="card-head">
              <h2>{t.technical}</h2>
            </div>
            <div className="card-body">
              <Facts
                rows={[
                  [
                    t.productVersion,
                    order.product_version &&
                      (order.kind === "update" ? (
                        t.updateTo(order.product_version)
                      ) : (
                        <span className="mono" dir="ltr">
                          {order.product} {order.product_version}
                        </span>
                      )),
                  ],
                  [t.project, order.project && <bdi>{order.project}</bdi>],
                  [t.branch, order.branch && <span className="mono">{order.branch}</span>],
                  [t.instance, order.instance && <span className="mono">{order.instance}</span>],
                  [
                    t.modules,
                    <span key="m" className="row-wrap" style={{ gap: 4 }}>
                      {order.modules.map((module) => (
                        <Tag key={module} mono>
                          {module}
                        </Tag>
                      ))}
                    </span>,
                  ],
                ]}
              />
            </div>
          </section>
        )}
      </div>
      <section className="card rise">
        <div className="card-head">
          <h2>{t.history}</h2>
        </div>
        <ol className="sales-timeline card-body">
          {order.steps.map((step, index) => (
            <li key={index}>
              <span className={`dot ${step.action === "returned" || step.action === "cancelled" ? "warn" : ""}`} />
              <div>
                <b>
                  <bdi>{step.by}</bdi>
                </b>{" "}
                {t.actions[step.action] ?? step.action}
                {step.layer_name && (
                  <>
                    {" "}
                    · <bdi>{step.layer_name}</bdi>
                  </>
                )}
                <div className="xsmall faint">{dateTime(step.at)}</div>
                {step.reason && <p className="small">{step.reason}</p>}
              </div>
            </li>
          ))}
        </ol>
      </section>
      {asking && (
        <Modal
          title={asking === "return" ? t.returnTitle : t.cancelTitle}
          description={asking === "return" ? t.returnText : undefined}
          onClose={() => setAsking(null)}
          footer={
            <>
              <Button onClick={() => setAsking(null)}>{all.common.cancel}</Button>
              <Button
                variant={asking === "cancel" ? "danger" : "primary"}
                icon={asking === "return" ? <Undo2 /> : <X />}
                disabled={!reason.trim()}
                loading={decide.isPending || manageCall.isPending}
                onClick={() => {
                  const done = { onSuccess: () => setAsking(null), onError: failed };
                  if (asking === "return")
                    decide.mutate(
                      { action: "return", reason },
                      {
                        ...done,
                        onSuccess: () => {
                          setAsking(null);
                          toast("success", t.returned);
                        },
                      },
                    );
                  else manageCall.mutate({ action: "cancel", body: { reason } }, done);
                }}
              >
                {asking === "return" ? t.giveBack : t.cancelOrder}
              </Button>
            </>
          }
        >
          <Field label={all.common.reason} hint={all.common.reasonHint}>
            <Textarea dir="auto" autoFocus value={reason} onChange={(e) => setReason(e.target.value)} />
          </Field>
        </Modal>
      )}
    </Page>
  );
}

function NewOrder({ onClose }: { onClose: () => void }) {
  const t = useT(words).orders;
  const all = useT(words);
  const toast = useToast();
  const navigate = useNavigate();
  const { data: projects } = useProjects();
  const [form, setForm] = useState({
    customer: "",
    customer_name: "",
    solution: "",
    product: "",
    modules: "",
    project: "",
    branch: "main",
    amount: "",
    currency: "USD",
    term: "monthly" as Term,
  });
  const set = (key: keyof typeof form) => (value: string) => setForm({ ...form, [key]: value });
  const create = useCall(
    () =>
      api.post<Order>("/orders", {
        customer: form.customer.trim(),
        customer_name: form.customer_name,
        solution: form.solution,
        product: form.product,
        // left empty with a Product: the server takes the Product's modules for the branch's version
        modules: form.modules.split(/[\s,]+/).filter(Boolean),
        project: form.project,
        branch: form.branch.trim(),
        finance: { amount: form.amount.trim(), currency: form.currency, term: form.term },
      }),
    [salesKeys.orders],
  );
  const { data: catalog } = useProducts();
  const offered = (catalog?.items ?? []).filter((product) => product.status === "active");
  const ready =
    form.customer_name.trim() && form.solution.trim() && (form.modules.trim() || form.product) && form.project;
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
            disabled={!ready}
            loading={create.isPending}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: (order) => {
                  toast("success", t.form.created);
                  onClose();
                  navigate(`/orders/${order.id}`);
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
        <Field label={t.form.customerName}>
          <Input
            dir="auto"
            autoFocus
            value={form.customer_name}
            onChange={(e) => set("customer_name")(e.target.value)}
          />
        </Field>
        <Field label={t.form.customer} hint={t.form.customerHint}>
          <Input dir="ltr" value={form.customer} onChange={(e) => set("customer")(e.target.value)} />
        </Field>
        <Field label={t.form.solution}>
          <Input dir="auto" value={form.solution} onChange={(e) => set("solution")(e.target.value)} />
        </Field>
        <Field label={t.form.product} hint={t.form.productHint}>
          <SelectBox
            value={form.product}
            onValueChange={(product) =>
              setForm({
                ...form,
                product,
                solution: form.solution || offered.find((p) => p.id === product)?.name || "",
              })
            }
            placeholder="-"
          >
            <option value="">{t.form.noProduct}</option>
            {offered.map((product) => (
              <option key={product.id} value={product.id}>
                {product.name}
              </option>
            ))}
          </SelectBox>
        </Field>
        <Field label={t.form.modules} hint={form.product ? t.form.modulesFromProduct : t.form.modulesHint}>
          <Input dir="ltr" value={form.modules} onChange={(e) => set("modules")(e.target.value)} />
        </Field>
        <Field label={t.form.project}>
          <SelectBox value={form.project} onValueChange={set("project")} placeholder="-">
            <option value="">{t.form.chooseProject}</option>
            {(projects?.projects ?? []).map((project) => (
              <option key={project.id} value={project.id}>
                {project.name}
              </option>
            ))}
          </SelectBox>
        </Field>
        <Field label={t.form.branch}>
          <Input dir="ltr" value={form.branch} onChange={(e) => set("branch")(e.target.value)} />
        </Field>
        <Field label={t.form.amount}>
          <Input dir="ltr" inputMode="decimal" value={form.amount} onChange={(e) => set("amount")(e.target.value)} />
        </Field>
        <Field label={t.form.currency}>
          <Input
            dir="ltr"
            maxLength={3}
            value={form.currency}
            onChange={(e) => set("currency")(e.target.value.toUpperCase())}
          />
        </Field>
      </div>
      <Field label={t.term}>
        <Segmented
          value={form.term}
          onChange={set("term")}
          options={TERMS.map((value) => ({ value, label: all.terms[value] }))}
        />
      </Field>
    </Modal>
  );
}

function LayersCard() {
  const t = useT(words).orders.layers;
  const all = useT(words);
  const toast = useToast();
  const { data } = useSales();
  const [draft, setDraft] = useState<Layer[] | null>(null);
  const { data: people } = usePeople(true);
  const layers = draft ?? data?.layers ?? [];
  const save = useCall(() => api.put<Layer[]>("/sales/layers", { layers }), [salesKeys.overview, salesKeys.orders]);
  const change = (index: number, patch: Partial<Layer>) =>
    setDraft(layers.map((layer, i) => (i === index ? { ...layer, ...patch } : layer)));
  return (
    <section className="card rise" data-tour="orders-layers">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        {layers.map((layer, index) => (
          <div className="sales-layer" key={index}>
            <span className="sales-layer-step tabular">{index + 1}</span>
            <Field label={t.name}>
              <Input dir="auto" value={layer.name} onChange={(e) => change(index, { name: e.target.value })} />
            </Field>
            <Field label={t.kind}>
              <Segmented
                value={layer.kind}
                onChange={(kind: LayerKind) => change(index, { kind })}
                options={(["finance", "technical"] as const).map((value) => ({
                  value,
                  label: all.orders.kinds[value],
                }))}
              />
            </Field>
            <Field label={all.common.members}>
              <PeoplePicker
                value={layer.members}
                onChange={(members) => change(index, { members })}
                people={people ?? []}
                label={`${all.common.members}: ${layer.name}`}
                placeholder={all.common.picker.search}
                removeLabel={all.common.picker.remove}
                noneLabel={all.common.picker.none}
              />
            </Field>
            <Button
              variant="ghost"
              size="sm"
              icon={<Trash2 />}
              aria-label={t.remove}
              disabled={layers.length <= 2}
              onClick={() => setDraft(layers.filter((_, i) => i !== index))}
            />
          </div>
        ))}
        <div className="row">
          <Button
            icon={<Plus />}
            size="sm"
            disabled={layers.length >= 6}
            onClick={() =>
              setDraft([...layers, { id: `layer-${layers.length + 1}`, name: "", kind: "technical", members: [] }])
            }
          >
            {t.add}
          </Button>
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

function BrandCard() {
  const t = useT(words).orders.brand;
  const all = useT(words);
  const toast = useToast();
  const { data } = useBrand(true);
  const [name, setName] = useState<string | null>(null);
  const save = useCall((body: object) => api.put("/company/brand", body), [salesKeys.brand]);
  const done = {
    onSuccess: () => {
      setName(null);
      toast("success", all.common.saved);
    },
    onError: (e: unknown) => toast("error", all.common.notSaved, errorText(e)),
  };
  const upload = (file: File | undefined) => {
    if (!file) return;
    if (file.size > 40 * 1024) {
      toast("error", t.tooBig);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => save.mutate({ logo: String(reader.result).split(",")[1] ?? "" }, done);
    reader.readAsDataURL(file);
  };
  return (
    <section className="card rise">
      <div className="card-head">
        <div className="spacer">
          <h2>{t.title}</h2>
          <div className="sub">{t.text}</div>
        </div>
      </div>
      <div className="card-body stack">
        <div className="row-wrap" style={{ alignItems: "flex-end", gap: 12 }}>
          <Field label={t.name} className="spacer">
            <Input dir="auto" value={name ?? data?.name ?? ""} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Button disabled={name === null} loading={save.isPending} onClick={() => save.mutate({ name }, done)}>
            {all.common.save}
          </Button>
        </div>
        <div className="row-wrap" style={{ gap: 12 }}>
          <span className="sales-logo">
            {data?.logo_url ? <img src={data.logo_url} alt={t.logo} /> : <span className="faint">{t.logo}</span>}
          </span>
          <Button asChild size="sm">
            <label>
              <Upload /> {t.choose}
              <input type="file" accept="image/png,image/jpeg" hidden onChange={(e) => upload(e.target.files?.[0])} />
            </label>
          </Button>
          {data?.logo && (
            <Button
              size="sm"
              variant="ghost"
              icon={<Trash2 />}
              onClick={() => save.mutate({ remove_logo: true }, done)}
            >
              {t.remove}
            </Button>
          )}
        </div>
      </div>
    </section>
  );
}
