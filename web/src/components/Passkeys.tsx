import { useQuery } from "@tanstack/react-query";
import { Cloud, Fingerprint, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { ApiError, api, call, errorText } from "@/api/client";
import { useAccount } from "@/api/queries";
import type { Passkey, PasskeyCeremony, PasskeyStatus } from "@/api/types";
import { useCheck } from "@/components/StepUp";
import { Button, Callout, Field, Skeleton, Tag } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import passkeyWords from "@/i18n/passkeys";
import { ago } from "@/lib/format";
import { createPasskey, PasskeyPromptError, passkeysSupported } from "@/lib/webauthn";

const LIST_KEY = ["account", "passkeys"];

/** The text for a passkey prompt that ended without an answer, or the server's own words. */
export function usePasskeyFailure() {
  const p = useT(passkeyWords).prompt;
  return (error: unknown) => (error instanceof PasskeyPromptError ? p[error.problem] : errorText(error));
}

/**
 * The account's passkeys (auth/passkeys.py): add one (the password, and a fresh second-factor check when the account
 * has a second factor), rename one, remove one (the password and a fresh check). PASSKEYS off only hides adding.
 */
export function Passkeys({ onChange }: { onChange?: () => void }) {
  const { data: account, refetch: refetchAccount } = useAccount();
  const list = useQuery({
    queryKey: LIST_KEY,
    queryFn: () => call<Passkey[]>("GET", "/account/passkeys"),
    staleTime: 10_000,
  });
  const toast = useToast();
  const failure = usePasskeyFailure();
  const [check, checkDialog] = useCheck();
  const [adding, setAdding] = useState(false);
  const [renaming, setRenaming] = useState<Passkey | null>(null);
  const [removing, setRemoving] = useState<Passkey | null>(null);
  const t = useT(passkeyWords).account;
  const c = useT(common).common;
  if (!account || list.isLoading) return <Skeleton height={120} />;
  const rows = list.data?.data ?? [];
  const status = (list.data?.meta as PasskeyStatus | undefined) ?? account.passkeys;
  const supported = passkeysSupported();
  const hasFactor = account.second_factors.some((f) => f.enrolled) || rows.length > 0;
  const blocked = !status
    ? null
    : !status.available
      ? t.noAddress
      : !status.registration_open
        ? t.off
        : rows.length >= status.max
          ? t.full(status.max)
          : !supported
            ? t.unsupported
            : null;
  const changed = async () => {
    await Promise.all([list.refetch(), refetchAccount()]);
    onChange?.();
  };

  const remove = async (row: Passkey) => {
    const typed = await check();
    if (typed === null) return;
    try {
      await api.del(`/account/passkeys/${row.id}`, { password: typed });
      toast("success", t.removed(row.name));
      setRemoving(null);
      await changed();
    } catch (e) {
      toast("error", t.notRemoved, errorText(e));
    }
  };

  return (
    <div className="stack">
      <p className="small muted">{t.text}</p>
      {rows.length === 0 ? (
        <p className="small faint">{t.none}</p>
      ) : (
        <ul className="stack-sm" style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label={t.title}>
          {rows.map((row) => (
            <li key={row.id} className="choice" style={{ cursor: "default" }}>
              <Fingerprint aria-hidden />
              <span style={{ flex: 1, minWidth: 0 }}>
                <span className="t row-wrap">
                  <bdi className="truncate">{row.name}</bdi>
                  {row.synced && (
                    <span title={t.syncedHint}>
                      <Tag icon={<Cloud />}>{t.synced}</Tag>
                    </span>
                  )}
                </span>
                <span className="d">
                  {t.addedOn(ago(row.created_at))} · {row.last_used_at ? t.usedOn(ago(row.last_used_at)) : t.neverUsed}
                </span>
              </span>
              <Button
                size="sm"
                variant="ghost"
                icon={<Pencil />}
                aria-label={`${t.rename}: ${row.name}`}
                title={t.rename}
                onClick={() => setRenaming(row)}
              />
              <Button
                size="sm"
                variant="ghost"
                icon={<Trash2 />}
                aria-label={`${t.remove}: ${row.name}`}
                title={t.remove}
                onClick={() => setRemoving(row)}
              />
            </li>
          ))}
        </ul>
      )}
      {blocked ? (
        <Callout tone="info">{blocked}</Callout>
      ) : (
        <div className="row-wrap">
          <Button variant="soft" icon={<Plus />} onClick={() => setAdding(true)}>
            {t.add}
          </Button>
          {status && <span className="xsmall faint">{t.count(rows.length, status.max)}</span>}
        </div>
      )}
      {rows.length > 0 && <p className="xsmall faint">{t.notBackup}</p>}
      {adding && (
        <AddPasskey
          hasFactor={hasFactor}
          check={check}
          failure={failure}
          onClose={() => setAdding(false)}
          onDone={async (name) => {
            setAdding(false);
            toast("success", t.added(name), t.addedText);
            await changed();
          }}
        />
      )}
      {renaming && (
        <RenamePasskey
          row={renaming}
          onClose={() => setRenaming(null)}
          onDone={async () => {
            setRenaming(null);
            await list.refetch();
          }}
        />
      )}
      {removing && (
        <Modal
          title={t.removeTitle(removing.name)}
          description={t.removeText}
          onClose={() => setRemoving(null)}
          footer={
            <>
              <Button onClick={() => setRemoving(null)}>{c.cancel}</Button>
              <Button variant="danger" onClick={() => remove(removing)}>
                {t.remove}
              </Button>
            </>
          }
        />
      )}
      {checkDialog}
    </div>
  );
}

/** Adding a passkey: its name, the password (through the identity check when the account has a second factor), then
 *  the browser's prompt. */
function AddPasskey({
  hasFactor,
  check,
  failure,
  onClose,
  onDone,
}: {
  hasFactor: boolean;
  check: () => Promise<string | null>;
  failure: (error: unknown) => string;
  onClose: () => void;
  onDone: (name: string) => void;
}) {
  const t = useT(passkeyWords).account;
  const c = useT(common).common;
  const [name, setName] = useState(t.defaultName);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ready = name.trim().length > 0 && (hasFactor || password.length > 0);
  const add = async () => {
    setError("");
    let typed = password;
    if (hasFactor) {
      const given = await check();
      if (given === null) return;
      typed = given;
    }
    setBusy(true);
    try {
      const started = await api.post<PasskeyCeremony>("/account/passkeys/options", { password: typed });
      setPassword("");
      const credential = await createPasskey(started.options);
      const added = await api.post<Passkey>("/account/passkeys", {
        ceremony: started.ceremony,
        credential,
        name: name.trim(),
      });
      onDone(added.name);
    } catch (e) {
      setError(e instanceof ApiError || e instanceof PasskeyPromptError ? failure(e) : errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t.add}
      description={t.text}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" icon={<Fingerprint />} loading={busy} disabled={!ready} onClick={add}>
            {t.continue}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          if (ready && !busy) void add();
        }}
      >
        <Field label={t.nameLabel} hint={t.nameHint}>
          <Input value={name} maxLength={64} autoFocus onChange={(e) => setName(e.target.value)} />
        </Field>
        {!hasFactor && (
          <Field label={t.password} hint={t.passwordHint}>
            <Input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
        )}
        {busy && <p className="small muted">{t.adding}</p>}
        {error && <Callout tone="danger">{error}</Callout>}
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}

function RenamePasskey({ row, onClose, onDone }: { row: Passkey; onClose: () => void; onDone: () => void }) {
  const t = useT(passkeyWords).account;
  const c = useT(common).common;
  const toast = useToast();
  const [name, setName] = useState(row.name);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api.patch(`/account/passkeys/${row.id}`, { name: name.trim() });
      toast("success", t.renamed);
      onDone();
    } catch (e) {
      toast("error", t.notRenamed, errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t.renameTitle}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.cancel}</Button>
          <Button variant="primary" loading={busy} disabled={!name.trim()} onClick={save}>
            {t.save}
          </Button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim() && !busy) void save();
        }}
      >
        <Field label={t.nameLabel} hint={t.nameHint}>
          <Input value={name} maxLength={64} autoFocus onChange={(e) => setName(e.target.value)} />
        </Field>
      </form>
    </Modal>
  );
}
