"""Passkeys (WebAuthn): a key pair kept on the person's device or password manager, unlocked with a fingerprint, the
face or a PIN. The panel keeps only the public key and a sign count, in the account (the field "passkeys"), and runs
every ceremony itself with the `webauthn` library (py_webauthn).

A passkey is used three ways:

- to sign in on its own: the browser offers the passkeys of this panel and the passkey says which account it is (no
  e-mail address is typed). It counts as both steps: something the person has, unlocked by something they are or know;
- as the second step after a password, an e-mail code or GitHub, in place of a code;
- as the fresh second-factor check for credential protection (web/step_up.py), with the account's password, as for
  the other factors.

Rules that hold in every ceremony:

- The relying party is the panel itself: its id is the host of the panel's public address (exposure.address), and
  the origin in the signed client data must be that address's origin exactly. Without a public address no passkey
  ceremony starts. Nothing is taken from the request.
- User verification (a PIN or a fingerprint) is asked for and checked every time: a key that does not verify the
  person is refused.
- Each ceremony has one random challenge, is kept on the server (the collection passkey_ceremonies) for
  CEREMONY_SECONDS under a keyed digest of its token, and is taken in one atomic change before the answer is checked:
  a second request with the same token finds nothing, and so does one after a failed try. A ceremony is bound to its
  purpose and, where there is one, to the account, the session or the sign-in it was made for.
- The sign count is stored with a conditional change (only when it is still the value that was read). A count that
  does not go up is refused when either count is above 0, and is written in the audit log as a possible copy of the
  passkey. Many synced passkeys report 0 each time; for them the single-use challenge is what stops a replay.
- Every failure of a sign-in or a check is the same answer: an unknown passkey, a bad signature and a wrong origin
  cannot be told apart from outside.

PASSKEYS (off by default) only decides whether new passkeys can be added. Passkeys already added keep working for
signing in, as a second factor and for the fresh check, and keep counting as the account's second factor. A passkey is
not a backup method: recovery codes stay with the authenticator app. PASSKEYS_MAX_PER_ACCOUNT (at most 10) caps each
account.
"""

from __future__ import annotations

import binascii
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from sudoo import accounts
from sudoo.config import settings
from sudoo.core import audit, vault
from sudoo.storage import Document, storage

from .base import Account, RequestInfo

FIELD = "passkeys"  # the account's passkeys: a list of documents (see `register`)
HANDLE_FIELD = "webauthn_handle"  # the account's WebAuthn user handle: 32 random bytes, base64url
CEREMONIES = "passkey_ceremonies"
CEREMONY_SECONDS = 300
METHOD = "passkey"
LABEL = "Passkey"
RP_NAME = "Sudoo.sh"
NAME_MAX = 64
ID_LENGTH = 12  # characters of a passkey's own id in the panel (not the credential id)
PURPOSES = ("register", "sign_in", "second_step", "step_up")

FAILED = "That passkey did not work. Try again, or use another way."
GONE = "This passkey step has expired. Start again."
OFF = "Passkeys are turned off on this panel: new passkeys cannot be added."
NO_ADDRESS = "Passkeys need the panel's public address, and the panel has none yet."
LIMIT = "This account already has the most passkeys it can have. Remove one first."
EXISTS = "That passkey is already added."
NEEDS_VERIFICATION = (
    "This key could not confirm it is you. A passkey needs a PIN, a fingerprint or another way to confirm it is you."
)
INVALID = "That passkey could not be added. Try again."


