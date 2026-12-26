"""Encryption of a copy before it leaves the panel: AES-256-GCM in pieces, so a file of any size is encrypted and
decrypted without being held in memory, and any change, reordering or cut is noticed.

    file    MAGIC (8 bytes) | prefix (8 random bytes) | piece | piece | ...
    piece   length of the encrypted piece (4 bytes, big-endian) | last (1 byte: 1 for the last piece, else 0) |
            the encrypted piece (the plain piece + its 16-byte tag)

Each piece is encrypted with the nonce prefix + its number (4 bytes) and authenticated together with MAGIC, its number
whether it is the last one and the name of the backup: a piece moved, a piece missing at the end (no "last" piece), anything after the last
piece, another backup's copy under this name, or a change anywhere makes unseal() fail. Copies made before the name was
part of it start with MAGIC_UNNAMED and are read as before. A file always has at least one piece (an empty one for an empty file).
"""

from __future__ import annotations

import os
import struct
from typing import IO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"SUDOOBK2"  # the pieces are authenticated with the name of the backup
MAGIC_UNNAMED = b"SUDOOBK1"  # copies made before that
CHUNK = 1024 * 1024
_TAG = 16
_HEAD = struct.Struct(">IB")


class SealError(Exception):
    """The file is not one this panel sealed with this key, or it was changed or cut."""


def _aad(magic: bytes, name: str, index: int, last: bool) -> bytes:
    bound = name.encode() if magic == MAGIC else b""
    return magic + struct.pack(">IB", index, int(last)) + bound


def seal(source: IO[bytes], target: IO[bytes], key: bytes, name: str, chunk: int = CHUNK) -> None:
    """Encrypt `source`, the backup file `name`, into `target` with the 32-byte `key`."""
    cipher = AESGCM(key)
    prefix = os.urandom(8)
    target.write(MAGIC + prefix)
    index, piece = 0, source.read(chunk)
    while True:
        following = source.read(chunk) if piece else b""
        last = not following
        encrypted = cipher.encrypt(prefix + struct.pack(">I", index), piece, _aad(MAGIC, name, index, last))
        target.write(_HEAD.pack(len(encrypted), int(last)) + encrypted)
        if last:
            return
        index, piece = index + 1, following


def unseal(source: IO[bytes], target: IO[bytes], key: bytes, name: str) -> None:
    """Decrypt `source` (made by seal for the backup file `name`) into `target`; raise SealError when it is not intact,
    or was made for another file."""
    cipher = AESGCM(key)
    head = source.read(len(MAGIC) + 8)
    magic = head[: len(MAGIC)]
    if len(head) != len(MAGIC) + 8 or magic not in (MAGIC, MAGIC_UNNAMED):
        raise SealError("This is not an encrypted copy made by this panel.")
    prefix, index = head[len(MAGIC) :], 0
    while True:
        raw = source.read(_HEAD.size)
        if len(raw) != _HEAD.size:
            raise SealError("The encrypted copy is incomplete.")
        size, last = _HEAD.unpack(raw)
        if size < _TAG or size > CHUNK * 64 + _TAG or last not in (0, 1):
            raise SealError("The encrypted copy is damaged.")
        encrypted = source.read(size)
        if len(encrypted) != size:
            raise SealError("The encrypted copy is incomplete.")
        try:
            aad = _aad(magic, name, index, bool(last))
            target.write(cipher.decrypt(prefix + struct.pack(">I", index), encrypted, aad))
        except InvalidTag as error:
            raise SealError(
                "The encrypted copy was changed, or it was made with another key or for another file."
            ) from error
        if last:
            if source.read(1):
                raise SealError("The encrypted copy has data after its end.")
            return
        index += 1
