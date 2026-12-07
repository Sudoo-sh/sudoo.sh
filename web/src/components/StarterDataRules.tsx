// Starter data rules of a project (its Settings tab: one per stage) and of a branch (its settings: its own rule, or
// its stage's), set by the project's leads (projects.manage), and the choice offered when an instance is created
// (components/BranchDialogs.tsx). web/v1/starter_data.py checks every rule and every choice again.

import { useQueryClient } from "@tanstack/react-query";
import { Sprout } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api, errorText } from "@/api/client";
import {
  catalogKeys,
  useStarterChoices,
  useStarterRules,
  useStarterTemplates,
  type StarterPolicy,
  type StarterRule,
  type StarterRules,
} from "@/api/products";
import type { ProjectBranch, ProjectDetail, Stage } from "@/api/types";
import { STAGE_LABEL } from "@/components/StageTag";
import { Callout, Field, Segmented, Skeleton } from "@/components/app/basics";
import { useToast } from "@/components/app/overlay";
import { SelectBox } from "@/components/app/select";
import { Checkbox } from "@/components/ui/checkbox";
import { useT } from "@/i18n";
import words from "@/i18n/products";

const STAGES: Stage[] = ["production", "staging", "development"];
const POLICIES: StarterPolicy[] = ["ask", "always", "lock"];
/** The value of "follow the stage / the panel" in the policy control. */
const FOLLOW = "follow";

function useSaveRule(projectId: string) {
  const client = useQueryClient();
  const toast = useToast();
  const t = useT(words).rules;
  return async (target: { stage: Stage } | { branch: string }, rule: StarterRule | null) => {
    try {
      const answer = await api.put<StarterRules>(`/projects/${encodeURIComponent(projectId)}/starter-data`, {
        ...target,
        rule: rule && { policy: rule.policy, template: rule.template, allowed: rule.allowed },
      });
      client.setQueryData(catalogKeys.rules(projectId), answer);
      void client.invalidateQueries({ queryKey: ["starter-data", "choices", projectId] });
      toast("success", t.saved);
    } catch (error) {
      toast("error", t.notSaved, errorText(error));
    }
  };
}

/** One rule: who picks (or a follow choice), the template offered first or locked, and the templates allowed. */
function RuleEditor({
  rule,
  follow,
  editable,
  onChange,
}: {
  rule: StarterRule | null;
  follow: string;
  editable: boolean;
  onChange: (rule: StarterRule | null) => void;
}) {
  const t = useT(words).rules;
  const { data } = useStarterTemplates();
  const usable = (data?.items ?? []).filter((template) => template.ok);
  const policy = rule?.policy ?? FOLLOW;
  const change = (values: Partial<StarterRule>) =>
    onChange({ policy: "ask", template: null, allowed: [], ...rule, ...values });
  return (
    <div className="stack-sm">
      <Segmented
        value={policy}
        onChange={(value) =>
          onChange(
            value === FOLLOW
              ? null
              : {
                  ...(rule ?? { template: null, allowed: [] }),
                  policy: value as StarterPolicy,
                  ...(value === "lock" && !rule?.template && usable[0] ? { template: usable[0].id } : {}),
                },
          )
        }
        options={[FOLLOW, ...POLICIES].map((value) => ({
          value,
          label: value === FOLLOW ? follow : t.policies[value]!,
          disabled: !editable || (value === "lock" && !usable.length),
        }))}
      />
      {rule && <p className="xsmall faint">{t.policyHints[rule.policy]}</p>}
      {rule && (
        <div className="grid-2">
          <Field label={rule.policy === "lock" ? t.lockedTemplate : t.template} hint={t.templateHint}>
            <SelectBox
              value={rule.template ?? ""}
              disabled={!editable}
              onValueChange={(template) => change({ template: template || null })}
            >
              {rule.policy !== "lock" && <option value="">{t.noTemplate}</option>}
              {usable.map((template) => (
                <option key={template.id} value={template.id}>
                  {template.name}
                </option>
              ))}
            </SelectBox>
          </Field>
          {rule.policy !== "lock" && (
            <Field label={t.allowed} hint={rule.allowed.length ? undefined : t.allTemplates}>
              <div className="row-wrap">
                {usable.map((template) => (
                  <label key={template.id} className="row">
                    <Checkbox
                      checked={rule.allowed.includes(template.id)}
                      disabled={!editable}
                      onCheckedChange={(value) =>
                        change({
                          allowed:
                            value === true
                              ? [...rule.allowed, template.id]
                              : rule.allowed.filter((id) => id !== template.id),
                        })
                      }
                    />
                    <bdi className="small">{template.name}</bdi>
                  </label>
                ))}
              </div>
            </Field>
          )}
        </div>
      )}
    </div>
  );
}

