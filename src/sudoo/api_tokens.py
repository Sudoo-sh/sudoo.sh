"""API tokens: how other systems use the panel's API (/api/v1, see docs/PANEL_API.md).

Each token has a name, a scope and two secrets, both shown once when it is created:

    token            sudoo_<id>_<secret>   sent in "Authorization: Bearer ..."; stored only as a SHA-256 hash
    signing secret   random               signs every request (HMAC-SHA256); stored encrypted with the vault key

Scopes:
    read        list and read instances, jobs and versions (acts as a viewer)
    instances   for connected apps such as the Odoo module: list, create, start, pause, restart, back up, extend and
                delete instances; nothing else (roles.CONNECTED_APP, security.CONNECTED_APP_ENDPOINTS)
    developer   for developers' tools and CI: list and read projects, branches and instances, logs, jobs and caught
                e-mails; start, pause, restart, get new code, update submodules; create and delete development
                instances; never settings, accounts, teams, access, production, restores, domains, off-site copies
                or shells (roles.DEVELOPER_TOKEN, security.DEVELOPER_ENDPOINTS)
    write       everything read allows, plus create, change, run actions on and delete instances (acts as an
                administrator)

A request needs both: the token says who is calling, the signature proves the request was made by the holder of the
signing secret, was not changed on the way, and is new (timestamp within 5 minutes, nonce never seen before). A
token alone, copied from a log or a proxy, is not enough.

MCP is the one exception (web/mcp.py): the programs people connect there cannot sign, so a token that its creator allowed
for MCP ("mcp": true, never by default, chosen once when it is made) is accepted by itself at /mcp and nowhere else.
Every other token needs its signature there too.

A caller may say on whose behalf it calls (X-Sudoo-Acting-For, ACTING_FOR_RE): the value is then signed too, as a
sixth line, so it cannot be added or changed on the way.

Tokens are stored in the panel's storage (collection "api_tokens"). The token secret has 256 bits of randomness, so a fast hash
(SHA-256) is enough; slow password hashing is for secrets people choose.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections.abc import Mapping
from typing import Any

from sudoo import accounts
from sudoo.config import settings
from sudoo.core import vault
from sudoo.core.shared import SharedLock, SharedMap
from sudoo.storage import storage

SCOPES = {
    "read": "Read only",
    "instances": "Instances (connected apps)",
    "developer": "Developer",
    "write": "Read and write",
    "orders.write": "Orders (the store)",
    "support.ask": "AI support (ask and read)",
    "support.read": "AI support (read only)",
}
ACTING_FOR_RE = re.compile(r"^[A-Za-z0-9._@+-]{1,120}$")
TOKEN_RE = re.compile(r"^sudoo_([0-9a-f]{12})_([A-Za-z0-9_-]{43})$")
NAME_RE = re.compile(r"^[A-Za-z0-9 ._-]{3,40}$")
_LOCK = SharedLock("api-tokens")  # a unique name: the check and the new token together, for every process
_NONCES = SharedMap(
    "api_nonces"
)  # nonces seen within the last 2 * the clock skew (API_CLOCK_SKEW_SECONDS), for every process
_LAST_LOCK = threading.Lock()
LAST_USED_EVERY_SECONDS = 60  # "last used" is written at most this often per token, not on every call
_LAST_WRITTEN: dict[str, float] = {}


TOKENS = "api_tokens"
COMMAND_LINE = "command line"  # the maker of a token made on the server itself, which belongs to no account


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _label(token_id: str) -> str:
    return f"api-signing-secret:{token_id}"


def create(name: str, scope: str, created_by: str, mcp: bool = False) -> tuple[str, str]:
    """Create a token; return (token, signing secret). Neither can be shown again. `mcp`: it works at /mcp without a
    signature."""
    if not NAME_RE.match(name):
        raise ValueError("Token names are 3 to 40 letters, digits, spaces, dots, dashes or underscores.")
    if scope not in SCOPES:
        raise ValueError(
            "Choose the scope read, instances, developer, write, orders.write, support.ask or support.read."
        )
    token_id, secret, signing_secret = secrets.token_hex(6), secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with _LOCK:
        if any(record["name"] == name for record in storage().all(TOKENS).values()):
            raise ValueError("A token with this name already exists.")
        storage().put(
            TOKENS,
            token_id,
            {
                "name": name,
                "scope": scope,
                "hash": _digest(secret),
                "signing_secret": vault.encrypt(signing_secret, _label(token_id)),
                "created": time.time(),
                "created_by": created_by,
                "last_used": None,
                "mcp": mcp,
            },
        )
    return f"sudoo_{token_id}_{secret}", signing_secret


def all_tokens() -> list[dict[str, Any]]:
    """Every token without its secrets, newest first."""
    tokens = storage().all(TOKENS)
    public = [
        {"id": token_id, **{key: value for key, value in record.items() if key not in ("hash", "signing_secret")}}
        for token_id, record in tokens.items()
    ]
    return sorted(public, key=lambda record: record["created"], reverse=True)


def revoke(token_id: str) -> str:
    """Delete a token at once; return its name."""
    record = storage().get(TOKENS, token_id)
    if record is None or not storage().delete(TOKENS, token_id):
        raise KeyError(token_id)
    return str(record["name"])


def owner_refusal(record: Mapping[str, Any]) -> str | None:
    """Why the token cannot be used because of the account it belongs to, or None: the account is disabled, or it was
    deleted (a token never outlives its owner). A token made on the server's command line has no account."""
    owner = str(record.get("created_by") or "")
    if not owner or owner == COMMAND_LINE:
        return None
    account = accounts.get(owner)
    if account is None:
        return "The account that owned this API token was deleted. Create a new token."
    if accounts.is_disabled(account):
        return "The account that owns this API token is disabled."
    return None


