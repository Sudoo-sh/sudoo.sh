// An instance's backups (pages/Instance.tsx: the Backups tab and the Overview): the list, back up now, restore the
// latest or another backup, import a database.

import { Database, Download, History } from "lucide-react";
import { useState } from "react";
import { type Instance, type InstanceBackup } from "@/api/types";
import { BackupPicker } from "@/components/BackupPicker";
import { ScheduleSentence } from "@/components/BackupScheduleSettings";
import { RestoreFromStorageDialog } from "@/components/BackupStorage";
import { BackupCommentDialog, ImportDatabaseButton } from "@/components/ImportDatabase";
import { ImportSiteButton } from "@/components/ImportSite";
import { ActionsHead, Button, Callout, Tag } from "@/components/app/basics";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { restoreToNewAction, RestoreToNewDialog, useRestoreToNewOffered } from "@/components/RestoreToNew";
import { RestorePreviewPanel } from "@/components/RecoveryCard";
import { Modal } from "@/components/app/overlay";
import { ActionButtons, actionItems, type RowAction } from "@/components/app/row-actions";
import { RowMenu } from "@/components/app/row-menu";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import newWords from "@/i18n/restore-to-new";
import toolWords from "@/i18n/tools";
import { ago, bytes, count, dateTime } from "@/lib/format";
import { commitPage } from "@/lib/git";
import { pathPart } from "@/lib/path-part";
import { useCanIn } from "./permissions";
import { type OdooInstance, runsOdoo } from "@/lib/runs";

export function BackupsCard({
  instance,
  busy,
  act,
}: {
  instance: Instance;
  busy: boolean;
  act: (action: string, title: string, body?: Record<string, unknown>) => void;
}) {
  const can = useCanIn(instance);
  const [restoring, setRestoring] = useState<InstanceBackup | null>(null);
  const [copying, setCopying] = useState<InstanceBackup | null>(null);
  const toNew = useRestoreToNewOffered();
  const [picking, setPicking] = useState(false);
  const [commenting, setCommenting] = useState(false);
  const [fromStorage, setFromStorage] = useState(false);
  const odoo = runsOdoo(instance); // the others have their own backups, on this server
  const list = instance.backups ?? [];
  const latest = list.find((b) => b.file === instance.restorable_backup);
  const all = useT(words);
  const t = all.backups;
  const tb = useT(toolWords).backups;
  const KIND_LABEL = all.backupKinds;
  const c = useT(common).common;
  const n = useT(newWords);
  const actionsOf = (b: InstanceBackup): RowAction[] => [
    ...(can("backups.manage")
      ? [
          {
            id: "download",
            label: c.download,
            icon: <Download />,
            href: `/api/v1/backups/${pathPart(b.file)}`,
            download: true,
            button: { words: null, name: t.download(b.file) },
          },
        ]
      : []),
    ...(can("instances.restore")
      ? [
          {
            id: "restore",
            label: t.restore,
            icon: <History />,
            disabled: busy,
            run: () => setRestoring(b),
            button: { icon: false as const },
          },
          ...(odoo && toNew ? [restoreToNewAction(n, () => setCopying(b))] : []),
        ]
      : []),
  ];
  return (
    <section className="card">
      <div className="card-head">
        <h2>{t.title}</h2>
        <span className="sub">{list.length ? t.kept(count(list.length, "backup")) : t.noneYet}</span>
        <span className="spacer" />
        {can("instances.operate") && (
          <Button size="sm" icon={<Database />} disabled={busy} onClick={() => setCommenting(true)}>
            {t.backUpNow}
          </Button>
        )}
        {can("instances.restore") && (
          <Button
            size="sm"
            icon={<History />}
            disabled={busy || !latest}
            onClick={() => latest && setRestoring(latest)}
          >
            {t.restoreLatest}
          </Button>
        )}
        {odoo && can("instances.restore") && can("backups.manage") && (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setPicking(true)}>
            {t.restoreAnother}
          </Button>
        )}
        {odoo && can("instances.restore") && can("backups.manage") && can("offsite.restore") && (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setFromStorage(true)}>
            {t.restoreFromStorage}
          </Button>
        )}
        {odoo && can("instances.restore") && <ImportDatabaseButton instance={instance} busy={busy} />}
        {!odoo && instance.importable && can("instances.restore") && (
          <ImportSiteButton instance={instance} busy={busy} />
        )}
      </div>
      {instance.backup_schedule && (
        <div className="card-body">
          <ScheduleSentence schedule={instance.backup_schedule} />
        </div>
      )}
      {latest ? (
        <div className="backup-latest">
          <div>
            <div className="small muted">{t.latest}</div>
            <div className="when">{dateTime(latest.created_at)}</div>
            <div className="xsmall faint">
              {KIND_LABEL[latest.kind] ?? latest.kind} · {bytes(latest.size_bytes)} · {ago(latest.created_at)}
            </div>
          </div>
        </div>
      ) : (
        <p className="card-body small muted">{t.nightly}</p>
      )}
      {list.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t.taken}</TableHead>
              <TableHead>{t.kind}</TableHead>
              <TableHead>{tb.revision}</TableHead>
              <TableHead>{tb.comment}</TableHead>
              <TableHead>{t.size}</TableHead>
              <ActionsHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.map((b) => (
              <RowMenu key={b.file} label={c.actionsFor(dateTime(b.created_at))} items={actionItems(actionsOf(b))}>
                <TableRow>
                  <TableCell>
                    {dateTime(b.created_at)} <span className="faint xsmall">· {ago(b.created_at)}</span>
                  </TableCell>
                  <TableCell>
                    <Tag tone={b.kind === "daily" ? "accent" : undefined}>{KIND_LABEL[b.kind] ?? b.kind}</Tag>
                  </TableCell>
                  <TableCell className="mono small" dir="ltr">
                    {b.revision ? (
                      commitPage(instance.git.repository, b.revision) ? (
                        <a href={commitPage(instance.git.repository, b.revision)!} target="_blank" rel="noreferrer">
                          {b.revision.slice(0, 7)}
                        </a>
                      ) : (
                        b.revision.slice(0, 7)
                      )
                    ) : (
                      <span className="faint">—</span>
                    )}
                  </TableCell>
                  <TableCell className="small">
                    <span className="backup-comment" title={b.comment ?? undefined}>
                      <bdi>{b.comment || tb.noComment}</bdi>
                    </span>
                  </TableCell>
                  <TableCell className="mono small">{bytes(b.size_bytes)}</TableCell>
                  <TableCell className="actions">
                    <ActionButtons actions={actionsOf(b)} />
                  </TableCell>
                </TableRow>
              </RowMenu>
            ))}
          </TableBody>
        </Table>
      )}
      {restoring && (
        <RestoreDialog
          instance={instance}
          backup={restoring}
          onClose={() => setRestoring(null)}
          onRun={() => act("restore", all.jobs.restore, { file: restoring.file })}
        />
      )}
      {copying && (
        <RestoreToNewDialog
          instance={instance.name}
          file={copying.file}
          takenAt={copying.created_at}
          onClose={() => setCopying(null)}
        />
      )}
      {picking && runsOdoo(instance) && (
        <AnotherBackupDialog
          instance={instance}
          onClose={() => setPicking(false)}
          onRun={(file) => act("restore", all.jobs.restore, { file })}
        />
      )}
      {fromStorage && (
        <RestoreFromStorageDialog
          instance={instance}
          onClose={() => setFromStorage(false)}
          onRun={(destination, file) => act("restore-from-storage", all.jobs.restore, { destination, file })}
        />
      )}
      {commenting && (
        <BackupCommentDialog
          onClose={() => setCommenting(false)}
          onRun={(comment) => act("backup", all.jobs.backup, comment ? { comment } : undefined)}
        />
      )}
    </section>
  );
}