class PasskeyError(Exception):
    """A refusal with its HTTP status and a short code the web app can tell apart."""

    def __init__(self, status: int, message: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


def failed() -> PasskeyError:
    """The one answer for every failed passkey sign-in or check."""
    return PasskeyError(401, FAILED, "passkey_failed")


def encode(value: bytes) -> str:
    return bytes_to_base64url(value)


def decode(value: str) -> bytes:
    return base64url_to_bytes(value)


# ---------------------------------------------------------------- the relying party: the panel itself


def relying_party() -> tuple[str, str] | None:
    """(RP id, origin) from the panel's public address: its host, and its scheme://host[:port] exactly. None while
    the panel has no public address."""
    from sudoo import exposure

    try:
        address = exposure.address(exposure.PANEL)
    except Exception:  # noqa: BLE001 - an exposure that cannot answer: no passkey ceremony now
        return None
    if not address:
        return None
    parts = urlsplit(address.strip())
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme not in ("https", "http") or not host:
        return None
    port = f":{parts.port}" if parts.port and parts.port != (443 if parts.scheme == "https" else 80) else ""
    return host, f"{parts.scheme}://{host}{port}"


def _party() -> tuple[str, str]:
    found = relying_party()
    if found is None:
        raise PasskeyError(409, NO_ADDRESS, "passkeys_no_address")
    return found


def enabled() -> bool:
    """Whether new passkeys may be added (PASSKEYS). Existing passkeys work either way."""
    return bool(settings.passkeys)


def limit() -> int:
    return max(1, min(10, int(settings.passkeys_max_per_account)))


# ---------------------------------------------------------------- an account's passkeys


def of(account: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    rows = (account or {}).get(FIELD)
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def has_any(account: Mapping[str, Any] | None) -> bool:
    return bool(of(account))


def public(row: Mapping[str, Any]) -> dict[str, Any]:
    """What the account page shows of a passkey: never the key or the credential id."""
    from sudoo.web.v1.responses import iso

    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "created_at": iso(row.get("created")),
        "last_used_at": iso(row.get("last_used")),
        "synced": bool(row.get("backed_up")),
        "transports": list(row.get("transports") or []),
    }


def status(account: Mapping[str, Any]) -> dict[str, Any]:
    """The account page's summary: how many, the cap, whether new ones may be added, and whether this panel can run a
    passkey ceremony at all (it has a public address)."""
    return {
        "count": len(of(account)),
        "max": limit(),
        "registration_open": enabled(),
        "available": relying_party() is not None,
    }


def clean_name(value: Any) -> str:
    """A passkey's name: 1 to NAME_MAX characters of plain text. Raises ValueError."""
    if not isinstance(value, str):
        raise ValueError("Give the passkey a name.")
    name = " ".join(value.split())
    if not name or len(name) > NAME_MAX or any(ord(ch) < 32 or ch in "<>" for ch in name):
        raise ValueError(f"A passkey's name is 1 to {NAME_MAX} characters, without < or >.")
    return name


def _handle(username: str) -> bytes:
    """The account's WebAuthn user handle, made once (random; never the user name or the e-mail address)."""

    def ensure(user: Document | None) -> Document:
        if user is None:
            raise ValueError("No such account.")
        if isinstance(user.get(HANDLE_FIELD), str) and user[HANDLE_FIELD]:
            return user
        return {**user, HANDLE_FIELD: encode(secrets.token_bytes(32))}

    stored = storage().change(accounts.USERS, username, ensure) or {}
    return decode(str(stored[HANDLE_FIELD]))


def _descriptors(rows: list[dict[str, Any]]) -> list[PublicKeyCredentialDescriptor]:
    return [PublicKeyCredentialDescriptor(id=decode(str(row["credential_id"]))) for row in rows]


# ---------------------------------------------------------------- ceremonies (server-side, short-lived, single use)


def _digest(token: str) -> str:
    key = hmac.new(vault.key(), b"passkey-ceremonies", hashlib.sha256).digest()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()


def _sweep(now: float, user: str | None, sid: str | None, purpose: str) -> None:
    """Forget expired ceremonies of everyone, and an earlier unfinished one of the same account, session and purpose
    (another session's ceremony stays: two browsers do not stop each other)."""
    for key, doc in storage().all(CEREMONIES).items():
        if float(doc.get("expires", 0)) <= now or (
            user is not None and doc.get("user") == user and doc.get("sid") == sid and doc.get("purpose") == purpose
        ):
            storage().delete(CEREMONIES, key)


def start(purpose: str, challenge: bytes, *, user: str | None = None, sid: str | None = None,
          binding: str | None = None) -> str:  # fmt: skip
    """Keep a ceremony and return its token (given to the browser once; the server keeps a keyed digest)."""
    assert purpose in PURPOSES
    now = time.time()
    _sweep(now, user, sid, purpose)
    token = secrets.token_urlsafe(32)
    storage().put(
        CEREMONIES,
        _digest(token),
        {"purpose": purpose, "user": user, "sid": sid, "binding": binding, "challenge": encode(challenge),
         "created": now, "expires": now + CEREMONY_SECONDS},
    )  # fmt: skip
    return token


def take(token: Any, purpose: str, *, user: str | None = None, sid: str | None = None,
         binding: str | None = None) -> bytes | None:  # fmt: skip
    """Take a ceremony in one atomic change: its challenge, or None when there is no live ceremony of this purpose for
    this account, session and binding. The ceremony is gone afterwards whatever the answer was: a failed try cannot be
    repeated against the same challenge."""
    if not isinstance(token, str) or not 10 <= len(token) <= 128:
        return None
    found: dict[str, Document] = {}

    def remove(doc: Document | None) -> None:
        if doc is not None:
            found["doc"] = doc
        return None

    storage().change(CEREMONIES, _digest(token), remove)
    doc = found.get("doc")
    if (
        doc is None
        or doc.get("purpose") != purpose
        or float(doc.get("expires", 0)) <= time.time()
        or (user is not None and doc.get("user") != user)
        or (sid is not None and doc.get("sid") != sid)
        or (binding is not None and doc.get("binding") != binding)
    ):
        return None
    try:
        return decode(str(doc["challenge"]))
    except (binascii.Error, ValueError, KeyError):
        return None


# ---------------------------------------------------------------- adding a passkey


def registration_options(username: str, account: Account) -> tuple[dict[str, Any], bytes]:
    """The options for navigator.credentials.create(): a discoverable credential, user verification required, no
    attestation, the account's own passkeys excluded. Returns (options as JSON, challenge)."""
    rp_id, _ = _party()
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name=RP_NAME,
        user_id=_handle(username),
        user_name=str(account.get("email") or username),
        user_display_name=accounts.display_name(username, dict(account)),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED
        ),
        exclude_credentials=_descriptors(of(account)),
    )
    return json.loads(options_to_json(options)), options.challenge


