// The dialogs of an instance's page (pages/Instance.tsx): upgrade modules, change branch, connect a repository, add
// a submodule, delete. DeleteDialog and SubmoduleDialog are also used by the quick actions and the branch commands.

import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { api, errorText } from "@/api/client";
import { keys, useCall } from "@/api/queries";
import { type Instance, type Job } from "@/api/types";
import { useCan } from "@/components/Shell";
import { Button, Callout, Field, Switch } from "@/components/app/basics";
import { Input } from "@/components/ui/input";
import { ModulePicker, useModuleChoice } from "@/components/ModulePicker";
import { SelectBox } from "@/components/app/select";
import { useTypedConfirm } from "@/components/app/typed-confirm";
import { Modal, useToast } from "@/components/app/overlay";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import words from "@/i18n/instance";
import { dateTime } from "@/lib/format";
import { repositoryShortName } from "@/lib/naming";
import { RepositoryInput } from "@/components/RepositoryInput";
import { RepositoryStatus } from "@/components/ConnectRepository";
import { useDebounced } from "@/lib/debounced";
import { pathPart } from "@/lib/path-part";

export function UpgradeDialog({ onClose, onRun }: { onClose: () => void; onRun: (modules: string) => void }) {
  const [modules, setModules] = useState("");
  const t = useT(words).upgrade;
  const c = useT(common).common;
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            disabled={!modules.trim()}
            onClick={() => {
              onRun(modules.trim());
              onClose();
            }}
          >
            {t.run}
          </Button>
        </>
      }
    >
      <Field label={t.modules} hint={<>{t.hint(<code key="all">all</code>)}</>}>
        <Input
          className="mono"
          dir="ltr"
          autoFocus
          placeholder="sale_custom,stock_custom"
          value={modules}
          onChange={(e) => setModules(e.target.value)}
        />
      </Field>
    </Modal>
  );
}

/** Which of Odoo's apps and other modules to install into the instance's database, and what that means meanwhile. */
export function InstallDialog({
  instance,
  onClose,
  onRun,
}: {
  instance: Instance;
  onClose: () => void;
  onRun: (modules: string[]) => void;
}) {
  const t = useT(words).install;
  const c = useT(common).common;
  const choice = useModuleChoice({
    version: instance.odoo?.version ?? "",
    edition: instance.odoo?.edition ?? "community",
  });
  const wanted = choice.request.modules;
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            disabled={!wanted.length || choice.tooMany}
            onClick={() => {
              onRun(wanted);
              onClose();
            }}
          >
            {t.run}
          </Button>
        </>
      }
    >
      {instance.stage === "production" && <Callout tone="warning">{t.production}</Callout>}
      <ModulePicker choice={choice} hint={t.hint} />
    </Modal>
  );
}

export function BranchDialog({
  instance,
  onClose,
  onRun,
}: {
  instance: Instance;
  onClose: () => void;
  onRun: (branch: string) => void;
}) {
  const [branch, setBranch] = useState("");
  const [branches, setBranches] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const t = useT(words).branch;
  const c = useT(common).common;
  const production = instance.stage === "production";
  if (branches === null && !error && instance.git.repository)
    api.get<{ branches: string[] }>(`/repositories/branches?url=${encodeURIComponent(instance.git.repository)}`).then(
      (r) => setBranches(r.branches),
      (e) => setError(errorText(e)),
    );
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant={production ? "danger" : "primary"}
            disabled={!branch}
            onClick={() => {
              onRun(branch);
              onClose();
            }}
          >
            {t.run}
          </Button>
        </>
      }
    >
      {production && <Callout tone="warning">{t.production}</Callout>}
      {error ? (
        <Callout tone="danger">{error}</Callout>
      ) : (
        <Field label={t.branch}>
          <SelectBox value={branch} onValueChange={(value) => setBranch(value)} disabled={!branches}>
            <option value="">{branches ? t.choose : t.loading}</option>
            {branches
              ?.filter((b) => b !== instance.git.branch)
              .map((b) => (
                <option key={b}>{b}</option>
              ))}
          </SelectBox>
        </Field>
      )}
    </Modal>
  );
}

const REPOSITORY_ADDRESS = /^(https:\/\/github\.com\/|git@github\.com:)[\w.-]+\/[\w.-]+/;

/** Give an instance of plain Odoo a repository: pick it (or paste its address), then a branch. */
export function ConnectDialog({
  onClose,
  onRun,
}: {
  onClose: () => void;
  onRun: (body: Record<string, unknown>) => void;
}) {
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("");
  const [branches, setBranches] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const [install, setInstall] = useState(true);
  const [connected, setConnected] = useState(0); // the repository was connected meanwhile: its branches are read again
  const t = useT(words).connect;
  const c = useT(common).common;
  const address = useDebounced(repo.trim());
  useEffect(() => {
    setBranches(null);
    setError("");
    if (!REPOSITORY_ADDRESS.test(address)) return;
    let current = true;
    api.get<{ branches: string[]; default: string }>(`/repositories/branches?url=${encodeURIComponent(address)}`).then(
      (r) => {
        if (current) {
          setBranches(r.branches);
          setBranch((b) => (b && r.branches.includes(b) ? b : r.default || r.branches[0] || ""));
        }
      },
      (e) => {
        if (current) setError(errorText(e));
      },
    );
    return () => {
      current = false;
    };
  }, [address, connected]);
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            disabled={!branches || !branch}
            onClick={() => {
              onRun({ repo: repo.trim(), branch, install_modules: install });
              onClose();
            }}
          >
            {t.run}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.repository} error={error} hint={branches ? t.found(branches.length) : t.hint}>
          <div className="stack-sm">
            <RepositoryInput
              value={repo}
              invalid={!!error}
              onChange={setRepo}
              onPick={(r) => {
                setRepo(r.url);
                setBranch(r.default_branch ?? "");
              }}
              onConnected={() => setConnected((n) => n + 1)}
            />
            <RepositoryStatus address={repo} onReady={() => setConnected((n) => n + 1)} />
          </div>
        </Field>
        <Field label={t.branch}>
          <SelectBox value={branch} onValueChange={(value) => setBranch(value)} disabled={!branches}>
            {!branches && <option value="">{REPOSITORY_ADDRESS.test(address) && !error ? t.loading : t.first}</option>}
            {branches?.map((b) => (
              <option key={b}>{b}</option>
            ))}
          </SelectBox>
        </Field>
        <Switch checked={install} onChange={setInstall} label={t.install} />
      </div>
    </Modal>
  );
}