/** The project's rules, one per stage (the project's Settings tab). */
export function ProjectStarterData({ project }: { project: ProjectDetail }) {
  const t = useT(words).rules;
  const { data, isPending, error } = useStarterRules(project.id);
  const save = useSaveRule(project.id);
  if (error) return null;
  return (
    <section className="card" aria-labelledby="project-starter-data" data-tour="project-starter-data">
      <div className="card-head">
        <Sprout />
        <h2 id="project-starter-data" className="spacer">
          {t.title}
        </h2>
      </div>
      <div className="card-body stack">
        <p className="small muted">{t.text}</p>
        {isPending ? (
          <Skeleton height={120} />
        ) : (
          <>
            {!data.may_change && <Callout tone="info">{t.leadsOnly}</Callout>}
            {STAGES.map((stage) => (
              <StageRule key={stage} label={STAGE_LABEL[stage]}>
                <RuleEditor
                  rule={data.stages[stage]}
                  follow={t.follow}
                  editable={data.may_change}
                  onChange={(rule) => void save({ stage }, rule)}
                />
              </StageRule>
            ))}
          </>
        )}
      </div>
    </section>
  );
}

function StageRule({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="starter-rule">
      <h3 className="small">{label}</h3>
      {children}
    </div>
  );
}

/** The branch's own rule, or its stage's (the branch's settings). */
export function BranchStarterData({
  project,
  branch,
  editable,
}: {
  project: ProjectDetail;
  branch: ProjectBranch;
  editable: boolean;
}) {
  const t = useT(words).rules;
  const { data, isPending, error } = useStarterRules(project.id);
  const save = useSaveRule(project.id);
  if (error) return null;
  return (
    <section className="card" aria-labelledby="branch-starter-data" data-tour="branch-starter-data">
      <div className="card-head">
        <Sprout />
        <h2 id="branch-starter-data" className="spacer">
          {t.branchTitle}
        </h2>
      </div>
      <div className="card-body stack-sm">
        <p className="small muted">{t.branchText}</p>
        {isPending ? (
          <Skeleton height={60} />
        ) : (
          <RuleEditor
            rule={data.branches[branch.name] ?? null}
            follow={t.followStage}
            editable={editable && data.may_change}
            onChange={(rule) => void save({ branch: branch.name }, rule)}
          />
        )}
      </div>
    </section>
  );
}

/** The starter data choice of the new instance dialog: the field to show and what the request adds. A stage that
 *  copies production's data offers none. */
export function useStarterDataChoice(projectId: string, branch: string, enabled: boolean) {
  const t = useT(words).create;
  const { data } = useStarterChoices(projectId, branch, enabled);
  const [picked, setPicked] = useState<string | null>(null);
  if (!enabled || !data?.enabled) return { field: null as ReactNode, request: {}, decidesDemo: false, blocked: false };
  const fallback = data.template ?? (data.required ? (data.choices[0]?.id ?? "") : "");
  const value = picked ?? fallback;
  const locked = data.policy === "lock";
  const name = data.choices.find((c) => c.id === value)?.name ?? value;
  const field = (
    <Field label={t.label} hint={locked ? t.locked(name) : data.required ? t.required : t.hint}>
      <SelectBox value={value} disabled={locked} onValueChange={setPicked}>
        {!data.required && <option value="">{t.none}</option>}
        {data.choices.map((choice) => (
          <option key={choice.id} value={choice.id}>
            {choice.name}
          </option>
        ))}
      </SelectBox>
    </Field>
  );
  return {
    field,
    request: locked ? {} : { starter_data: value || null },
    decidesDemo: !!value,
    blocked: data.required && !value,
  };
}
