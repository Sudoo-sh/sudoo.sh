// Moving a whole project to another server (GET/POST /projects/<id>/move, web/v1/promotion.py, projects/move.py):
// the target server, when (now, the next maintenance window or a chosen time), the steps of the latest move one by
// one, cancelling a planned move and moving a finished one back. A card of the project's Settings tab. It only
// shows the form while PROJECT_MOVE is on.

import { useQuery } from "@tanstack/react-query";
import { ArrowRightLeft, CircleHelp, Undo2, X } from "lucide-react";
import { useState } from "react";
import { api, call, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { ProjectDetail, ProjectMove as Move, ProjectMoveMeta } from "@/api/types";
import { Tour } from "@/components/Tour";
import { useCan } from "@/components/Shell";
import { Button, Callout, Field, Segmented, Skeleton, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/project-move";
import { PROJECT_MOVE_TOUR, askTour } from "@/lib/tour";
import { ago } from "@/lib/format";
import { pathPart } from "@/lib/path-part";

type When = "now" | "window" | "custom";
const key = (id: string) => ["project", id, "move"] as const;
const path = (id: string) => `/projects/${encodeURIComponent(id)}/move`;
const tone = (state: string) =>
  state === "done" || state === "moved" || state === "back"
    ? "positive"
    : state === "failed" || state === "needs_attention"
      ? "negative"
      : state === "rolled_back" || state === "moving_back"
        ? "caution"
        : undefined;

export function ProjectMove({ project }: { project: ProjectDetail }) {
  const t = useT(words);
  const can = useCan();
  const toast = useToast();
  const [server, setServer] = useState("");
  const [when, setWhen] = useState<When>("now");
  const [at, setAt] = useState("");
  const [confirm, setConfirm] = useState(false);
  const query = useQuery({
    queryKey: key(project.id),
    queryFn: () => call<Move[]>("GET", path(project.id)),
    refetchInterval: (q) =>
      q.state.data?.data.some((m) => m.state === "running" || m.state === "planned") ? 5000 : false,
  });
  const refresh = [key(project.id), keys.project(project.id), keys.instances];
  const plan = useCall(
    (body: { server: string; when: string | number; confirm_production: boolean }) =>
      api.post<Move>(path(project.id), body),
    refresh,
  );
  const act = useCall(
    (args: { id: string; what: "cancel" | "back" }) =>
      api.post<Move>(`${path(project.id)}/${pathPart(args.id)}/${pathPart(args.what)}`, {}),
    refresh,
  );
  if (!can("instances.move")) return null;
  if (query.isPending) {
    return (
      <section className="card">
        <div className="card-head">
          <h2>{t.title}</h2>
        </div>
        <div className="card-body stack">
          <Skeleton height={36} />
        </div>
      </section>
    );
  }
  if (query.error) return null;
  const moves = query.data.data;
  const meta = query.data.meta as unknown as ProjectMoveMeta;

  const busy = moves.some((m) => m.state === "planned" || m.state === "running");
  const names = new Map(meta.servers.map((s) => [s.id, s.name]));
  const name = (id: string) => names.get(id) ?? id;
  const targets = meta.servers.filter((s) => !meta.current.includes(s.id));
  const chosen = server || targets[0]?.id || "";
  const current = meta.current.map(name).join(", ");
  const customSeconds = at ? Math.floor(new Date(at).getTime() / 1000) : 0;
  const ready =
    meta.enabled &&
    !busy &&
    meta.current.length === 1 &&
    chosen !== "" &&
    confirm &&
    (when !== "custom" || customSeconds > 0);
  const send = () =>
    plan.mutate(
      {
        server: chosen,
        when: when === "custom" ? customSeconds : when,
        confirm_production: confirm,
      },
      {
        onSuccess: () => {
          toast("success", t.planned);
          setConfirm(false);
        },
        onError: (e) => toast("error", t.notPlanned, errorText(e)),
      },
    );
  return (
    <section className="card project-move" data-tour="project-move">
      <Tour def={PROJECT_MOVE_TOUR} />
      <div className="card-head">
        <h2>{t.title}</h2>
        <Button
          variant="ghost"
          icon={<CircleHelp />}
          aria-label={t.help}
          onClick={() => askTour(PROJECT_MOVE_TOUR.id)}
        />
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {!meta.enabled && <Callout tone="info">{t.off}</Callout>}
        {meta.enabled && meta.current.length === 0 && <p className="small muted">{t.noInstances}</p>}
        {meta.enabled && meta.current.length > 1 && <Callout tone="warning">{t.split}</Callout>}
        {meta.enabled && meta.current.length === 1 && !busy && (
          <>
            {targets.length === 0 ? (
              <p className="small muted">{t.noServer}</p>
            ) : (
              <>
                <div className="form-grid">
                  <Field label={t.server} hint={t.serverHint(current)}>
                    <SelectBox value={chosen} onValueChange={setServer}>
                      {targets.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name} · {s.region}
                        </option>
                      ))}
                    </SelectBox>
                  </Field>
                  <Field label={t.when} hint={when === "custom" ? t.customHint : undefined}>
                    <Segmented<When>
                      value={when}
                      onChange={setWhen}
                      options={(["now", "window", "custom"] as const).map((v) => ({ value: v, label: t[v] }))}
                    />
                  </Field>
                </div>
                {when === "custom" && (
                  <Input type="datetime-local" dir="ltr" value={at} onChange={(e) => setAt(e.target.value)} />
                )}
                <label className="row-wrap small">
                  <Checkbox checked={confirm} onCheckedChange={(on) => setConfirm(on === true)} />
                  <span>{t.confirmProduction}</span>
                </label>
                <div className="row-wrap">
                  <Button
                    variant="primary"
                    icon={<ArrowRightLeft />}
                    disabled={!ready}
                    loading={plan.isPending}
                    onClick={send}
                  >
                    {when === "now" ? t.plan : t.planWindow}
                  </Button>
                </div>
              </>
            )}
          </>
        )}
        <div className="stack" data-testid="move-history">
          <h3 className="small">{t.history}</h3>
          {moves.length === 0 && <p className="small muted">{t.none}</p>}
          {moves.slice(0, 3).map((move, i) => (
            <article key={move.id} className="stack">
              <div className="row-wrap">
                <bdi className="spacer">{t.from(name(move.source), name(move.target))}</bdi>
                <Tag tone={tone(move.state)}>{t.state[move.state]}</Tag>
                {move.state === "planned" && move.start_at && (
                  <span className="xsmall muted">{t.startsAt(ago(move.start_at))}</span>
                )}
                {move.state === "planned" && (
                  <Button
                    icon={<X />}
                    loading={act.isPending}
                    onClick={() =>
                      act.mutate(
                        { id: move.id, what: "cancel" },
                        {
                          onSuccess: () => toast("success", t.cancelled),
                          onError: (e) => toast("error", t.notDone, errorText(e)),
                        },
                      )
                    }
                  >
                    {t.cancel}
                  </Button>
                )}
                {move.state === "done" && i === 0 && (
                  <Button
                    icon={<Undo2 />}
                    loading={act.isPending}
                    onClick={() =>
                      act.mutate(
                        { id: move.id, what: "back" },
                        {
                          onSuccess: () => toast("success", t.backStarted),
                          onError: (e) => toast("error", t.notDone, errorText(e)),
                        },
                      )
                    }
                  >
                    {t.back}
                  </Button>
                )}
              </div>
              <ol className="stack">
                {move.steps.map((step) => (
                  <li key={step.instance} className="row-wrap small">
                    <bdi dir="ltr" className="mono spacer">
                      {step.instance}
                    </bdi>
                    <span className="xsmall muted">{t.stage[step.stage as "production"] ?? step.stage}</span>
                    <Tag tone={tone(step.state)}>{t.step[step.state]}</Tag>
                    {step.error && <span className="xsmall muted">{step.error}</span>}
                  </li>
                ))}
              </ol>
              {move.state === "needs_attention" && <Callout tone="warning">{t.needsAttention}</Callout>}
              {move.state === "rolled_back" && move.error && <Callout tone="info">{t.rolledBack(move.error)}</Callout>}
              {move.state === "running" && <p className="xsmall muted">{t.locked}</p>}
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}
