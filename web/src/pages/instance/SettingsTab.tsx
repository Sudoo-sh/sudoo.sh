// The Settings tab of an instance's page (pages/Instance.tsx): automatic updates, upgrades, pausing, lifetime and
// the other per-instance switches.

import { useState } from "react";
import { call, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import { type Instance, type Stage } from "@/api/types";
import { ResourcesCard, RightSizeNote } from "@/components/ResourcesCard";
import { AccessRulesCard } from "@/components/AccessRules";
import { ProductionMailCard } from "@/components/ProductionMail";
import { Button, Callout, Switch } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { SettingRow } from "@/components/app/setting-row";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import refusalWords from "@/i18n/refusals";
import { count } from "@/lib/format";
import { pathPart } from "@/lib/path-part";

import { useCanIn } from "./permissions";

/** The apps whose pushes may update the instance; none while the panel does not offer that (instances/app_updates.py). */
export const followable = (instance: Pick<Instance, "apps" | "settings">) =>
  instance.settings.auto_update_possible ? (instance.apps ?? []).filter((app) => app.can_follow) : [];

export function SettingsTab({ instance, plain }: { instance: Instance; plain: boolean }) {
  const toast = useToast();
  const can = useCanIn(instance);
  const t = useT(words).settings;
  const c = useT(common);
  const refusals = useT(refusalWords);
  const stageLabel = (stage: Stage) => c.stages[stage]?.label ?? stage;
  const save = useCall(
    (body: Record<string, unknown>) => call<Instance>("PATCH", `/instances/${pathPart(instance.name)}`, body),
    [keys.instance(instance.name), keys.instances, keys.resources(instance.name)],
  );
  const set = (body: Record<string, unknown>) =>
    save.mutate(body, {
      // an extended instance that was stopped at the end of its lifetime may have to stay stopped: say why (shown
      // longer, as an error toast is)
      onSuccess: (answer) =>
        typeof answer?.meta?.restart === "string"
          ? toast("error", t.saved, answer.meta.restart)
          : toast("success", t.saved),
      onError: (e) => toast("error", t.notSaved, errorText(e)),
    });
  const s = instance.settings;
  const production = instance.stage === "production";
  const [leaving, setLeaving] = useState<Stage | null>(null);
  const changeStage = (stage: Stage) => {
    if (production && stage !== "production")
      setLeaving(stage); // leaving production is asked first
    else set({ stage });
  };
  const mayMove = can("projects.manage"); // as moving its branch
  // a lifetime that ends sooner deletes the instance sooner: only roles that may delete instances choose one
  const mayShorten = can("instances.delete");
  const sooner = (days: number) => days > 0 && (s.delete_after_days === 0 || days < s.delete_after_days);
  const apps = followable(instance);
  const rows: [keyof typeof s, string, string][] = [
    ...(apps.length ? ([["auto_update", t.autoUpdate, t.autoUpdateApps]] as [keyof typeof s, string, string][]) : []),
    // plain Odoo has no code to update: only what applies to it; an instance of apps has its own row above
    ...(plain || !instance.odoo
      ? []
      : ([
          ["auto_update", t.autoUpdate, t.autoUpdateText],
          ["auto_upgrade", t.autoUpgrade, t.autoUpgradeText],
        ] as [keyof typeof s, string, string][])),
    ...(production ? [] : ([["auto_pause", t.autoPause, t.autoPauseText]] as [keyof typeof s, string, string][])),
  ];
  return (
    <div className="stack">
      <div className="card">
        <SettingRow
          name={t.stage}
          description={
            <>
              {plain && instance.stage === "development" ? t.developmentAlone : c.stages[instance.stage]?.text}
              {!mayMove && ` ${refusals.stage_not_allowed}`}
            </>
          }
        >
          <SelectBox
            value={instance.stage}
            disabled={save.isPending || !mayMove}
            onValueChange={(value) => changeStage(value as Stage)}
          >
            {(["production", "staging", "development"] as Stage[]).map((st) => (
              <option key={st} value={st}>
                {stageLabel(st)}
              </option>
            ))}
          </SelectBox>
        </SettingRow>
        {rows.map(([key, title, text]) => (
          <SettingRow key={key} name={title} description={text}>
            <div style={{ justifySelf: "end" }}>
              <Switch checked={s[key] as boolean} onChange={(v) => set({ [key]: v })} />
            </div>
          </SettingRow>
        ))}
        {s.auto_update &&
          apps.map((app) => (
            <SettingRow key={app.name} name={t.followApp(app.name)} description={t.followAppText(app.ref)}>
              <div style={{ justifySelf: "end" }}>
                <Switch checked={!!app.followed} onChange={(v) => set({ follow: { [app.name]: v } })} />
              </div>
            </SettingRow>
          ))}
        {production ? (
          <SettingRow name={t.lifetime} description={t.productionLifetime}>
            <span className="small muted" style={{ justifySelf: "end" }}>
              {t.kept}
            </span>
          </SettingRow>
        ) : (
          <SettingRow
            name={t.lifetime}
            description={
              <>
                {t.lifetimeText}
                {!mayShorten && t.longerOnly}
              </>
            }
          >
            <SelectBox value={s.delete_after_days} onValueChange={(value) => set({ delete_after_days: Number(value) })}>
              {[...new Set([7, 14, 30, 60, 90, 180, s.delete_after_days])]
                .filter((d) => d > 0)
                .sort((a, b) => a - b)
                .map((d) => (
                  <option key={d} value={d} disabled={!mayShorten && sooner(d)}>
                    {count(d, "day")}
                  </option>
                ))}
              <option value={0}>{t.keepByHand}</option>
            </SelectBox>
          </SettingRow>
        )}
        {leaving && (
          <Modal
            title={t.moveTitle(instance.name, stageLabel(leaving))}
            description={t.leavesProduction}
            onClose={() => setLeaving(null)}
            footer={
              <>
                <Button onClick={() => setLeaving(null)}>{c.common.cancel}</Button>
                <Button
                  variant="danger"
                  loading={save.isPending}
                  onClick={() =>
                    save.mutate(
                      { stage: leaving, confirm_production: true },
                      {
                        onSuccess: () => {
                          toast("success", t.moved(stageLabel(leaving)));
                          setLeaving(null);
                        },
                        onError: (e) => toast("error", t.notMoved, errorText(e)),
                      },
                    )
                  }
                >
                  {t.leave}
                </Button>
              </>
            }
          >
            <Callout tone="warning">{t.leaveText}</Callout>
          </Modal>
        )}
      </div>
      {!instance.odoo && <RightSizeNote name={instance.name} />}
      {instance.odoo && (
        <>
          <AccessRulesCard instance={instance} />
          <ProductionMailCard instance={instance} />
          <ResourcesCard instance={instance} />
        </>
      )}
    </div>
  );
}
