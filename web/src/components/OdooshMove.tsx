// The guided move from Odoo.sh (GET/POST /projects/<id>/odoosh-move, web/v1/odoosh_move.py, projects/odoosh_move.py):
// one step per branch, development first and production last. The person downloads one backup file per branch from
// their own Odoo.sh (the steps are on the card, in English and Arabic) and uploads it here; the import is the panel's
// own import. Nothing here talks to Odoo.sh. A card of the project's Settings tab.

import { useQuery } from "@tanstack/react-query";
import { CircleCheck, DatabaseBackup, DownloadCloud, FileUp, Play, RefreshCw, SkipForward, X } from "lucide-react";
import { useRef, useState } from "react";
import { api, call, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { OdooshMove as Move, OdooshMoveMeta, OdooshStep, ProjectDetail } from "@/api/types";
import { canPull, useSshView } from "@/components/OdooshSsh";
import { useCan } from "@/components/Shell";
import { Button, Callout, Field, Progress, Skeleton, Switch, Tag } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/odoosh-move";
import sshWords from "@/i18n/odoosh-ssh";
import { bytes } from "@/lib/format";
import { pathPart, pathParts } from "@/lib/path-part";
import { ACCEPTED_DUMP, uploadDump } from "@/lib/uploadDump";

const DOCS = "https://www.odoo.com/documentation/20.0/administration/odoo_sh/getting_started/branches.html";
const base = (id: string) => `/projects/${encodeURIComponent(id)}/odoosh-move`;
const listKey = (id: string) => ["project", id, "odoosh-move"] as const;
const tone = (state: string) =>
  state === "healthy" || state === "done"
    ? "positive"
    : state === "failed" || state === "needs_attention"
      ? "negative"
      : state === "importing" || state === "imported"
        ? "accent"
        : undefined;
const active = (m: Move) => m.state === "planned" || m.state === "running";

export function OdooshMove({ project }: { project: ProjectDetail }) {
  const t = useT(words);
  const can = useCan();
  const toast = useToast();
  const list = useQuery({
    queryKey: listKey(project.id),
    queryFn: () => call<Move[]>("GET", base(project.id)),
    retry: false,
  });
  const current = list.data?.data.find(active);
  const detail = useQuery({
    queryKey: [...listKey(project.id), current?.id],
    queryFn: () => api.get<Move>(`${base(project.id)}/${pathPart(current?.id ?? "")}`),
    enabled: !!current,
    initialData: current,
    refetchInterval: (q) =>
      q.state.data?.steps.some((s) => s.state === "importing" || s.state === "pulling") ? 5000 : false,
  });
  const refresh = [listKey(project.id), keys.project(project.id), keys.instances];
  const plan = useCall(() => api.post<Move>(base(project.id)), refresh);
  if (!can("instances.restore")) return null;
  if (list.isPending) {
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
  if (list.error) return null;
  const meta = list.data.meta as unknown as OdooshMoveMeta;
  const move = current ? (detail.data ?? current) : undefined;
  const past = list.data.data.filter((m) => !active(m)).slice(0, 3);
  return (
    <section className="card odoosh-move" data-testid="odoosh-move">
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        <Callout tone="info">{t.ownLogin}</Callout>
        <DownloadSteps />
        {!move && (
          <div className="row-wrap">
            <Button
              variant="primary"
              icon={<Play />}
              loading={plan.isPending}
              onClick={() =>
                plan.mutate(undefined, {
                  onSuccess: () => toast("success", t.started),
                  onError: (e) => toast("error", t.notStarted, errorText(e)),
                })
              }
            >
              {t.start}
            </Button>
          </div>
        )}
        {move && <ActiveMove project={project} move={move} checklist={meta.checklist} refresh={refresh} />}
        <div className="stack" data-testid="odoosh-history">
          <h3 className="small">{t.history}</h3>
          {past.length === 0 && <p className="small muted">{t.none}</p>}
          {past.map((m) => (
            <div key={m.id} className="row-wrap small">
              <Tag tone={tone(m.state)}>{t.overState[m.state as "done"] ?? m.state}</Tag>
              <span className="xsmall muted">{m.steps.map((s) => s.branch).join(", ")}</span>
            </div>
          ))}
        </div>
        <BackToOdoosh />
      </div>
    </section>
  );
}

/** The on-screen steps for taking a backup from here back to the person's own Odoo.sh. Shown in the move card and on
 *  a project's Backups tab. Facts only: the code stays in the person's GitHub, backups are Odoo-format zips. */
export function BackToOdoosh() {
  const t = useT(words);
  return (
    <section className="stack-xs" data-testid="odoosh-back">
      <h3 className="small">
        <b>{t.backTitle}</b>
      </h3>
      <p className="small muted">{t.backText}</p>
      <ol className="stack small">
        {t.backSteps.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
      <p className="xsmall faint">
        {t.backSource}{" "}
        <a href={DOCS} target="_blank" rel="noreferrer noopener">
          {t.backLink}
        </a>
      </p>
      <p className="xsmall faint">{t.backLogin}</p>
    </section>
  );
}

/** The on-screen steps for getting one backup file out of the person's own Odoo.sh. */
function DownloadSteps() {
  const t = useT(words);
  return (
    <details className="stack-xs" data-testid="odoosh-steps">
      <summary className="small">
        <b>{t.stepsTitle}</b>
      </summary>
      <ol className="stack small">
        {t.steps.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ol>
      <p className="xsmall faint">
        {t.stepsSource}{" "}
        <a href={DOCS} target="_blank" rel="noreferrer noopener">
          {t.stepsLink}
        </a>
      </p>
    </details>
  );
}

function ActiveMove({
  project,
  move,
  checklist,
  refresh,
}: {
  project: ProjectDetail;
  move: Move;
  checklist: string[];
  refresh: readonly (readonly unknown[])[];
}) {
  const t = useT(words);
  const toast = useToast();
  const url = `${base(project.id)}/${pathPart(move.id)}`;
  const post = useCall(
    (args: { what: string; body?: unknown }) => api.post<Move>(`${url}/${pathParts(args.what)}`, args.body),
    [...refresh, [...listKey(project.id), move.id]],
  );
  const run = (what: string, body: unknown, ok?: string) =>
    post.mutate(
      { what, body },
      {
        onSuccess: () => ok && toast("success", ok),
        onError: (e) => toast("error", t.notDone, errorText(e)),
      },
    );
  const steps = move.steps;
  const finished = steps.every((s) => s.state === "healthy" || s.state === "skipped");
  const ticked = checklist.every((k) => move.checklist[k]);
  const importing = steps.some((s) => s.state === "importing");
  return (
    <div className="stack">
      {move.edition === "enterprise" && (
        <div className="stack-xs" data-testid="odoosh-enterprise">
          <h3 className="small">{t.enterprise}</h3>
          <p className="small muted">{t.enterpriseText}</p>
          <div className="row-wrap">
            <Button size="sm" loading={post.isPending} onClick={() => run("enterprise-check", {})}>
              {t.enterpriseCheck}
            </Button>
            {move.enterprise === null && <span className="xsmall muted">{t.enterpriseNone}</span>}
            {move.enterprise?.ok && <Tag tone="positive">{t.enterpriseOk}</Tag>}
          </div>
          {move.enterprise && !move.enterprise.ok && <Callout tone="warning">{move.enterprise.message}</Callout>}
        </div>
      )}
      <ol className="stack">
        {steps.map((step) => (
          <StepRow key={step.branch} move={move} step={step} run={run} busy={post.isPending} />
        ))}
      </ol>
      <p className="xsmall muted">{t.productionLast}</p>
      <div className="stack-xs" data-testid="odoosh-checklist">
        <h3 className="small">{t.checklistTitle}</h3>
        <p className="xsmall muted">{t.checklistText}</p>
        {checklist.map((item) => (
          <label key={item} className="row-wrap small">
            <Checkbox
              checked={!!move.checklist[item]}
              onCheckedChange={(on) => run("checklist", { item, done: on === true })}
            />
            <span>{t.checklist[item as "users"] ?? item}</span>
          </label>
        ))}
      </div>
      <div className="row-wrap">
        <Button
          variant="primary"
          icon={<CircleCheck />}
          disabled={!finished || !ticked}
          loading={post.isPending}
          onClick={() => run("finish", {}, t.finished)}
        >
          {t.finish}
        </Button>
        <Button icon={<X />} disabled={importing} onClick={() => run("cancel", {}, t.cancelled)}>
          {t.cancel}
        </Button>
        <span className="xsmall faint">{t.cancelNote}</span>
      </div>
    </div>
  );
}

function StepRow({
  move,
  step,
  run,
  busy,
}: {
  move: Move;
  step: OdooshStep;
  run: (what: string, body: unknown, ok?: string) => void;
  busy: boolean;
}) {
  const t = useT(words);
  const ssh = useT(sshWords);
  const view = useSshView(move.project);
  const production = step.stage === "production";
  const [neutralize, setNeutralize] = useState(!production);
  const [typed, setTyped] = useState("");
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const running = useRef<AbortController | null>(null);
  const stepBody = (action: string, more: object = {}) => ({ branch: step.branch, action, ...more });

  const choose = async (file: File | undefined) => {
    setError(null);
    if (!file || !step.instance) return;
    if (!ACCEPTED_DUMP.test(file.name)) {
      setError(t.fileHint);
      return;
    }
    const controller = new AbortController();
    running.current = controller;
    setProgress({ done: 0, total: file.size });
    try {
      const upload = await uploadDump(step.instance, file, {
        signal: controller.signal,
        onProgress: (done, total) => setProgress({ done, total }),
        onResume: (received) => setNote(t.resumed(bytes(received))),
        onRetry: (on) => setNote(on ? t.retrying : null),
      });
      setNote(t.checking);
      run("step", stepBody("file", { upload: upload.id }));
    } catch (problem) {
      if (!controller.signal.aborted) setError(errorText(problem));
    } finally {
      running.current = null;
      setProgress(null);
      setNote(null);
      if (picker.current) picker.current.value = "";
    }
  };

  const uploadable = ["waiting", "file_ready", "failed"].includes(step.state);
  const pullable = uploadable && canPull(view, step.branch);
  const importable = step.state === "file_ready" || (step.state === "failed" && step.file !== null);
  const needsConfirm = production && !move.confirm_production;
  const percent = progress && progress.total ? Math.round((100 * progress.done) / progress.total) : 0;
  return (
    <li className="stack-xs" data-testid={`odoosh-step-${step.branch}`}>
      <div className="row-wrap">
        <bdi dir="ltr" className="mono spacer">
          {step.branch}
        </bdi>
        <span className="xsmall muted">{t.stages[step.stage]}</span>
        <Tag tone={tone(step.state)}>{t.state[step.state]}</Tag>
      </div>
      {step.state === "waiting" || step.state === "file_ready" ? (
        <div className="row-wrap xsmall">
          {(["development", "staging", "production"] as const)
            .filter((s) => s !== step.stage)
            .map((stage) => (
              <Button
                key={stage}
                size="sm"
                variant="ghost"
                disabled={busy}
                onClick={() => run("step", stepBody("stage", { stage }))}
              >
                {t.stage}: {t.stages[stage]}
              </Button>
            ))}
          <span className="faint">{t.stageNote}</span>
        </div>
      ) : null}
      {step.file && (
        <p className="small mono" dir="ltr">
          {t.fileReady(step.file.name, step.file.version ?? t.noVersion)} · {bytes(step.file.size)}
        </p>
      )}
      {step.error && <Callout tone="danger">{step.error}</Callout>}
      {step.state === "failed" && <p className="xsmall muted">{t.failedTry}</p>}
      {step.state === "importing" && <p className="small muted">{t.importing}</p>}
      {step.state === "pulling" && (
        <p className="small muted" aria-live="polite">
          {ssh.pulling}
        </p>
      )}
      {step.health.length > 0 && (
        <ul className="stack-xs xsmall">
          {step.health.map((h) => (
            <li key={h.check}>
              <Tag tone={h.ok ? "positive" : "negative"}>{t.health[h.check as "database"] ?? h.check}</Tag>
            </li>
          ))}
        </ul>
      )}
      {uploadable && (
        <div className="row-wrap">
          <input
            ref={picker}
            type="file"
            hidden
            accept=".zip,.dump,.sql,.gz"
            onChange={(e) => void choose(e.target.files?.[0])}
          />
          <Button
            size="sm"
            icon={<FileUp />}
            disabled={progress !== null || !step.instance}
            onClick={() => picker.current?.click()}
          >
            {t.chooseFile}
          </Button>
          {pullable && (
            <Button
              size="sm"
              icon={<DownloadCloud />}
              disabled={progress !== null || busy}
              onClick={() => run("step", stepBody("pull"))}
            >
              {ssh.pull}
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            icon={<SkipForward />}
            disabled={progress !== null}
            onClick={() => run("step", stepBody("skip"))}
          >
            {t.skip}
          </Button>
          <span className="xsmall faint">{t.fileHint}</span>
        </div>
      )}
      {progress && (
        <div className="stack-xs" aria-live="polite">
          <Progress value={percent} />
          <span className="xsmall muted">{t.uploading(bytes(progress.done), bytes(progress.total))}</span>
        </div>
      )}
      {note && (
        <p className="xsmall muted" aria-live="polite">
          {note}
        </p>
      )}
      {error && <Callout tone="danger">{error}</Callout>}
      {importable && (
        <div className="stack-xs">
          {production && (
            <Callout tone="danger">
              <b>{t.productionWarning}</b>
            </Callout>
          )}
          <Switch
            checked={neutralize}
            onChange={setNeutralize}
            label={
              <span>
                {t.neutralize} <span className="xsmall faint">{t.neutralizeText}</span>
              </span>
            }
          />
          {production && !neutralize && <Callout tone="warning">{t.notNeutralized}</Callout>}
          {needsConfirm && (
            <div className="row-wrap">
              <Field label={t.productionType}>
                <Input dir="ltr" value={typed} onChange={(e) => setTyped(e.target.value)} />
              </Field>
              <Button
                disabled={typed !== "production"}
                onClick={() => run("confirm-production", { confirm_stage: typed }, t.productionConfirmed)}
              >
                {t.productionConfirm}
              </Button>
            </div>
          )}
          <div className="row-wrap">
            <Button
              variant={production ? "danger" : "primary"}
              icon={<DatabaseBackup />}
              disabled={needsConfirm}
              loading={busy}
              onClick={() => run("step", stepBody("import", { neutralize }), t.importStarted)}
            >
              {t.import}
            </Button>
          </div>
        </div>
      )}
      {(step.state === "needs_attention" || step.state === "healthy") && (
        <div className="row-wrap">
          <Button size="sm" icon={<RefreshCw />} loading={busy} onClick={() => run("step", stepBody("recheck"))}>
            {t.recheck}
          </Button>
        </div>
      )}
    </li>
  );
}
