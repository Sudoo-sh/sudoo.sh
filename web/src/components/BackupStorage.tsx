// Backup storage (GET /backup-storage, web/v1/backup_storage.py): the destinations copies of backups go to, each with
// its last copy, a test, and the copies it holds (check, delete). On an instance's Backups tab: "Restore from backup
// storage", a copy fetched and checked first, then restored like any backup (the instance action
// "restore-from-storage").

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { HardDrive, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, errorText } from "@/api/client";
import { deleteFailure, useBackupDeletion, type DeleteBody } from "@/components/BackupDelete";
import type { BackupStorageOverview, Instance, StorageCheck, StorageCopy } from "@/api/types";
import { useCan } from "@/components/Shell";
import { ActionsHead, Button, Callout, Skeleton, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useT } from "@/i18n";
import words from "@/i18n/backup-schedule";
import deleteWords from "@/i18n/backup-delete";
import kindWords from "@/i18n/instance";
import { storageProblem } from "@/lib/backup-schedule";
import { ago, bytes, dateTime } from "@/lib/format";

export const storageKey = ["backup-storage"] as const;
const copiesKey = (destination: string, instance?: string) => ["backup-storage", destination, instance ?? ""] as const;
const copiesPath = (destination: string, instance?: string) =>
  `/backup-storage/${encodeURIComponent(destination)}/copies` +
  (instance ? `?instance=${encodeURIComponent(instance)}` : "");

export function useBackupStorage(enabled = true) {
  return useQuery({
    queryKey: storageKey,
    queryFn: () => api.get<BackupStorageOverview>("/backup-storage"),
    enabled,
    staleTime: 30_000,
  });
}

/** The Backups page's card: every destination, its last copy, a test, and its copies. */
export function BackupStorageCard() {
  const can = useCan();
  const { data } = useBackupStorage(can("backups.manage"));
  const t = useT(words);
  if (!data || (!data.destinations.length && !data.entitled)) return null;
  return (
    <section className="card rise" aria-label={t.storageTitle}>
      <div className="card-head">
        <div className="spacer">
          <h2>{t.storageTitle}</h2>
          <div className="sub">{t.storageText}</div>
        </div>
      </div>
      <div className="card-body stack">
        {!data.entitled && <Callout tone="info">{t.storagePlan}</Callout>}
        {data.entitled && !data.destinations.length && <p className="small muted">{t.storageNone}</p>}
        {data.destinations.length > 0 && (
          <p className="xsmall faint">
            {data.encrypt ? t.encrypted : t.notEncrypted} · {t.limit(data.bandwidth_kbps)}
          </p>
        )}
        {data.entitled &&
          data.destinations.map((destination) => <Destination key={destination.name} destination={destination} />)}
      </div>
    </section>
  );
}

function Destination({ destination }: { destination: BackupStorageOverview["destinations"][number] }) {
  const t = useT(words);
  const can = useCan();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState<StorageCheck | null>(null);
  const test = useMutation({
    mutationFn: () => api.post<StorageCheck>(`/backup-storage/${encodeURIComponent(destination.name)}/test`),
    onSuccess: setResult,
    onError: (failure) => toast("error", t.failed, errorText(failure)),
  });
  const last = destination.last;
  const lastProblem = storageProblem(last);
  const problem = storageProblem(result);
  return (
    <div className="stack-xs" data-testid={`storage-${destination.name}`}>
      <div className="row-wrap" style={{ gap: 8 }}>
        <HardDrive size={16} aria-hidden="true" />
        <b>{destination.label}</b>
        <span className="mono xsmall faint" dir="ltr">
          {destination.name}
        </span>
        <span className="spacer" />
        {can("offsite.configure") && (
          <Button size="sm" loading={test.isPending} onClick={() => test.mutate()}>
            {test.isPending ? t.testing : t.test}
          </Button>
        )}
        <Button size="sm" variant="ghost" onClick={() => setOpen((shown) => !shown)} aria-expanded={open}>
          {t.showCopies}
        </Button>
      </div>
      <span className="small muted">
        {!last
          ? t.never
          : last.ok && last.file && last.at
            ? t.lastOk(last.file, ago(last.at))
            : `${t.lastFailed(last.at ? ago(last.at) : "")}: ${t.problems[lastProblem ?? "error"]}. ${last.error ?? ""}`}
      </span>
      {result && (
        <Callout tone={result.ok ? "success" : "danger"}>
          {result.ok ? t.testOk : `${t.problems[problem ?? "error"]}. ${result.error ?? ""}`}
        </Callout>
      )}
      {open && <Copies destination={destination.name} />}
    </div>
  );
}

