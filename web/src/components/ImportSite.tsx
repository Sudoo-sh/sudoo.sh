// Import a site (an ERPNext instance's Backups card): the files of `bench backup --with-files` go up one after the
// other, in pieces, as the dump of an import does (lib/uploadDump.ts), and are then imported together
// (web/v1/imports.py). What the backup is without is said before anything is replaced.

import { useQueryClient } from "@tanstack/react-query";
import { DatabaseBackup, FileUp, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api, ApiError, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { Instance, Job } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/import-site";
import { bytes } from "@/lib/format";
import { pathPart } from "@/lib/path-part";
import { versionOf } from "@/lib/runs";
import { addSiteFiles, SITE_PARTS, type SiteFiles, type SitePart } from "@/lib/site-files";
import { typedReady } from "@/lib/typed-confirm";
import { forgetUpload, uploadDump } from "@/lib/uploadDump";
import { Button, Callout, Progress } from "./app/basics";
import { Modal, useToast } from "./app/overlay";
import { TypedConfirmFields, useConfirmByTyping } from "./app/typed-confirm";

export function ImportSiteButton({ instance, busy }: { instance: Instance; busy: boolean }) {
  const t = useT(words);
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="ghost" icon={<FileUp />} disabled={busy} onClick={() => setOpen(true)}>
        {t.button}
      </Button>
      {open && <ImportSiteDialog instance={instance} onClose={() => setOpen(false)} />}
    </>
  );
}

interface Missing {
  code: string;
  text: string;
}

