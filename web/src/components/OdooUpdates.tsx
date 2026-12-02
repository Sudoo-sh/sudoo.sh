/** Odoo updates (instances/odoo_updates.py): the instance's notice when a newer Odoo of its version is on this
 *  server, and the project's choice "Keep Odoo up to date automatically" (project settings, client portal). */
import { ArrowUpCircle } from "lucide-react";
import { Button, Callout } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { useT } from "@/i18n";
import words from "@/i18n/odoo-updates";
import { dateTime } from "@/lib/format";
import type { InstanceOdooUpdates, OdooAutoUpdateChoice, ProjectOdooUpdates, Stage } from "@/api/types";

const CHOICES: OdooAutoUpdateChoice[] = ["server", "on", "off"];
const STAGES: Stage[] = ["production", "staging", "development"];

/** The notice of an instance with a newer Odoo waiting: when the panel updates it by itself, the window it runs in
 *  (and Update now); otherwise the plain notice and Update Odoo. `canUpdate`: instances.operate. */
export function OdooUpdateNotice({
  version,
  updates,
  canUpdate,
  busy,
  onUpdate,
}: {
  version: string;
  updates: InstanceOdooUpdates | null | undefined;
  canUpdate: boolean;
  busy: boolean;
  onUpdate: () => void;
}) {
  const t = useT(words).notice;
  const automatic = Boolean(updates?.automatic);
  return (
    <Callout tone="info">
      {automatic ? (
        <>
          <b>{updates?.next_window ? t.automatic(dateTime(updates.next_window)) : t.noWindow}</b> {t.automaticText}
        </>
      ) : (
        <>
          <b>{t.newer(version)}</b> {t.manual}
          {updates?.reason === "undone_before" && <> {t.undoneBefore}</>}
        </>
      )}
      {canUpdate && (
        <div>
          <Button
            size="sm"
            variant={automatic ? "ghost" : undefined}
            icon={<ArrowUpCircle />}
            disabled={busy}
            onClick={onUpdate}
          >
            {automatic ? t.updateNow : t.update}
          </Button>
        </div>
      )}
    </Callout>
  );
}

/** The last Odoo update of the instance failed: whether the previous Odoo was put back. */
export function OdooUpdateFailure({
  failure,
  ago,
  onShowJob,
  showJob,
}: {
  failure: NonNullable<InstanceOdooUpdates["failure"]>;
  ago: (iso: string) => string;
  onShowJob: (id: string) => void;
  showJob: string;
}) {
  const t = useT(words).notice;
  return (
    <Callout tone={failure.rolled_back ? "warning" : "danger"}>
      <b>
        {failure.rolled_back ? t.failedUndone : t.failedNotUndone}
        {failure.failed_at ? ` ${ago(failure.failed_at)}` : ""}.
      </b>{" "}
      {failure.message}
      {failure.job && (
        <div>
          <Button size="sm" variant="ghost" onClick={() => onShowJob(failure.job!.split("/").pop()!)}>
            {showJob}
          </Button>
        </div>
      )}
    </Callout>
  );
}

/** "Keep Odoo up to date automatically" of a project, with what applies in each stage. `editable`: the caller may
 *  change it (projects.manage, or a client given the right); `readOnly`: the sentence shown when it may not. */
export function OdooUpdatesSetting({
  summary,
  editable,
  readOnly,
  busy,
  onChoose,
}: {
  summary: ProjectOdooUpdates;
  editable: boolean;
  readOnly: string;
  busy?: boolean;
  onChoose: (choice: OdooAutoUpdateChoice) => void;
}) {
  const t = useT(words).project;
  const decided =
    summary.server_mode === "off" ? t.serverOff : summary.server_mode === "automatic" ? t.serverAutomatic : null;
  const hint = summary.choice === "server" ? t.hint.server(summary.production_follows_server) : t.hint[summary.choice];
  return (
    <section className="card" data-testid="odoo-updates">
      <div className="card-head">
        <h2>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {decided && <Callout tone="info">{decided}</Callout>}
        <div className="settings-list card-flush">
          <div className="settings-row">
            <div>
              <div className="name">{t.label}</div>
              <div className="desc">{hint}</div>
              {!editable && <div className="desc">{readOnly}</div>}
            </div>
            <div className="row option-control">
              <SelectBox
                value={summary.choice}
                disabled={!editable || busy}
                aria-label={t.label}
                onValueChange={(value) => onChoose(value as OdooAutoUpdateChoice)}
              >
                {CHOICES.map((choice) => (
                  <option key={choice} value={choice}>
                    {t.choices[choice]}
                  </option>
                ))}
              </SelectBox>
            </div>
          </div>
          <div className="settings-row">
            <div>
              <div className="name">{t.applies}</div>
            </div>
            <div className="row-wrap small">
              {STAGES.map((stage) => (
                <span key={stage}>
                  {t.stages[stage]}: <b>{summary.applies[stage] ? t.yes : t.no}</b>
                </span>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
