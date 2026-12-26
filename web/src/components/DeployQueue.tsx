// The deploy queue (src/sudoo/instances/deploy_queue.py): a seamless update that waits for room on the server for its
// second copy of Odoo. On the instance's page, "Waiting for room on the server" with its place in the queue, why it
// waits (the memory it needs against what is free) and what happens if the server stays full, plus "Update now with
// a restart" (POST /instances/<name>/deploy/restart-now; a production instance confirms) and Cancel (DELETE
// /instances/<name>/deploy/queue). On the Maintenance page, the whole queue for administrators (GET /deploy-queue).

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Hourglass, RotateCw, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useDeployQueue } from "@/api/queries";
import type { InstanceDeploy, QueuedDeploy } from "@/api/types";
import { Button, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import words from "@/i18n/deploy-queue";
import { bytes, dateTime } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { useMe } from "./Session";
import { StageTag } from "./StageTag";

const deployKey = (name: string) => [...keys.instance(name), "deploy"] as const;

/** Why the update waits, in a sentence. */
function Reason({ item }: { item: QueuedDeploy }) {
  const t = useT(words).reason;
  if (item.reason === "room" && item.needed_bytes != null)
    return (
      <>
        {item.free_bytes == null
          ? t.roomUnknown(bytes(item.needed_bytes))
          : t.room(bytes(item.needed_bytes), bytes(Math.max(0, item.free_bytes)))}
      </>
    );
  if (item.reason === "room") return <>{t.parallel}</>;
  if (item.reason === "memory" || item.reason === "disk")
    return <>{t[item.reason](bytes(item.needed_bytes ?? 0), bytes(Math.max(0, item.free_bytes ?? 0)))}</>;
  if (item.can_restart === false && item.reason === "window") return <>{t.windowNoBranch}</>;
  if (item.can_restart === false && item.reason === "locked") return <>{t.lockedNoBranch}</>;
  return <>{t[item.reason]}</>;
}

/** Update now with a restart, and Cancel: the calls, their toasts and the confirmation. */
function useActions(item: QueuedDeploy) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const name = item.instance;
  const refresh = () => {
    void client.invalidateQueries({ queryKey: deployKey(item.instance) });
    void client.invalidateQueries({ queryKey: keys.instance(item.instance) });
    void client.invalidateQueries({ queryKey: ["deploy-queue"] });
  };
  const restart = useMutation({
    mutationFn: () =>
      api.post<{ kind?: string }>(
        `/instances/${pathPart(name)}/deploy/restart-now`,
        item.stage === "production" ? { confirm_production: true } : {},
      ),
    onSuccess: (answer) => {
      toast("success", answer && answer.kind === "deploy" ? t.startsAfter : t.started);
      refresh();
    },
    onError: (failure) => toast("error", t.failed, errorText(failure)),
  });
  const cancel = useMutation({
    mutationFn: () => api.del(`/instances/${pathPart(name)}/deploy/queue`),
    onSuccess: () => {
      toast("success", t.cancelled);
      refresh();
    },
    onError: (failure) => toast("error", t.failed, errorText(failure)),
  });
  const update = useMutation({
    mutationFn: () => api.post(`/instances/${pathPart(name)}/actions/update`, {}),
    onSuccess: () => {
      toast("success", t.updateStarted);
      refresh();
    },
    onError: (failure) => toast("error", t.failed, errorText(failure)),
  });
  return { restart, cancel, update };
}

function Buttons({ item, small, labelled }: { item: QueuedDeploy; small?: boolean; labelled?: boolean }) {
  const t = useT(words);
  const { restart, cancel, update } = useActions(item);
  const [asking, setAsking] = useState(false);
  const size = small ? "sm" : undefined;
  // nothing is short, or there is no other way to update: a person's update simply starts now
  const plain = item.reason === "settling" || item.can_restart === false;
  return (
    <>
      {plain ? (
        <Button
          size={size}
          variant={small ? "soft" : "primary"}
          icon={small ? undefined : <RotateCw />}
          loading={update.isPending}
          onClick={() => update.mutate()}
        >
          {t.updateNow}
        </Button>
      ) : (
        <Button
          size={size}
          variant={small ? "soft" : "primary"}
          icon={small ? undefined : <RotateCw />}
          aria-label={labelled ? t.restartLabel(item.instance) : undefined}
          disabled={item.restart_now}
          onClick={() => setAsking(true)}
        >
          {t.restartNow}
        </Button>
      )}
      <Button
        size={size}
        variant={small ? "soft" : "ghost"}
        icon={small ? undefined : <X />}
        aria-label={labelled ? t.cancelLabel(item.instance) : undefined}
        loading={cancel.isPending}
        onClick={() => cancel.mutate()}
      >
        {t.cancel}
      </Button>
      {asking && (
        <Modal
          title={t.restartTitle}
          description={t.restartText}
          onClose={() => setAsking(false)}
          footer={
            <>
              <Button variant="ghost" onClick={() => setAsking(false)}>
                {t.close}
              </Button>
              <Button
                variant="primary"
                loading={restart.isPending}
                onClick={() => restart.mutate(undefined, { onSettled: () => setAsking(false) })}
              >
                {t.confirm}
              </Button>
            </>
          }
        >
          {item.stage === "production" ? <p className="small">{t.productionNote}</p> : null}
        </Modal>
      )}
    </>
  );
}

