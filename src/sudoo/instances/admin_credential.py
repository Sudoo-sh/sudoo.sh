"""The Odoo admin password of an instance that has its own: reading it and rotating it.

An instance created with `odoo_admin_password_per_instance` on keeps its password encrypted in its .env
(ODOO_ADMIN_PASSWORD_SEALED, vault label store.admin_password_label). Existing instances are never touched: they
keep the panel-wide setting or the plain-text value of an earlier version ("legacy").

ROTATION changes two places that cannot change together: the Odoo database and the .env. So the new password is
first written, encrypted, as PENDING; then the database is changed; then the pending value becomes the sealed one.
A failure or a crash between the steps leaves the pending value in place, which is a known state: the database holds
either the old or the new password, `reveal` refuses while it is pending, and running the rotation again applies
the same pending password (the change is idempotent) and finishes. A pending value that cannot be read is kept, encrypted and
unchanged, in one of two recovery slots and a new pending value is tried (with both slots in use the rotation stops
for an operator); the sealed value and the recovery values are only replaced or cleared by a whole promote write after
the database step succeeded. The database step is not shown to be atomic: after a crash the database may hold the old
password, the pending one, or an unreadable earlier one, so `reveal` stays refused while anything is pending. The old password is never written back
(for a legacy instance it is not known to be what the database holds). The jobs of one instance run one at a time
(core/jobs.py INSTANCE_LOCKS), so two rotations never overlap. No value is returned, logged (Job.mask) or kept in
the job's result.

STATES (store.admin_password_state): sealed (confirmed current: the last change finished and was promoted), pending (a
new password is written, the database step has not begun), uncertain (the database step began, or an unreadable
earlier value is kept: an error from Odoo does not show that the database stayed unchanged, so the old sealed value,
the new pending value and any recovery slot are all kept, nothing is rolled back and nothing is shown), legacy (an
earlier kind of instance). Only a rotation that reaches its promote write returns an instance to sealed. This module
has no way to read the database's password: no check against Odoo is made here. Running the change again applies the
pending password and, only if the database step then succeeds and the whole promote write follows, ends the uncertainty.
That does not show what the database held before, and a failed retry leaves the state uncertain."""

from __future__ import annotations

import base64
import hmac
import secrets
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core import vault
from sudoo.core.jobs import Job, JobError
from sudoo.instances import built_code, operations, store


class Pending(Exception):
    """A rotation has not finished: the password cannot be shown until it is run again."""


class Uncertain(Pending):
    """The database step of a rotation began and was not followed by a whole promote write: the database may hold the
    old password or the new one. Both are kept, and nothing is shown or rolled back."""


class NotSealed(Exception):
    """The instance has no password of its own (it was created before, or with the setting off)."""


class _Key:
    """The vault key as read from disk ONCE for one operation. Every decrypt and encrypt of the operation uses these
    bytes directly (same format as core/vault.py: "enc:v1:" + base64(nonce + ciphertext + tag), the label as
    associated data), so the key cannot change or be created between the check and the use. Nothing here calls
    vault.key(), vault.encrypt() or vault.decrypt(), and nothing writes the key file or the vault's cached key."""

    def __init__(self, data: bytes) -> None:
        self._aead = AESGCM(data)

    def seal(self, plain: str, label: str) -> str:
        nonce = secrets.token_bytes(vault._NONCE_BYTES)
        sealed = self._aead.encrypt(nonce, plain.encode(), label.encode())
        return vault.PREFIX + base64.b64encode(nonce + sealed).decode()

    def open(self, token: str, label: str) -> str:
        if not token.startswith(vault.PREFIX):
            raise vault.VaultError("The value is not encrypted.")
        try:
            raw = base64.b64decode(token[len(vault.PREFIX) :], validate=True)
            return self._aead.decrypt(raw[: vault._NONCE_BYTES], raw[vault._NONCE_BYTES :], label.encode()).decode()
        except Exception:  # no detail: it could hold part of a value
            raise vault.VaultError("A stored value cannot be decrypted.") from None


def load_key(name: str) -> _Key:
    """Read the key file from disk (exactly 32 bytes, never created), refuse if this process already holds a different
    key, and require that it opens this instance's own ciphertext: its sealed admin password, else its sealed master
    password (label master-password:<name>); the plaintext is dropped at once. A missing, short, long, swapped or
    tampered case raises VaultError with no value, before any .env change or database call. This proves the key
    matches this instance's stored ciphertext. It does not prove the key is the deployment's original (a replaced key
    together with replaced ciphertext is not detected), and an instance with neither value is refused."""
    path = settings.vault_key_file
    try:
        data = path.read_bytes() if path.is_file() else b""
    except OSError:
        data = b""
    if len(data) != 32:
        raise vault.VaultError("The vault key file is missing or not valid: nothing was changed.")
    held = vault._KEY  # a read of the cache, never a change
    if held is not None and not hmac.compare_digest(held, data):
        raise vault.VaultError("The vault key file differs from the key in use: nothing was changed.")
    key = _Key(data)
    env = store.read_env(name)
    if env.get(store.ADMIN_SEALED):
        key.open(env[store.ADMIN_SEALED], store.admin_password_label(name))
    elif env.get("MASTER_PASSWORD"):
        key.open(env["MASTER_PASSWORD"], store.master_password_label(name))
    else:
        raise vault.VaultError("The vault key cannot be matched to this instance: nothing was changed.")
    return key


