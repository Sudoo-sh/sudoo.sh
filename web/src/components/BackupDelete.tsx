// Deleting a backup or an off-site copy by hand (web/v1/backups.py): a backup the panel keeps (the newest of its
// instance, or younger than BACKUP_DELETE_PROTECT_HOURS) shows why instead of a question; a production one asks with
// its own words and is sent with "confirm_production", then the shared "Confirm it's you" dialog opens
// (api/client.ts); any other one asks the usual question. The server checks it all again.

import { useCallback, useRef, useState, type ReactNode } from "react";
import { ApiError, errorText } from "@/api/client";
import type { BackupDeleteRefusal } from "@/api/types";
import { Button } from "@/components/app/basics";
import { Modal } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/backup-delete";
import { dateTime } from "@/lib/format";

export interface Deletable {
  file: string;
  instance: string;
  production?: boolean;
  delete_refusal?: BackupDeleteRefusal | null;
}

/** What to send with the deletion: {"confirm_production": true} for production, nothing otherwise. */
export type DeleteBody = { confirm_production: true } | undefined;

type T = (typeof words)["en"];

/** Why a backup (or a copy, `copy`) is kept, in the reader's language. */
export function keptReason(t: T, refusal: BackupDeleteRefusal, instance: string, copy = false): string {
  if (refusal.code === "backup_newest") return copy ? t.newestCopy(instance) : t.newest(instance);
  return t.tooNew(refusal.hours ?? 24, dateTime(refusal.deletable_at ?? null));
}

/** The text of a failed deletion: the kept reason when the server answered with one, else its own detail. */
export function deleteFailure(t: T, error: unknown, instance: string, copy = false): string {
  if (error instanceof ApiError && (error.code === "backup_newest" || error.code === "backup_too_new"))
    return keptReason(t, { code: error.code, detail: error.detail, ...error.extra }, instance, copy);
  return errorText(error);
}

interface Asked {
  item: Deletable;
  copy: boolean;
  ordinary: { title?: ReactNode; text: ReactNode; action: ReactNode };
  resolve: (answer: { body: DeleteBody } | null) => void;
}

/** `ask(item, copy, ordinary)` answers what to send (null: not deleted); draw `dialog` once in the page. */
export function useBackupDeletion() {
  const t = useT(words);
  const all = useT(common).common;
  const [asked, setAsked] = useState<Asked | null>(null);
  const current = useRef<Asked | null>(null);
  const ask = useCallback(
    (item: Deletable, copy: boolean, ordinary: Asked["ordinary"]) =>
      new Promise<{ body: DeleteBody } | null>((resolve) => {
        current.current?.resolve(null);
        const next = { item, copy, ordinary, resolve };
        current.current = next;
        setAsked(next);
      }),
    [],
  );
  const answer = (yes: boolean) => {
    const open = current.current;
    current.current = null;
    setAsked(null);
    open?.resolve(yes ? { body: open.item.production ? { confirm_production: true } : undefined } : null);
  };
  let dialog: ReactNode = null;
  if (asked) {
    const { item, copy, ordinary } = asked;
    const refusal = item.delete_refusal;
    dialog = refusal ? (
      <Modal
        title={copy ? t.keptCopyTitle : t.keptTitle}
        description={keptReason(t, refusal, item.instance, copy)}
        onClose={() => answer(false)}
        footer={<Button onClick={() => answer(false)}>{t.close}</Button>}
      />
    ) : (
      <Modal
        title={
          item.production ? (copy ? t.productionCopyTitle : t.productionTitle) : (ordinary.title ?? all.areYouSure)
        }
        description={item.production ? t.productionText(item.file, item.instance) : ordinary.text}
        onClose={() => answer(false)}
        footer={
          <>
            <Button onClick={() => answer(false)}>{all.cancel}</Button>
            <Button variant="danger" onClick={() => answer(true)}>
              {ordinary.action}
            </Button>
          </>
        }
      />
    );
  }
  return [ask, dialog] as const;
}
