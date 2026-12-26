// "Restore to a new instance" (POST /instances/<name>/restore-to-new, web/v1/restore_copy.py): a backup goes into a
// new instance of the instance's own branch, or of a development or staging branch of its project; the instance it
// was taken from is not touched. Offered next to Restore on an instance's Backups tab and on a project's Backups tab,
// while the panel's RESTORE_TO_NEW_INSTANCE is on. The new instance's page follows its creation and, once it exists,
// says which backup it came from (FromBackupNote).

import { useQuery } from "@tanstack/react-query";
import { CopyPlus, History } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import type { Instance, Job, RestoreTargets } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/restore-to-new";
import { dateTime } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { Button, Callout, Field, Skeleton } from "./app/basics";
import { Modal, useToast } from "./app/overlay";
import type { RowAction } from "./app/row-actions";
import { SelectBox } from "./app/select";
import { Input } from "./ui/input";
import { useMe } from "./Session";
import { STAGE_LABEL } from "./StageTag";

/** Whether the panel offers it (RESTORE_TO_NEW_INSTANCE; a panel that does not say: not offered). */
export function useRestoreToNewOffered(): boolean {
  return useMe()?.restore_to_new_instance === true;
}

/** "Restore to a new instance" of a backup's row: its button and its item in the row's right-click menu. */
export const restoreToNewAction = (t: (typeof words)["en"], run: () => void): RowAction => ({
  id: "restore-to-new",
  label: t.button,
  icon: <CopyPlus />,
  run,
  button: { words: t.buttonShort, title: t.button },
});

export function RestoreToNewDialog({
  instance,
  file,
  takenAt,
  onClose,
}: {
  /** the instance the backup belongs to (or is restored from) */
  instance: string;
  file: string;
  /** when the backup was taken: ISO 8601, or a Unix time in seconds */
  takenAt: string | number;
  onClose: () => void;
}) {
  const t = useT(words);
  const c = useT(common).common;
  const toast = useToast();
  const navigate = useNavigate();
  const {
    data: targets,
    isPending,
    error,
  } = useQuery({
    queryKey: ["restore-to-new", instance],
    queryFn: () => api.get<RestoreTargets>(`/instances/${pathPart(instance)}/restore-to-new`),
  });
  const [branch, setBranch] = useState<string | null>(null);
  const [name, setName] = useState("");
  const chosen = targets?.branches.find((b) => b.name === (branch ?? targets.branch)) ?? targets?.branches[0];
  const production = chosen?.stage === "production";
  const create = useCall(
    () =>
      api.post<Job>(`/instances/${pathPart(instance)}/restore-to-new`, {
        file,
        ...(chosen && chosen.name !== targets?.branch ? { branch: chosen.name } : {}),
        ...(name.trim() ? { name: name.trim() } : {}),
        ...(production ? { confirm_production: true } : {}),
      }),
    [keys.instances, keys.jobs()],
  );
  const when = dateTime(takenAt);
  const ready = !!targets?.available && !!chosen && !chosen.problem && !create.isPending;
  return (
    <Modal
      title={t.title(when)}
      description={file}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            icon={<CopyPlus />}
            loading={create.isPending}
            disabled={!ready}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: (job) => {
                  toast("success", t.started, t.startedText);
                  onClose();
                  if (job?.instance) navigate(`/i/${pathPart(job.instance)}`, { viewTransition: true });
                },
                onError: (e) => toast("error", t.notStarted, errorText(e)),
              })
            }
          >
            {t.create}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Callout tone="info">
          {t.text(
            <b key="n">
              <bdi>{instance}</bdi>
            </b>,
          )}
        </Callout>
        {isPending ? (
          <>
            <span className="sr-only">{t.loading}</span>
            <Skeleton height={96} />
          </>
        ) : error || !targets ? (
          <Callout tone="danger">{errorText(error)}</Callout>
        ) : !targets.available ? (
          <Callout tone="warning">{targets.reason}</Callout>
        ) : (
          <>
            <Field label={t.branch} hint={chosen?.problem ?? t.branchHint}>
              <SelectBox dir="ltr" value={chosen?.name ?? ""} onValueChange={setBranch} aria-label={t.branch}>
                {targets.branches.map((b) => (
                  <option key={b.name} value={b.name} disabled={!!b.problem}>
                    {`${b.name || "—"} · ${STAGE_LABEL[b.stage]}${b.name === targets.branch ? ` · ${t.own}` : ""}${
                      b.problem ? ` · ${t.otherSeries}` : ""
                    }`}
                  </option>
                ))}
              </SelectBox>
            </Field>
            <Field label={t.name} hint={t.nameHint}>
              <Input
                dir="ltr"
                clearable
                maxLength={40}
                placeholder={targets.name}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            {production && <Callout tone="warning">{t.production}</Callout>}
            <p className="small muted">{t.neutralised}</p>
          </>
        )}
      </div>
    </Modal>
  );
}

/** The line on an instance's page that says which backup it was started from. */
export function FromBackupNote({ from }: { from: NonNullable<Instance["from_backup"]> }) {
  const t = useT(words);
  return (
    <span className="row xsmall" style={{ gap: 4 }} title={t.fromBackupFile(from.file)}>
      <History size={14} strokeWidth={1.5} />
      <span>
        {t.fromBackup(<bdi key="i">{from.instance ?? from.file}</bdi>, from.taken_at ? dateTime(from.taken_at) : "")}
      </span>
    </span>
  );
}