function RestoreDialog({
  instance,
  backup,
  onClose,
  onRun,
}: {
  instance: Instance;
  backup: InstanceBackup;
  onClose: () => void;
  onRun: () => void;
}) {
  const all = useT(words);
  const t = all.backups;
  const c = useT(common).common;
  const typed = useTypedConfirm(instance.name, "restore", instance.stage === "production");
  return (
    <Modal
      title={t.restoreTitle(dateTime(backup.created_at))}
      description={`${all.backupKinds[backup.kind] ?? backup.kind} · ${bytes(backup.size_bytes)}`}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            disabled={!typed.ready}
            onClick={() => {
              onRun();
              onClose();
            }}
          >
            {t.restore}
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
          {instance.odoo
            ? t.restoreText(
                <b key="db" className="mono">
                  {backup.database}
                </b>,
                dateTime(backup.created_at),
              )
            : t.restoreData(<bdi key="n">{instance.name}</bdi>, dateTime(backup.created_at))}
        </Callout>
        <p className="small muted">
          {t.restoreAfter(<b key="r">{t.rollbackWord}</b>, <bdi key="n">{instance.name}</bdi>)}
        </p>
        {instance.odoo && <RestorePreviewPanel instance={instance.name} file={backup.file} />}
        {typed.field}
      </div>
    </Modal>
  );
}

function AnotherBackupDialog({
  instance,
  onClose,
  onRun,
}: {
  instance: OdooInstance;
  onClose: () => void;
  onRun: (file: string) => void;
}) {
  const [file, setFile] = useState<string | null>(null);
  const foreign = !!file && !file.startsWith(`${instance.name}__`);
  const t = useT(words).backups;
  const c = useT(common).common;
  const typed = useTypedConfirm(instance.name, "restore", instance.stage === "production");
  return (
    <Modal
      wide
      title={t.anotherTitle}
      description={t.anotherText(instance.odoo.version, instance.name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            disabled={!file || !typed.ready}
            onClick={() => {
              if (file) {
                onRun(file);
                onClose();
              }
            }}
          >
            {t.restore}
          </Button>
        </>
      }
    >
      <div className="stack">
        <BackupPicker version={instance.odoo.version} edition={instance.odoo.edition} value={file} onChange={setFile} />
        {file && (
          <Callout tone="warning">
            {instance.stage === "production" && (
              <>
                <b>{t.productionWarning}</b>{" "}
              </>
            )}
            {t.anotherReplace(
              <b key="db" className="mono">
                {instance.odoo.database}
              </b>,
              <b key="r">{t.rollbackWord}</b>,
            )}
            {foreign && t.neutralised}
          </Callout>
        )}
        {file && <RestorePreviewPanel instance={instance.name} file={file} />}
        {file && typed.field}
      </div>
    </Modal>
  );
}