function Copies({ destination }: { destination: string }) {
  const t = useT(words);
  const kinds = useT(kindWords).backupKinds;
  const can = useCan();
  const toast = useToast();
  const client = useQueryClient();
  const kept = useT(deleteWords);
  const [askDelete, askDialog] = useBackupDeletion();
  const { data, isPending, error } = useQuery({
    queryKey: copiesKey(destination),
    queryFn: () => api.get<StorageCopy[]>(copiesPath(destination)),
  });
  const verify = useMutation({
    mutationFn: (file: string) =>
      api.post<StorageCheck>(
        `/backup-storage/${encodeURIComponent(destination)}/copies/${encodeURIComponent(file)}/verify`,
      ),
    onSuccess: (answer) =>
      answer.ok
        ? toast("success", t.verifyOk, answer.notice ? t.verifyUnrecorded : undefined)
        : toast("error", t.problems[storageProblem(answer) ?? "error"]!, answer.error ?? ""),
    onError: (failure) => toast("error", t.failed, errorText(failure)),
  });
  const remove = useMutation({
    mutationFn: ({ copy, body }: { copy: StorageCopy; body: DeleteBody }) =>
      api.del(`/backup-storage/${encodeURIComponent(destination)}/copies/${encodeURIComponent(copy.file)}`, body),
    onSuccess: () => {
      toast("success", t.deleted);
      void client.invalidateQueries({ queryKey: ["backup-storage", destination] });
    },
    onError: (failure, { copy }) => toast("error", t.failed, deleteFailure(kept, failure, copy.instance, true)),
  });
  if (isPending) return <Skeleton height={80} />;
  if (error || !data) return <Callout tone="danger">{errorText(error)}</Callout>;
  if (!data.length) return <p className="small muted">{t.noCopies}</p>;
  return (
    <>
      {askDialog}
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{t.instance}</TableHead>
            <TableHead>{t.kind}</TableHead>
            <TableHead>{t.taken}</TableHead>
            <TableHead>{t.size}</TableHead>
            <ActionsHead />
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.map((copy) => (
            <TableRow key={copy.file}>
              <TableCell>
                <bdi>{copy.instance}</bdi>
              </TableCell>
              <TableCell>
                <Tag>{kinds[copy.kind] ?? copy.kind}</Tag>
              </TableCell>
              <TableCell className="small nowrap">
                {dateTime(copy.created_at)} <span className="faint">· {ago(copy.created_at)}</span>
              </TableCell>
              <TableCell className="mono small">{bytes(copy.size_bytes)}</TableCell>
              <TableCell className="actions">
                <Button
                  size="sm"
                  variant="ghost"
                  icon={<ShieldCheck />}
                  loading={verify.isPending && verify.variables === copy.file}
                  onClick={() => verify.mutate(copy.file)}
                >
                  {t.verify}
                </Button>
                {can("offsite.delete") && (
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={`${t.delete} ${copy.file}`}
                    onClick={async () => {
                      const answer = await askDelete(copy, true, {
                        title: t.deleteTitle,
                        text: t.deleteText(copy.file),
                        action: t.delete,
                      });
                      if (answer) remove.mutate({ copy, body: answer.body });
                    }}
                  >
                    <Trash2 />
                  </Button>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </>
  );
}

/** "Restore from backup storage" on an instance's Backups tab: choose a copy of this instance, confirm, restore. */
export function RestoreFromStorageDialog({
  instance,
  onClose,
  onRun,
}: {
  instance: Instance;
  onClose: () => void;
  onRun: (destination: string, file: string) => void;
}) {
  const t = useT(words);
  const kinds = useT(kindWords).backupKinds;
  const { data: overview } = useBackupStorage();
  const destinations = overview?.entitled ? overview.destinations.map((d) => d.name) : [];
  const { data, isPending, error } = useQuery({
    queryKey: ["backup-storage", "instance", instance.name, destinations.join(",")],
    queryFn: async () =>
      (await Promise.all(destinations.map((d) => api.get<StorageCopy[]>(copiesPath(d, instance.name))))).flat(),
    enabled: destinations.length > 0,
  });
  const [chosen, setChosen] = useState<StorageCopy | null>(null);
  const typed = useTypedConfirm(instance.name, "restore", instance.stage === "production");
  return (
    <Modal
      wide
      title={t.restoreFrom}
      description={t.restoreText}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{t.close}</Button>
          <Button
            variant="danger"
            disabled={!chosen || !typed.ready}
            onClick={() => {
              if (chosen) {
                onRun(chosen.destination, chosen.file);
                onClose();
              }
            }}
          >
            {chosen ? t.restoreConfirm(chosen.file) : t.restoreChoose}
          </Button>
        </>
      }
    >
      <div className="stack">
        {!overview ? (
          <Skeleton height={80} />
        ) : !overview.entitled ? (
          <Callout tone="info">{t.storagePlan}</Callout>
        ) : !destinations.length ? (
          <p className="small muted">{t.storageNone}</p>
        ) : isPending ? (
          <p className="small muted">{t.loading}</p>
        ) : error || !data ? (
          <Callout tone="danger">{errorText(error)}</Callout>
        ) : !data.length ? (
          <p className="small muted">{t.noCopies}</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t.taken}</TableHead>
                <TableHead>{t.kind}</TableHead>
                <TableHead>{t.size}</TableHead>
                <ActionsHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((copy) => (
                <TableRow
                  key={`${copy.destination}/${copy.file}`}
                  data-state={chosen === copy ? "selected" : undefined}
                >
                  <TableCell className="small nowrap">
                    {dateTime(copy.created_at)}{" "}
                    <span className="mono xsmall faint" dir="ltr">
                      {copy.destination}
                    </span>
                  </TableCell>
                  <TableCell>
                    <Tag>{kinds[copy.kind] ?? copy.kind}</Tag>
                  </TableCell>
                  <TableCell className="mono small">{bytes(copy.size_bytes)}</TableCell>
                  <TableCell className="actions">
                    <Button
                      size="sm"
                      variant={chosen === copy ? "primary" : "ghost"}
                      aria-pressed={chosen === copy}
                      onClick={() => setChosen(copy)}
                    >
                      {t.restoreChoose}
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        {chosen && typed.field}
      </div>
    </Modal>
  );
}