function ImportSiteDialog({ instance, onClose }: { instance: Instance; onClose: () => void }) {
  const t = useT(words);
  const c = useT(common).common;
  const toast = useToast();
  const client = useQueryClient();
  const production = instance.stage === "production";
  const typing = useConfirmByTyping("import");
  const [files, setFiles] = useState<SiteFiles>({});
  const [unknown, setUnknown] = useState<string[]>([]);
  const [typed, setTyped] = useState({ name: "", stage: "" });
  const [progress, setProgress] = useState<{ part: SitePart; done: number; total: number } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState<Missing[]>([]);
  const [dragging, setDragging] = useState(false);
  const running = useRef<AbortController | null>(null);
  const uploads = useRef<Partial<Record<SitePart, string>>>({});

  const choose = (chosen: FileList | null) => {
    const added = addSiteFiles(files, chosen ?? []);
    setFiles(added.files);
    setUnknown(added.unknown);
    setError(null);
    setMissing([]);
  };

  const start = async (acceptMissing: boolean) => {
    const controller = new AbortController();
    running.current = controller;
    setError(null);
    setMissing([]);
    try {
      const ids: string[] = [];
      for (const part of SITE_PARTS) {
        const file = files[part];
        if (!file) continue;
        setNote(null);
        setProgress({ part, done: 0, total: file.size });
        const upload = await uploadDump(
          instance.name,
          file,
          {
            signal: controller.signal,
            onProgress: (done, total) => setProgress({ part, done, total }),
            onResume: (received) => received < file.size && setNote(t.resumed(bytes(received))),
            onRetry: (retrying) => setNote((now) => (retrying ? t.retrying : now === t.retrying ? null : now)),
          },
          part,
        );
        uploads.current[part] = upload.id;
        ids.push(upload.id);
      }
      setNote(t.checking);
      const [database = "", ...others] = ids;
      await api.post<Job>(`/instances/${pathPart(instance.name)}/imports/${pathPart(database)}/restore`, {
        uploads: others,
        ...(acceptMissing ? { accept_missing: true } : {}),
        ...(production ? { confirm_production: true, confirm_stage: "production" } : {}),
      });
      SITE_PARTS.forEach((part) => forgetUpload(instance.name, part));
      toast("success", t.started, t.startedText);
      await Promise.all(
        [keys.instance(instance.name), keys.jobs(instance.name)].map((queryKey) =>
          client.invalidateQueries({ queryKey }),
        ),
      );
      onClose();
    } catch (problem) {
      if (controller.signal.aborted) return;
      setProgress(null);
      setNote(null);
      if (problem instanceof ApiError && problem.code === "incomplete_backup")
        setMissing((problem.extra.missing as Missing[] | undefined) ?? []);
      else setError(errorText(problem));
    } finally {
      running.current = null;
    }
  };

  const cancel = () => {
    running.current?.abort();
    for (const part of SITE_PARTS) {
      const id = uploads.current[part];
      if (id) api.del(`/instances/${pathPart(instance.name)}/imports/${pathPart(id)}`).catch(() => undefined);
      if (id) forgetUpload(instance.name, part);
    }
    onClose();
  };

  const uploading = progress !== null;
  const ready = !!files["database.sql.gz"] && !uploading && typedReady(typing, instance.name, production, typed);
  const any = Object.keys(files).length > 0;
  return (
    <Modal
      wide
      title={t.title}
      description={t.text(instance.name)}
      onClose={cancel}
      footer={
        <>
          <Button onClick={cancel}>{uploading ? t.cancel : c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Upload />}
            disabled={!ready}
            loading={uploading}
            onClick={() => start(missing.length > 0)}
          >
            {missing.length > 0 ? t.goOn : t.upload}
          </Button>
        </>
      }
    >
      <div className="stack">
        <code className="mono small" dir="ltr">
          {t.command}
        </code>
        {production && (
          <Callout tone="danger">
            <b>{t.productionWarning}</b>
          </Callout>
        )}
        <label
          className="drop-zone"
          data-dragging={dragging || undefined}
          data-disabled={uploading || undefined}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            if (!uploading) choose(e.dataTransfer.files);
          }}
        >
          <input
            type="file"
            multiple
            accept=".gz,.tar,.tgz,.json"
            disabled={uploading}
            onChange={(e) => choose(e.target.files)}
          />
          <DatabaseBackup aria-hidden="true" />
          <span className="stack-xs">
            <b>{any ? t.dropMore : t.drop}</b>
            <span className="xsmall faint">{t.hint}</span>
          </span>
        </label>
        <ul className="stack-xs small">
          {SITE_PARTS.map((part) => (
            <li key={part}>
              {t.parts[part]}:{" "}
              {files[part] ? (
                <>
                  <b className="mono" dir="ltr">
                    {files[part].name}
                  </b>{" "}
                  <span className="xsmall faint">{bytes(files[part].size)}</span>
                </>
              ) : (
                <span className="faint">{t.notChosen}</span>
              )}
            </li>
          ))}
        </ul>
        {unknown.length > 0 && <Callout tone="warning">{t.notPart(unknown.join(", "))}</Callout>}
        <p className="small muted">{t.version(versionOf(instance))}</p>
        {!production && <p className="small muted">{t.safe}</p>}
        {typing && any && (
          <TypedConfirmFields
            name={instance.name}
            production={production}
            disabled={uploading}
            value={typed}
            onChange={setTyped}
          />
        )}
        {progress && (
          <div className="stack-xs" aria-live="polite">
            <Progress value={progress.total ? Math.round((100 * progress.done) / progress.total) : 0} />
            <span className="xsmall muted">
              {t.uploading(t.parts[progress.part], bytes(progress.done), bytes(progress.total))}
            </span>
          </div>
        )}
        {note && (
          <p className="xsmall muted" aria-live="polite">
            {note}
          </p>
        )}
        {missing.length > 0 && (
          <Callout tone="warning">
            <b>{t.incomplete}</b>
            <ul className="stack-xs">
              {missing.map((one) => (
                <li key={one.code}>{t.missing[one.code] ?? one.text}</li>
              ))}
            </ul>
            {t.incompleteText}
          </Callout>
        )}
        {error && <Callout tone="danger">{error}</Callout>}
        <p className="xsmall faint">
          {t.before} {t.passwords}
        </p>
      </div>
    </Modal>
  );
}
