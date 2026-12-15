// The confirmations of a production instance's page (pages/Instance.tsx): stopping it, and rolling it back.

import { Undo2, Pause, Power } from "lucide-react";
import { type Instance } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { Modal } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { dateTime } from "@/lib/format";

/** Pausing or switching off a production instance takes its users offline: asked once more. */
export function StopProductionDialog({
  name,
  action,
  onClose,
  onRun,
}: {
  name: string;
  action: "pause" | "switch-off";
  onClose: () => void;
  onRun: () => void;
}) {
  const all = useT(words);
  const t = all.stop;
  const c = useT(common).common;
  const verb = action === "pause" ? all.head.pause : all.head.switchOff;
  return (
    <Modal
      title={action === "pause" ? t.pauseTitle(name) : t.switchOffTitle(name)}
      description={t.production}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={action === "pause" ? <Pause /> : <Power />}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {verb}
          </Button>
        </>
      }
    >
      <Callout tone="warning">{action === "pause" ? t.pauseText : t.switchOffText}</Callout>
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
