"""How an encrypted value is written and opened (core/vault.py describes what is kept this way and why).

Apart from vault.py because the SSH command git starts for every connection (repos/git_ssh.py) opens one value and
nothing else: this module needs no settings, whose loading costs far more than the connection itself."""

from __future__ import annotations

import base64

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "enc:v1:"
NONCE_BYTES = 12
KEY_BYTES = 32


class VaultError(Exception):
    """The value cannot be decrypted: it was changed, or belongs to another label or another vault key."""


def open_sealed(key: bytes, token: str, label: str) -> bytes:
    """The bytes encrypted with `key` in `token` for `label`; raises VaultError when it was changed or has another
    label."""
    if not token.startswith(PREFIX):
        raise VaultError("The value is not encrypted.")
    raw = base64.b64decode(token[len(PREFIX) :])
    try:
        return AESGCM(key).decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], label.encode())
    except Exception as error:  # cryptography raises InvalidTag without a message
        raise VaultError(f"Cannot decrypt the value for {label}.") from error
