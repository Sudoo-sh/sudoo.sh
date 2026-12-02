"""Pseudonyms for the topology: the same name gives the same short id on this panel, and nothing outside it.

An id is HMAC-SHA256 of the thing's kind and real name under a random key that never leaves the panel (kept in the
panel's storage, collection "topology"), cut to 10 hexadecimal characters and prefixed with the kind's letter:
n- (node), p- (project), i- (instance), g- (compose project or namespace). Sudoo.sh can follow one instance from
one snapshot to the next (its rates over time), but cannot tell its name, nor match it with another panel's.
Forgetting the key (`forget()`, done when sharing is switched off) makes every later id different.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from sudoo.storage import storage

COLLECTION = "topology"
PREFIXES = {"node": "n", "project": "p", "instance": "i", "group": "g"}
LENGTH = 10


def _valid(found: dict | None) -> bool:
    return found is not None and len(str((found or {}).get("value") or "")) == 64


def _key() -> bytes:
    """The key as stored now: another worker process may have made it (the first pseudonym) or dropped it (forget),
    and this process cannot hear of it, so it is not kept here. Made in one atomic change: two processes at the first
    pseudonym end with one key."""
    found = storage().get(COLLECTION, "key")
    if not _valid(found):
        found = storage().change(
            COLLECTION, "key", lambda current: current if _valid(current) else {"value": secrets.token_hex(32)}
        )
    return bytes.fromhex(str((found or {})["value"]))


def pseudonym(kind: str, name: str) -> str:
    """The short, stable id of a node, project, instance or group by its real name."""
    digest = hmac.new(_key(), f"{kind}\0{name}".encode(), hashlib.sha256).hexdigest()
    return f"{PREFIXES[kind]}-{digest[:LENGTH]}"


def has_key() -> bool:
    """Whether a pseudonym key is kept (it is made at the first pseudonym, so not before something is shared)."""
    return storage().get(COLLECTION, "key") is not None


def forget() -> None:
    """Drop the key: ids made from now on differ from every earlier one."""
    storage().delete(COLLECTION, "key")
