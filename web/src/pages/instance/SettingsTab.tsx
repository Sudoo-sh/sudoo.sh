// The Settings tab of an instance's page (pages/Instance.tsx): automatic updates, upgrades, pausing, lifetime and
// the other per-instance switches.

import { useState } from "react";
import { call, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import { type Instance, type Stage } from "@/api/types";
import { ResourcesCard } from "@/components/ResourcesCard";
import { AccessRulesCard } from "@/components/AccessRules";
import { ProductionMailCard } from "@/components/ProductionMail";
import { Button, Callout, Switch } from "@/components/app/basics";
import { SelectBox } from "@/components/app/select";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { count } from "@/lib/format";

import { useCanIn } from "./permissions";

export function SettingsTab({ instance, plain }: { instance: Instance; plain: boolean }) {
  const toast = useToast();
  const can = useCanIn(instance);
  const t = useT(words).settings;
  const c = useT(common);
  const stageLabel = (stage: Stage) => c.stages[stage]?.label ?? stage;
  const save = useCall(
    (body: Record<string, unknown>) => call<Instance>("PATCH", `/instances/${instance.name}`, body),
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
  // a lifetime that ends sooner deletes the instance sooner: only roles that may delete instances choose one
  const mayShorten = can("instances.delete");
  const sooner = (days: number) => days > 0 && (s.delete_after_days === 0 || days < s.delete_after_days);
  const rows: [keyof typeof s, string, string][] = [
    // plain Odoo has no code to update: only what applies to it
    ...(plain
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
        <div className="settings-row">
          <div>
            <div className="name">{t.stage}</div>
            <div className="desc">{c.stages[instance.stage]?.text}</div>
          </div>
          <SelectBox
            aria-label={t.stage}
            value={instance.stage}
            disabled={save.isPending}
            onValueChange={(value) => changeStage(value as Stage)}
          >
            {(["production", "staging", "development"] as Stage[]).map((st) => (
              <option key={st} value={st}>
                {stageLabel(st)}
              </option>
            ))}
          </SelectBox>
        </div>
        {rows.map(([key, title, text]) => (
          <div className="settings-row" key={key}>
            <div>
              <div className="name">{title}</div>
              <div className="desc">{text}</div>
            </div>
            <div style={{ justifySelf: "end" }}>
              <Switch checked={s[key] as boolean} onChange={(v) => set({ [key]: v })} />
            </div>
          </div>
        ))}
        {production ? (
          <div className="settings-row">
            <div>
              <div className="name">{t.lifetime}</div>
              <div className="desc">{t.productionLifetime}</div>
            </div>
            <span className="small muted" style={{ justifySelf: "end" }}>
              {t.kept}
            </span>
          </div>
        ) : (
          <div className="settings-row">
            <div>
              <div className="name">{t.lifetime}</div>
              <div className="desc">
                {t.lifetimeText}
                {!mayShorten && t.longerOnly}
              </div>
            </div>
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
          </div>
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
      <AccessRulesCard instance={instance} />
      <ProductionMailCard instance={instance} />
      <ResourcesCard instance={instance} />
    </div>
  );
}
