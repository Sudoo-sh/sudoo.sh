// The "Open Odoo" card of a project's and a branch's Settings tab (GET/PUT /projects/<id>/open-odoo and
// /projects/<id>/branches/<branch>/open-odoo, web/v1/open_odoo.py): the Odoo user Open Odoo signs in as, and what a
// production instance asks first. Each value says where it comes from (this level, the project or the server's
// setting), and a lock above it ("Required by the server setting") keeps the weaker choices out of reach.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { api, errorText } from "@/api/client";
import type { OpenConfirmation, OpenOdooChange, OpenOdooSettings, ProjectBranch, ProjectDetail } from "@/api/types";
import { Button, Callout, Skeleton, Switch } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { useT } from "@/i18n";
import words from "@/i18n/open-odoo";
import { ago } from "@/lib/format";
import { CONFIRMATIONS, permitted, sourceLine } from "@/lib/open-odoo";
import { pathParts } from "@/lib/path-part";

const INHERIT = "inherit";
const pathOf = (project: string, branch?: string) =>
  `/projects/${encodeURIComponent(project)}` + (branch ? `/branches/${pathParts(branch)}` : "") + "/open-odoo";
export const openOdooKey = (project: string, branch?: string) =>
  ["project", project, "open-odoo", branch ?? ""] as const;

export function ProjectOpenOdoo({ project }: { project: ProjectDetail }) {
  return <OpenOdooCard project={project.id} alone={!project.repository} />;
}

export function BranchOpenOdoo({ project, branch }: { project: ProjectDetail; branch: ProjectBranch }) {
  return <OpenOdooCard project={project.id} branch={branch.name} />;
}