export function SubmoduleDialog({
  version,
  onClose,
  onRun,
}: {
  version: string;
  onClose: () => void;
  onRun: (body: Record<string, unknown>) => void;
}) {
  const [url, setUrl] = useState("");
  const [path, setPath] = useState("");
  // the folder shows the repository's own name (the server's choice when none is given) until typed in
  const [pathEdited, setPathEdited] = useState(false);
  const shownPath = pathEdited ? path : repositoryShortName(url);
  const [branch, setBranch] = useState(version);
  const t = useT(words).submodule;
  const c = useT(common).common;
  return (
    <Modal
      title={t.title}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="primary"
            disabled={!url}
            onClick={() => {
              onRun({ url, path: pathEdited ? path.trim() : "", branch });
              onClose();
            }}
          >
            {t.add}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Field label={t.repository}>
          <Input
            dir="ltr"
            autoFocus
            placeholder="https://github.com/OCA/web"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        </Field>
        <div className="grid-2">
          <Field label={t.folder} hint={t.folderHint}>
            <Input
              dir="ltr"
              clearable
              placeholder="oca/web"
              value={shownPath}
              onChange={(e) => {
                setPathEdited(true);
                setPath(e.target.value);
              }}
            />
          </Field>
          <Field label={t.branch}>
            <Input dir="ltr" value={branch} onChange={(e) => setBranch(e.target.value)} />
          </Field>
        </div>
      </div>
    </Modal>
  );
}

/** What DeleteDialog has to know of a copy of another instance's data. */
export type HeldCopy = { unfinished: boolean; last_state_at?: string | null; ofProduction: boolean };

export function heldCopy(instance: Instance): HeldCopy | null {
  if (instance.unfinished_copy)
    return { unfinished: true, last_state_at: instance.unfinished_copy.last_state_at, ofProduction: false };
  return instance.safe_copy ? { ...instance.safe_copy, ofProduction: true } : null;
}

export function DeleteDialog({
  name,
  runs,
  production,
  copy,
  cutOffImport,
  after = "/",
  onClose,
}: {
  name: string;
  /** what the instance runs: "Odoo" */
  runs: string;
  production: boolean;
  /** a copy of another instance's data: while it is unfinished, it is deleted without a backup of what it holds */
  copy?: HeldCopy | null;
  /** an import into it was not finished: deleted in the same way */
  cutOffImport?: { last_state_at?: string | null } | null;
  after?: string;
  onClose: () => void;
}) {
  const typed = useTypedConfirm(name, "delete", production);
  const unfinished = !!cutOffImport || !!copy?.unfinished;
  const lastState = (cutOffImport ?? copy)?.last_state_at;
  const [withoutBackup, setWithoutBackup] = useState(false);
  const can = useCan();
  const navigate = useNavigate();
  const toast = useToast();
  const t = useT(words).remove;
  const c = useT(common).common;
  const remove = useCall(
    () =>
      api.del<Job>(`/instances/${pathPart(name)}`, {
        ...typed.deletion,
        ...(withoutBackup ? { without_backup: true } : {}),
      }),
    [keys.jobs()],
  );
  return (
    <Modal
      title={t.title(name)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button
            variant="danger"
            icon={<Trash2 />}
            loading={remove.isPending}
            disabled={!typed.ready}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: () => {
                  toast(
                    "success",
                    t.started,
                    cutOffImport ? t.importStarted : unfinished ? t.unfinishedStarted : t.startedText,
                  );
                  navigate(after, { viewTransition: true });
                },
                onError: (e) => toast("error", t.notDeleted, errorText(e)),
              })
            }
          >
            {t.delete}
          </Button>
        </>
      }
    >
      <div className="stack">
        <Callout tone="danger">
          <b>{t.removed(runs)}</b>
          {unfinished
            ? (cutOffImport ? t.importUnfinished : copy?.ofProduction ? t.unfinished : t.unfinishedData) +
              (lastState ? t.lastStateKept(dateTime(lastState)) : t.noLastState)
            : t.backupFirst + (withoutBackup ? t.evenIfFails : t.nothingIfFails)}
        </Callout>
        {production && (
          <Callout tone="danger">
            <b>{t.productionWarning}</b>
            {t.productionText}
          </Callout>
        )}
        {typed.field}
        {can("backups.manage") && (!unfinished || lastState) && (
          <Switch
            checked={withoutBackup}
            onChange={setWithoutBackup}
            label={unfinished ? t.withoutLastState : t.withoutBackup}
          />
        )}
      </div>
    </Modal>
  );
}