def usable(token_id: str) -> bool:
    """Whether the token still works: not revoked, and its owner neither disabled nor deleted. A long-lived stream
    checks this now and then."""
    record = storage().get(TOKENS, token_id)
    return record is not None and owner_refusal(record) is None


def string_to_sign(
    timestamp: str, nonce: str, method: str, path: str, body: bytes, acting_for: str | None = None
) -> bytes:
    """What the client signs: timestamp, nonce, method, path with query and the body's SHA-256, one per line; and
    when the request says on whose behalf it is made (X-Sudoo-Acting-For), that value as a sixth line."""
    lines = [timestamp, nonce, method.upper(), path, hashlib.sha256(body).hexdigest()]
    if acting_for is not None:
        lines.append(acting_for)
    return "\n".join(lines).encode()


def sign(signing_secret: str, message: bytes) -> str:
    return "sha256=" + hmac.new(signing_secret.encode(), message, hashlib.sha256).hexdigest()


def _known(authorization: str) -> tuple[str, dict[str, Any]]:
    """(id, record) of the token in an Authorization header; PermissionError when it is not one of ours."""
    match = TOKEN_RE.match(authorization.removeprefix("Bearer ").strip())
    if not match:
        raise PermissionError("Send the API token as: Authorization: Bearer sudoo_...")
    token_id, secret = match.groups()
    with _LOCK:
        record = storage().get(TOKENS, token_id)
    if record is None or not hmac.compare_digest(record["hash"], _digest(secret)):
        raise PermissionError("Unknown or revoked API token.")
    return token_id, record


def verify_for_mcp(authorization: str) -> dict[str, Any]:
    """The record of a token that was allowed for MCP, by the token alone; for /mcp only."""
    token_id, record = _known(authorization)
    if record.get("mcp") is not True:
        raise PermissionError("This API token was not allowed for MCP. Create one that is, on the API tokens page.")
    _mark_used(token_id)
    return {"id": token_id, **record}


def verify(
    authorization: str,
    timestamp: str,
    nonce: str,
    signature: str,
    method: str,
    path: str,
    body: bytes,
    acting_for: str | None = None,
) -> dict[str, Any]:
    """The token's record when the request is authentic; raises PermissionError with the reason otherwise.
    `acting_for` (already checked against ACTING_FOR_RE) is part of what was signed when it is not None."""
    token_id, record = _known(authorization)
    if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > settings.api_clock_skew_seconds:
        raise PermissionError(
            f"X-Sudoo-Timestamp is missing, or more than {settings.api_clock_skew_seconds} seconds away from the "
            "server's clock."
        )
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", nonce):
        raise PermissionError(
            "X-Sudoo-Nonce must be 16 to 64 letters, digits, dashes or underscores, new for each request."
        )
    expected = sign(
        vault.decrypt(record["signing_secret"], _label(token_id)),
        string_to_sign(timestamp, nonce, method, path, body, acting_for),
    )
    if not hmac.compare_digest(expected, signature):
        raise PermissionError("Invalid X-Sudoo-Signature: see docs/PANEL_API.md for what to sign.")
    _remember_nonce(nonce)
    _mark_used(token_id)
    return {"id": token_id, **record}


def _remember_nonce(nonce: str) -> None:
    """Refuse a nonce seen before (a replayed request), by any worker process: checked and recorded in one write.
    Nonces are forgotten once their timestamp would be refused."""
    now = time.time()

    def first_time(seen: dict[str, Any] | None) -> dict[str, Any]:
        if seen is not None:
            raise PermissionError("This request was already received (X-Sudoo-Nonce used before).")
        return {"expires": now + 2 * settings.api_clock_skew_seconds}

    _NONCES.change(nonce, first_time)
    _NONCES.prune()


def _mark_used(token_id: str) -> None:
    """Record when the token was last used, to the minute: a write on every call would serialise all API calls on
    the storage's write lock."""
    now = time.time()
    with _LAST_LOCK:
        if now - _LAST_WRITTEN.get(token_id, 0) < LAST_USED_EVERY_SECONDS:
            return
        _LAST_WRITTEN[token_id] = now
    storage().change(TOKENS, token_id, lambda record: record and {**record, "last_used": now})
