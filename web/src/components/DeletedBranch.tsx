// An instance whose branch was deleted from the repository (git.branch_deleted_on_github), on its page and in a
// project's branch pane: "Deleted from the repository" with what can be done with it. Back up and download runs the
// usual backup job and, once it is done, downloads the new backup (GET /api/v1/backups/<file>); Switch off and
// Delete instance are the page's own actions (Delete asks first, as always; production is never offered it). When the
// project's branch_deleted option archived it already (git.branch_archived), it says "Backed up and switched off"
// with a link to that backup.

import { Archive, Download, Power, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Instance } from "@/api/types";
import { Button, Callout } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/deleted-branch";
import { ago } from "@/lib/format";

const backupLink = (file: string) => `/api/v1/backups/${encodeURIComponent(file)}`;

export function DeletedBranch({
  instance,
  busy,
  canBackUp,
  canOperate,
  canDelete,
  onBackUp,
  onSwitchOff,
  onDelete,
}: {
  instance: Instance;
  busy: boolean;
  canBackUp: boolean;
  canOperate: boolean;
  canDelete: boolean;
  onBackUp: () => void;
  onSwitchOff: () => void;
  onDelete: () => void;
}) {
  const t = useT(words);
  const production = instance.stage === "production";
  const archived = instance.git.branch_archived ?? null;
  // the backup made after "Back up and download" was pressed: downloaded once, then offered as a link
  const [asked, setAsked] = useState<number | null>(null);
  const made =
    asked === null
      ? null
      : ((instance.backups ?? [])
          .filter((b) => Date.parse(b.created_at) >= asked - 5000)
          .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))[0] ?? null);
  const fetched = useRef<string | null>(null);
  useEffect(() => {
    if (!made || fetched.current === made.file) return;
    fetched.current = made.file;
    const link = document.createElement("a");
    link.href = backupLink(made.file);
    link.download = made.file;
    link.click();
  }, [made]);
  const off = instance.status === "switched_off";
  return (
    <Callout tone="warning">
      <div className="stack-sm" data-testid="deleted-branch">
        <b>{archived ? t.archivedTitle : t.title}</b>
        <span>
          {archived ? t.archivedText(archived.at ? ago(new Date(archived.at * 1000).toISOString()) : "") : t.text}
          {production && <> {t.production}</>}
        </span>
        <div className="row-wrap" style={{ gap: 8 }}>
          {archived?.backup && (
            <a className="row small" style={{ gap: 4 }} href={backupLink(archived.backup)} download>
              <Download size={14} /> {t.download}
            </a>
          )}
          {made && (
            <a className="row small" style={{ gap: 4 }} href={backupLink(made.file)} download>
              <Download size={14} /> {t.ready}
            </a>
          )}
          {canBackUp && (
            <Button
              size="sm"
              icon={<Archive />}
              disabled={busy}
              loading={asked !== null && !made && busy}
              onClick={() => {
                setAsked(Date.now());
                onBackUp();
              }}
            >
              {asked !== null && !made && busy ? t.backingUp : t.backUp}
            </Button>
          )}
          {canOperate && !off && (
            <Button size="sm" variant="ghost" icon={<Power />} disabled={busy} onClick={onSwitchOff}>
              {t.switchOff}
            </Button>
          )}
          {canDelete && !production && (
            <Button size="sm" variant="ghost" icon={<Trash2 />} disabled={busy} onClick={onDelete}>
              {t.delete}
            </Button>
          )}
        </div>
      </div>
    </Callout>
  );
}
