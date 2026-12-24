// The parts of the New instance page (pages/NewInstance.tsx) that are the same whatever the instance runs.

import { Boxes, Package } from "lucide-react";
import { useCapacity } from "@/api/queries";
import type { FrameworkInfo, Project, Stage } from "@/api/types";
import { STAGE_ICON, STAGES } from "@/components/StageTag";
import { Button, Callout, Field, Tag } from "@/components/app/basics";
import { LearnMore } from "@/components/app/effects";
import { SelectBox } from "@/components/app/select";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/new-instance";
import { bytes } from "@/lib/format";
import { radioGroupKeys } from "@/lib/radio-group";

const LIFETIMES = [7, 14, 30, 60, 90];

/** Says that what the instance will run is an early version. */
export function BetaNote({ of }: { of: { name: string; beta?: boolean } }) {
  const t = useT(words);
  if (!of.beta) return null;
  return (
    <Callout>
      <b>{t.betaTitle}.</b> {t.betaText(of.name)}
    </Callout>
  );
}

/** What the instance runs: Odoo or one of the other frameworks this panel offers. */
export function RunsChoice({
  odoo,
  others,
  runs,
  onChange,
}: {
  /** whether new instances can be made with Odoo */
  odoo: boolean;
  others: FrameworkInfo[];
  runs: string;
  onChange: (id: string) => void;
}) {
  const t = useT(words);
  const choices = [
    ...(odoo ? [{ id: "odoo", name: "Odoo", text: t.runsOdoo, beta: false }] : []),
    ...others.map((f) => ({ id: f.id, name: f.name, text: t.runsApps(f.runs_on ?? f.name), beta: !!f.beta })),
  ];
  const chosen = choices.find((choice) => choice.id === runs);
  return (
    <section className="card">
      <div className="card-head">
        <Boxes />
        <h2>{t.runs}</h2>
      </div>
      <div className="card-body stack">
        <div className="grid-2" role="radiogroup" aria-label={t.runs} onKeyDown={radioGroupKeys}>
          {choices.map((choice) => (
            <button
              key={choice.id}
              type="button"
              className="choice"
              role="radio"
              aria-checked={runs === choice.id}
              tabIndex={runs === choice.id ? 0 : -1}
              onClick={() => onChange(choice.id)}
            >
              <Package />
              <span>
                <span className="t">
                  {choice.name} {choice.beta && <Tag tone="accent">{t.beta}</Tag>}
                </span>
                <br />
                <span className="d">{choice.text}</span>
              </span>
            </button>
          ))}
        </div>
        {chosen && <BetaNote of={chosen} />}
      </div>
    </section>
  );
}

/** Why this server cannot make an instance of `framework` now, before anyone fills in the form for nothing. */
export function CannotNow({ framework, onRetry }: { framework: FrameworkInfo; onRetry: () => void }) {
  const t = useT(words);
  if (!framework.problem) return null;
  const { code, detail, needed_bytes: needed, free_bytes: free } = framework.problem;
  return (
    <Callout tone="danger">
      <b>{t.cannotNow(framework.name)}</b> {t.serverProblem[code]?.(bytes(needed), bytes(free)) ?? detail}{" "}
      <Button size="sm" onClick={onRetry}>
        {t.tryAgain}
      </Button>
    </Callout>
  );
}

export function StageChoice({
  stage,
  onChange,
  only,
}: {
  stage: Stage;
  onChange: (stage: Stage) => void;
  /** the stages offered; every one without it */
  only?: readonly Stage[];
}) {
  const t = useT(words);
  return (
    <div className={only ? "grid-2" : "grid-3"} role="radiogroup" aria-label={t.stage} onKeyDown={radioGroupKeys}>
      {STAGES.filter((st) => !only || only.includes(st.value)).map((st) => {
        const Icon = STAGE_ICON[st.value];
        return (
          <button
            key={st.value}
            type="button"
            className="choice"
            role="radio"
            aria-checked={stage === st.value}
            tabIndex={stage === st.value ? 0 : -1}
            onClick={() => onChange(st.value)}
          >
            <Icon />
            <span>
              <span className="t">{st.label}</span>
              <br />
              <span className="d">{st.text}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** An instance without a repository lives in a project too: one that exists, or a new one made with the instance. */
export function ProjectChoice({
  projects,
  existingOnly,
  chosen,
  onChoose,
  newName,
  onNewName,
}: {
  projects: Project[];
  /** no new project can be made */
  existingOnly?: boolean;
  chosen: string;
  onChoose: (id: string) => void;
  newName: string;
  onNewName: (name: string) => void;
}) {
  const t = useT(words);
  return (
    <>
      <Field className="full" label={t.project} hint={t.projectHint}>
        <SelectBox value={chosen} onValueChange={(value) => onChoose(value)}>
          {!existingOnly && <option value="">{t.projectNew}</option>}
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </SelectBox>
      </Field>
      {!chosen && (
        <Field className="full" label={t.projectNewName}>
          <Input
            clearable
            placeholder={t.projectNewPlaceholder}
            value={newName}
            onChange={(e) => onNewName(e.target.value)}
            maxLength={80}
          />
        </Field>
      )}
    </>
  );
}

export function LifetimeField({ days, onChange }: { days: number; onChange: (days: number) => void }) {
  const t = useT(words);
  return (
    <Field label={t.lifetime} hint={t.lifetimeHint}>
      <SelectBox value={days} onValueChange={(value) => onChange(Number(value))}>
        {[...new Set([...LIFETIMES, days])]
          .filter((d) => d > 0)
          .sort((a, b) => a - b)
          .map((d) => (
            <option key={d} value={d}>
              {t.days(d)}
            </option>
          ))}
        <option value={0}>{t.keep}</option>
      </SelectBox>
    </Field>
  );
}

/** Before one more instance starts: says when the server already runs as many as it takes comfortably (never
 * blocks, unless MAX_RUNNING_INSTANCES is set and reached). Shown on New instance and before Start. */
export function CapacityNote() {
  const capacity = useCapacity();
  const t = useT(words).capacity;
  if (!capacity) return null;
  if (capacity.blocked) return <Callout tone="danger">{t.blocked(capacity.hard_limit ?? 0, capacity.running)}</Callout>;
  if (!capacity.warning || !capacity.message) return null;
  return (
    <Callout tone="warning">
      {capacity.message}{" "}
      <LearnMore to="/help/docs/ADMIN_GUIDE.md#how-many-instances-can-my-server-run">{t.why}</LearnMore>
    </Callout>
  );
}