def reveal(name: str) -> str:
    """The instance's admin password. An instance of an earlier kind (legacy) answers with the plain value it has
    always kept. Raises Pending (a new password written, its database step not begun) or Uncertain (the database step
    began and nothing proved how it ended): no value is shown then, and none is deleted."""
    env = store.read_env(name)
    state = store.admin_password_state(env)
    if state == "uncertain":
        raise Uncertain
    if state == "pending":
        raise Pending
    if state == "legacy":
        return store.admin_password(name, env)
    return load_key(name).open(env[store.ADMIN_SEALED], store.admin_password_label(name))


def reveal_master(name: str) -> str:
    """The master password (Odoo's database manager), read with the key file as it is on disk and never created."""
    key = load_key(name)
    env = store.read_env(name)
    if not env.get("MASTER_PASSWORD"):
        raise vault.VaultError("This instance has no master password.")
    return key.open(env["MASTER_PASSWORD"], store.master_password_label(name))


def _keep_unreadable(name: str, blob: str, key: _Key) -> str:
    """Move an unreadable pending blob into the first free recovery slot (nothing is overwritten) and set a new
    pending value in the same write. Returns the new password. When both slots hold a different blob it stops
    (JobError): an operator has to decide, the file is not changed."""
    new = secrets.token_urlsafe(24)
    sealed_new = key.seal(new, store.admin_password_pending_label(name))

    def keep(env: dict[str, str]) -> None:
        held = [env.get(key, "") for key in store.ADMIN_RECOVERY]
        if blob not in held:
            free = [key for key in store.ADMIN_RECOVERY if not env.get(key)]
            if not free:
                raise JobError(
                    "Earlier unfinished password changes are kept for recovery and no slot is free: an operator has to look at this instance first."
                )
            env[free[0]] = blob
        env[store.ADMIN_PENDING] = sealed_new

    store.modify_env(name, keep)
    return new


def rotate(job: Job, name: str) -> None:
    """Give the instance's administrator a new generated password, or finish an unfinished rotation. Works for a
    legacy instance too (it then has its own sealed password); never runs by itself."""
    try:
        key = load_key(name)
    except vault.VaultError as error:
        raise JobError(str(error)) from error
    env = store.read_env(name)
    built = bool(frameworks.of(name).built_image)  # it has one database of its own, without a name in .env
    databases = [db for db in env.get("DB_NAME", "").split(",") if db]
    if not databases and not built:
        raise JobError("This instance has no database.")
    pending = env.get(store.ADMIN_PENDING)
    new = None
    if pending:
        try:
            new = key.open(pending, store.admin_password_pending_label(name))
            job.note("An earlier change of the admin password was not finished: finishing it.")
        except vault.VaultError:
            # the unfinished value cannot be read (a changed key or file). It may be the only record of what the
            # database holds, so it is KEPT, encrypted and byte for byte, in a recovery slot; a new password is then
            # set as pending. The sealed value is not touched until the database has accepted a new one and the
            # promote step has been written.
            job.note(
                "The unfinished change cannot be read: it is kept for recovery and a new password is tried.", "warning"
            )
            new = _keep_unreadable(name, pending, key)
    if new is None:
        new = secrets.token_urlsafe(24)
        store.update_env(name, **{store.ADMIN_PENDING: key.seal(new, store.admin_password_pending_label(name))})
    job.mask(new)
    # from here the database may change at any moment and an error cannot tell whether it did: the mark stays until
    # the whole promote write below
    store.update_env(name, **{store.ADMIN_ATTEMPT: str(int(time.time()))})
    job.step("Setting the admin password")
    if built:
        built_code.set_admin_password(job, name, new)
    else:
        operations.apply_admin_password(job, name, databases[0], new)

    def promote(env: dict[str, str]) -> None:
        env[store.ADMIN_SEALED] = key.seal(new, store.admin_password_label(name))
        env[store.ADMIN_PENDING] = ""
        env[store.ADMIN_ATTEMPT] = ""
        for (
            slot
        ) in store.ADMIN_RECOVERY:  # cleared only here: the database accepted the password and this write is whole
            if slot in env:
                env[slot] = ""
        env["ODOO_ADMIN_PASSWORD"] = ""
        if built:
            env[store.ADMIN_CHANGED] = str(int(time.time()))

    store.modify_env(name, promote)  # against the panel's other writers of this file, in one step