/** `alone`: a project without a repository, so without branches. */
function OpenOdooCard({ project, branch, alone }: { project: string; branch?: string; alone?: boolean }) {
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const level = branch ? "branch" : "project";
  const key = openOdooKey(project, branch);
  const { data, isPending, error } = useQuery({
    queryKey: key,
    queryFn: () => api.get<OpenOdooSettings>(pathOf(project, branch)),
    staleTime: 30_000,
  });
  const [user, setUser] = useState("");
  const [confirmation, setConfirmation] = useState<string>(INHERIT);
  const [locked, setLocked] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!data) return;
    setUser(data.own.default_user ?? "");
    setConfirmation(data.own.production_confirmation ?? INHERIT);
    setLocked(Boolean(data.own.production_confirmation_locked));
  }, [data]);
  const save = useMutation({
    mutationFn: (body: OpenOdooChange) => api.put<OpenOdooSettings>(pathOf(project, branch), body),
    onSuccess: (answer) => {
      client.setQueryData(key, answer);
      // the branches below a project inherit from it: read theirs again
      if (!branch) void client.invalidateQueries({ queryKey: ["project", project, "open-odoo"] });
      setSaved(true);
      setTimeout(() => setSaved(false), 1600);
    },
    onError: (failure) => toast("error", t.notSaved, errorText(failure)),
  });
  if (isPending) return <Skeleton height={220} />;
  if (error || !data) return <Callout tone="danger">{errorText(error)}</Callout>;

  const label = (value: OpenConfirmation) => t.values[value] ?? value;
  const pc = data.production_confirmation;
  const floor = pc.floor;
  const canProduction = data.can_change && data.can_change_production;
  const body: OpenOdooChange = {};
  if (user.trim() !== (data.own.default_user ?? "")) body.default_user = user.trim() || null;
  if (canProduction && confirmation !== (data.own.production_confirmation ?? INHERIT))
    body.production_confirmation = confirmation === INHERIT ? null : (confirmation as OpenConfirmation);
  if (canProduction && !branch && locked !== Boolean(data.own.production_confirmation_locked))
    body.production_confirmation_locked = locked;
  const changed = Object.keys(body).length > 0;
  const userSource = t.sources[sourceLine(data.default_user.source, level, null)];
  const confirmationSource = t.sources[sourceLine(pc.source, level, pc.locked_by)];

  return (
    <section className="card bo" aria-labelledby={`${id}-title`}>
      <div className="card-head">
        <h2 id={`${id}-title`}>{t.title}</h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{branch ? t.branchText : alone ? t.aloneText : t.projectText}</p>
        {!data.can_change && <Callout tone="info">{t.readOnly}</Callout>}

        <div className="bo-field">
          <div className="bo-field-head">
            <h4>
              <label htmlFor={`${id}-user`}>{t.defaultUser}</label>
            </h4>
            <span className="bo-origin" data-origin={data.default_user.source === level ? level : undefined}>
              {userSource}
            </span>
          </div>
          <Input
            id={`${id}-user`}
            dir="ltr"
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            value={user}
            placeholder={t.inheritPlaceholder(data.inherited.default_user.value)}
            disabled={!data.can_change}
            onChange={(e) => setUser(e.target.value)}
            aria-describedby={`${id}-user-hint`}
          />
          <p id={`${id}-user-hint`} className="xsmall faint">
            {t.defaultUserHint}
          </p>
        </div>

        <div className="bo-field">
          <div className="bo-field-head">
            <h4 id={`${id}-pc`}>{t.production}</h4>
            <span className="bo-origin" data-origin={pc.source === level ? level : undefined}>
              {pc.locked_by && pc.source === pc.locked_by && <Lock size={12} aria-hidden="true" />} {confirmationSource}
            </span>
          </div>
          <p className="xsmall faint">{t.productionHint}</p>
          {data.server.confirm_non_production && <p className="xsmall faint">{t.nonProductionAsks}</p>}
          <RadioGroup
            className="bo-choices"
            value={confirmation}
            onValueChange={setConfirmation}
            disabled={!canProduction}
            aria-labelledby={`${id}-pc`}
          >
            {[INHERIT, ...CONFIRMATIONS].map((value) => {
              const weaker = value !== INHERIT && !permitted(value as OpenConfirmation, floor);
              return (
                <div
                  key={value}
                  className="bo-choice"
                  data-checked={value === confirmation || undefined}
                  data-disabled={!canProduction || weaker || undefined}
                >
                  <label className="bo-choice-row" htmlFor={`${id}-${value}`}>
                    <RadioGroupItem id={`${id}-${value}`} value={value} disabled={weaker} />
                    <span className="bo-choice-text">
                      <span className="bo-choice-label">
                        {value === INHERIT
                          ? t.inherit(label(data.inherited.production_confirmation.value))
                          : label(value as OpenConfirmation)}
                      </span>
                      <span className="bo-choice-hint">
                        {weaker ? t.weaker : value === INHERIT ? null : t.valueHints[value]}
                      </span>
                    </span>
                  </label>
                </div>
              );
            })}
          </RadioGroup>
          {floor && pc.locked_by && pc.locked_by !== level && (
            <p className="xsmall faint row" style={{ gap: 6 }}>
              <Lock size={12} aria-hidden="true" />
              {t.atLeast(label(floor), pc.locked_by === "server" ? "server" : "project")}
            </p>
          )}
          {pc.ignored.includes(level) && <Callout tone="warning">{t.ignored}</Callout>}
          {data.can_change && !data.can_change_production && <p className="xsmall faint">{t.productionReadOnly}</p>}
        </div>

        {/* the lock holds branches: without any it is shown only when it is on, so it can be taken off */}
        {!branch && (!alone || data.own.production_confirmation_locked) && (
          <Switch
            checked={locked}
            disabled={!canProduction}
            onChange={setLocked}
            label={t.lockBranches}
            hint={t.lockBranchesHint}
          />
        )}

        <div className="row-wrap" style={{ gap: 12 }}>
          {data.changed_by && data.changed_at && (
            <span className="xsmall faint">{t.changed(data.changed_by, ago(data.changed_at))}</span>
          )}
          <span className="spacer" />
          <span className="bo-saved" data-shown={saved || undefined} aria-live="polite">
            {saved ? t.saved : ""}
          </span>
          <Button
            variant="primary"
            disabled={!data.can_change || !changed}
            loading={save.isPending}
            onClick={() => save.mutate(body)}
          >
            {t.save}
          </Button>
        </div>
      </div>
    </section>
  );
}
