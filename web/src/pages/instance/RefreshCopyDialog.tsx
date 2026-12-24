// Asks before a safe copy of production is made anew in its place (instances/built_code.py refresh).

import { RefreshCw } from "lucide-react";
import type { Instance } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { Modal } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";

export function RefreshCopyDialog({
  copy,
  onClose,
  onRun,
}: {
  copy: NonNullable<Instance["safe_copy"]>;
  onClose: () => void;
  onRun: () => void;
}) {
  const t = useT(words).refresh;
  const c = useT(common).common;
  return (
    <Modal
      title={t.title}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            icon={<RefreshCw />}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {t.run}
          </Button>
        </>
      }
    >
      <div className="stack">
        <p>{t.text}</p>
        {/* an unfinished copy holds nothing worth keeping, and nothing of it is kept */}
        {!copy.unfinished && (
          <Callout tone={copy.keeps_state ? "info" : "warning"}>{copy.keeps_state ? t.kept : t.lost}</Callout>
        )}
        <p className="small muted">{t.away}</p>
      </div>
    </Modal>
  );
}