/** The instance page's card while its update waits in the deploy queue; nothing otherwise. */
export function DeployQueued({
  name,
  production,
  canUpdate,
  busy,
}: {
  name: string;
  production: boolean;
  canUpdate: boolean;
  busy: boolean;
}) {
  const t = useT(words);
  const { data } = useQuery({
    queryKey: deployKey(name),
    queryFn: () => api.get<InstanceDeploy>(`/instances/${encodeURIComponent(name)}/deploy`),
    // the queue moves without the instance changing: read again while something waits
    refetchInterval: (query) => (query.state.data?.queue || busy ? 5000 : false),
  });
  const item = data?.queue;
  if (!item) return null;
  const settling = item.reason === "settling";
  return (
    <section
      className="card pad deploy-queued"
      data-testid="deploy-queued"
      data-production={production || undefined}
      aria-labelledby={`${name}-queued`}
    >
      <h2 className="deploy-queued-head" id={`${name}-queued`}>
        <Hourglass aria-hidden="true" />
        {settling ? t.settling : t.title}
        <Tag tone="accent">{settling ? t.soFar(item.pushes) : t.position(item.position)}</Tag>
      </h2>
      <ol className="deploy-queued-steps" aria-label={settling ? t.settling : t.title}>
        <li data-status="waiting" aria-current="step">
          <Reason item={item} />
        </li>
      </ol>
      {!settling && (
        <p className="small muted">
          {item.when_full === "wait_then_restart" && item.restart_at
            ? t.whenFull.wait_then_restart(dateTime(item.restart_at))
            : item.when_full === "wait_then_restart"
              ? t.whenFull.wait
              : t.whenFull[item.when_full]}
          {item.pushes > 1 ? ` ${t.pushes(item.pushes)}.` : ""}
        </p>
      )}
      {canUpdate && (
        <div className="row-wrap" style={{ gap: 8 }}>
          <Buttons item={item} />
        </div>
      )}
    </section>
  );
}

/** At the top of a branch's history: its next update while it waits, with why and how many pushes it holds. */
export function WaitingUpdates({ instances }: { instances: string[] }) {
  const t = useT(words);
  const { data } = useDeployQueue(instances.length > 0);
  const waiting = (data ?? []).filter((item) => instances.includes(item.instance));
  if (!waiting.length) return null;
  return (
    <ul className="bh-waiting" aria-label={t.waiting}>
      {waiting.map((item) => (
        <li key={item.id} className="bh-card note" data-testid="waiting-update">
          <div className="bh-note-head">
            <Hourglass className="bh-waiting-icon" aria-hidden />
            <span className="bh-kind">{item.reason === "settling" ? t.settling : t.waiting}</span>
            <span className="bh-skip">{t.soFar(item.pushes)}</span>
            <span className="spacer" />
            <bdi className="bh-meta">{item.instance}</bdi>
          </div>
          <p className="small muted">
            <Reason item={item} />
          </p>
        </li>
      ))}
    </ul>
  );
}

/** The Maintenance page's list of the whole deploy queue, for super admins and admins; nothing when it is empty. */
export function DeployQueueList() {
  const t = useT(words);
  const me = useMe();
  const admin = me.role === "admin" || me.role === "super_admin";
  const { data } = useDeployQueue(admin);
  if (!admin || !data?.length) return null;
  return (
    <section className="card expiry-card rise deploy-queue-list" aria-labelledby="deploy-queue-title">
      <div className="expiry-head">
        <Hourglass aria-hidden />
        <div>
          <h2 id="deploy-queue-title">{t.listTitle}</h2>
          <p className="sub">{t.listText}</p>
        </div>
      </div>
      <ul className="expiry-list">
        {data.map((item) => (
          <li className="expiry-row" key={item.id}>
            <div className="expiry-name">
              <Link to={`/i/${pathPart(item.instance)}`} viewTransition className="truncate">
                {item.instance}
              </Link>
              <span className="sub">
                <Reason item={item} />
              </span>
            </div>
            <StageTag stage={item.stage} />
            <span className="expiry-when">
              <Tag tone="accent">{t.position(item.position)}</Tag>
            </span>
            <span className="flex gap-2">
              <Buttons item={item} small labelled />
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}
