// The confirmations of a production instance's page (pages/Instance.tsx): stopping or restarting it, and rolling it
// back.

import { Undo2, Pause, Power, RotateCw } from "lucide-react";
import { type Instance } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { Modal } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { dateTime } from "@/lib/format";

/** Pausing, switching off or restarting a production instance takes its users offline: asked once more (restarting
 *  only while CONFIRM_PRODUCTION_RESTART is on). */
export function StopProductionDialog({
  name,
  runs,
  action,
  onClose,
  onRun,
}: {
  name: string;
  /** what the instance runs: "Odoo" */
  runs: string;
  action: "pause" | "switch-off" | "restart";
  onClose: () => void;
  onRun: () => void;
}) {
  const all = useT(words);
  const t = all.stop;
  const c = useT(common).common;
  const shown = {
    pause: { verb: all.head.pause, title: t.pauseTitle(name), text: t.pauseText, icon: <Pause /> },
    "switch-off": { verb: all.head.switchOff, title: t.switchOffTitle(name), text: t.switchOffText, icon: <Power /> },
    restart: { verb: all.head.restart, title: t.restartTitle(name), text: t.restartText(runs), icon: <RotateCw /> },
  }[action];
  return (
    <Modal
      title={shown.title}
      description={t.production}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={shown.icon}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {shown.verb}
          </Button>
        </>
      }
    >
      <Callout tone="warning">{shown.text}</Callout>
    </Modal>
  );
}

export function RollbackDialog({
  instance,
  onClose,
  onRun,
}: {
  instance: Instance;
  onClose: () => void;
  onRun: () => void;
}) {
  const rollback = instance.rollback!;
  const t = useT(words).backups;
  const c = useT(common).common;
  const typed = useTypedConfirm(instance.name, "rollback", instance.stage === "production");
  return (
    <Modal
      title={t.rollbackTitle}
      description={t.rollbackTo(dateTime(rollback.taken_at))}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Undo2 />}
            disabled={!typed.ready}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {t.rollbackWord}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Callout tone="warning">
          {instance.stage === "production" && (
            <>
              <b>{t.productionWarning}</b>{" "}
            </>
          )}
          {t.rollbackText(dateTime(rollback.taken_at))}
        </Callout>
        <p className="small muted">{t.rollbackAfter(dateTime(rollback.until), <bdi key="n">{instance.name}</bdi>)}</p>
        {typed.field}
      </div>
    </Modal>
  );
}