def _transports(credential: Mapping[str, Any]) -> list[str]:
    response = credential.get("response")
    found = response.get("transports") if isinstance(response, dict) else None
    if isinstance(found, list) and all(isinstance(item, str) and len(item) <= 20 for item in found):
        return found[:8]
    return []


def _credential(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or len(json.dumps(value)) > 16_000:
        raise PasskeyError(400, "The passkey's answer is missing or too large.", "passkey_invalid")
    return value


def register(username: str, challenge: bytes, credential: Any, name: str) -> dict[str, Any]:
    """Check the browser's answer to a registration and add the passkey to the account. 400 passkey_invalid for an
    answer that does not verify, 400 user_verification_required for a key that did not verify the person, 409
    passkey_exists for a passkey added already (to any account), 409 passkey_limit at the cap (judged inside the
    write, so two at once cannot pass it)."""
    rp_id, origin = _party()
    answer = _credential(credential)
    try:
        verified = verify_registration_response(
            credential=answer,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
    except Exception as error:  # noqa: BLE001 - the library raises its own types for every refusal
        if "user verification" in str(error).lower():
            raise PasskeyError(400, NEEDS_VERIFICATION, "user_verification_required") from None
        raise PasskeyError(400, INVALID, "passkey_invalid") from None
    credential_id = encode(verified.credential_id)
    if find(credential_id) is not None:
        raise PasskeyError(409, EXISTS, "passkey_exists")
    row = {
        "id": secrets.token_hex(ID_LENGTH // 2),
        "credential_id": credential_id,
        "public_key": encode(verified.credential_public_key),
        "sign_count": int(verified.sign_count),
        "transports": _transports(answer),
        "aaguid": str(verified.aaguid) if verified.aaguid else None,
        "backup_eligible": verified.credential_device_type == CredentialDeviceType.MULTI_DEVICE,
        "backed_up": bool(verified.credential_backed_up),
        "name": name,
        "created": time.time(),
        "last_used": None,
    }
    cap = limit()

    def add(user: Document | None) -> Document:
        if user is None:
            raise PasskeyError(404, "This account no longer exists.", "no_account")
        rows = of(user)
        if len(rows) >= cap:
            raise PasskeyError(409, LIMIT, "passkey_limit")
        if any(other.get("credential_id") == credential_id for other in rows):
            raise PasskeyError(409, EXISTS, "passkey_exists")
        return {**user, FIELD: [*rows, row]}

    storage().change(accounts.USERS, username, add)
    return row


def rename(username: str, passkey_id: str, name: str) -> dict[str, Any] | None:
    """Rename one of the account's passkeys; None when it has no such passkey."""
    found: dict[str, dict[str, Any]] = {}

    def apply(user: Document | None) -> Document | None:
        if user is None:
            return None
        rows = []
        for row in of(user):
            if row.get("id") == passkey_id:
                row = {**row, "name": name}
                found["row"] = row
            rows.append(row)
        return {**user, FIELD: rows}

    storage().change(accounts.USERS, username, apply)
    return found.get("row")


def remove(username: str, passkey_id: str, refuse: Any = None) -> dict[str, Any] | None:
    """Remove one of the account's passkeys: the removed passkey, or None when the account has no such passkey.
    `refuse(account after)` names a reason to change nothing (ValueError), judged on the stored account."""
    found: dict[str, dict[str, Any]] = {}

    def apply(user: Document | None) -> Document | None:
        if user is None:
            return None
        rows = of(user)
        keep = [row for row in rows if row.get("id") != passkey_id]
        if len(keep) == len(rows):
            return user
        found["row"] = next(row for row in rows if row.get("id") == passkey_id)
        after = {key: value for key, value in {**user, FIELD: keep or None}.items() if value is not None}
        reason = refuse(after) if refuse is not None else None
        if reason:
            raise ValueError(reason)
        return after

    storage().change(accounts.USERS, username, apply)
    return found.get("row")


# ---------------------------------------------------------------- using a passkey


def find(credential_id: str) -> tuple[str, dict[str, Any]] | None:
    """The account and passkey of a credential id (a panel has few accounts: they are read, not indexed)."""
    if not credential_id or len(credential_id) > 1400:
        return None
    for username, account in accounts.all_users().items():
        for row in of(account):
            if hmac.compare_digest(str(row.get("credential_id", "")), credential_id):
                return username, row
    return None


def authentication_options(rows: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], bytes]:
    """The options for navigator.credentials.get(): user verification required; for signing in on its own no list
    (the browser offers this panel's passkeys), for a second step or a check the account's own passkeys."""
    rp_id, _ = _party()
    options = generate_authentication_options(
        rp_id=rp_id,
        user_verification=UserVerificationRequirement.REQUIRED,
        allow_credentials=_descriptors(rows) if rows else None,
    )
    return json.loads(options_to_json(options)), options.challenge


def verify(challenge: bytes, credential: Any, *, username: str | None = None, ip: str | None = None) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """Check a sign-in or check answer and count the use: (user name, passkey). `username` is the account the ceremony
    was made for (second step, fresh check); without it (signing in on its own) the account comes from the passkey and
    the user handle the browser returned must be that account's. Raises `failed()` for every refusal."""
    rp_id, origin = _party()
    try:
        answer = _credential(credential)
    except PasskeyError:
        raise failed() from None
    raw = answer.get("rawId")
    hit = find(raw) if isinstance(raw, str) else None
    if hit is None or (username is not None and hit[0] != username):
        raise failed()
    owner, row = hit
    account = accounts.get(owner) or {}
    handle = account.get(HANDLE_FIELD)
    if not isinstance(handle, str) or not handle:
        raise failed()
    if username is None:  # on its own: the passkey must name this account
        response = answer.get("response")
        given = response.get("userHandle") if isinstance(response, dict) else None
        try:
            returned = decode(given) if isinstance(given, str) and given else None
        except (binascii.Error, ValueError):
            returned = None
        if returned is None or not hmac.compare_digest(returned, decode(handle)):
            raise failed()
    count = int(row.get("sign_count") or 0)
    try:
        verified = verify_authentication_response(
            credential=answer,
            expected_challenge=challenge,
            expected_rp_id=rp_id,
            expected_origin=origin,
            credential_public_key=decode(str(row["public_key"])),
            credential_current_sign_count=count,
            require_user_verification=True,
        )
    except Exception as error:  # noqa: BLE001 - every refusal is the same answer
        if "sign count" in str(error).lower():
            _possible_copy(owner, row, ip)
        raise failed() from None
    now = time.time()

    def counted(user: Document | None) -> Document:
        rows = of(user)
        if user is None or not any(r.get("id") == row["id"] and int(r.get("sign_count") or 0) == count for r in rows):
            raise failed()  # used by another request between the read and this change, or removed meanwhile
        changed = [
            {**r, "sign_count": int(verified.new_sign_count), "last_used": now,
             "backed_up": bool(verified.credential_backed_up)} if r.get("id") == row["id"] else r
            for r in rows
        ]  # fmt: skip
        return {**user, FIELD: changed}

    storage().change(accounts.USERS, owner, counted)
    return owner, row


def _possible_copy(username: str, row: Mapping[str, Any], ip: str | None) -> None:
    """A sign count that did not go up: the passkey may have been copied. Refused (by the caller) and written down."""

    def mark(user: Document | None) -> Document | None:
        if user is None:
            return None
        rows = [{**r, "count_warning": time.time()} if r.get("id") == row.get("id") else r for r in of(user)]
        return {**user, FIELD: rows}

    storage().change(accounts.USERS, username, mark)
    audit.record(username, ip, "passkey refused: its sign count went backwards (it may have been copied)", ok=False,
                 detail=str(row.get("name") or "")[:100])  # fmt: skip


# ---------------------------------------------------------------- the e-mail when a passkey is added or removed


def _when(at: float, arabic: bool) -> str:
    from sudoo.mail.dates import long_date

    return f"{long_date(at, settings.zone, arabic, settings.mail_arabic_digits)} {settings.timezone}"


def tell_later(username: str, account: Account, change: str, passkey: str, origin: RequestInfo) -> bool:
    """E-mail the account that a passkey was added ("added") or removed ("removed"), in its language, in the
    background: a slow or failing mail server never stops the change. Sent whatever the sign-in e-mail choice is: it
    is about the account's security. True when it was started."""
    from sudoo.mail import mailer

    address = str(account.get("email") or "")
    try:
        if not address or not mailer().ready:
            return False
    except Exception:  # noqa: BLE001 - the e-mail never stops the change
        return False
    arabic = accounts.language(dict(account)) == "ar"

    def run() -> None:
        from sudoo.mail import send
        from sudoo.mail.catalog import details_block
        from sudoo.mail.render import panel_url

        when = _when(origin.at or time.time(), arabic)
        rows = (
            [("الوقت", when), ("العنوان", origin.ip), ("الجهاز", origin.browser), ("مفتاح المرور", passkey)]
            if arabic
            else [("When", when), ("From", origin.ip), ("Device", origin.browser), ("Passkey", passkey)]
        )
        panel = panel_url()
        key = f"passkey_{change}" + ("_ar" if arabic else "")
        try:
            send(
                address,
                key,
                name=account.get("first_name") or username,
                passkey=passkey,
                time=when,
                ip=origin.ip,
                device=origin.browser,
                details=details_block(rows),
                account_link=f"{panel}/account" if panel else "",
            )
        except Exception as error:  # noqa: BLE001 - a mail server that fails is written down, nothing else
            audit.record(username, origin.ip, "passkey e-mail not sent", ok=False, detail=str(error)[:200])

    threading.Thread(target=run, daemon=True, name="passkey-email").start()
    return True
