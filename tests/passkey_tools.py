"""A software WebAuthn authenticator for the passkey tests: ES256, attestation "none", a discoverable credential. It
answers the options of navigator.credentials.create() and .get() the way a browser and an authenticator would."""

from __future__ import annotations

import hashlib
import json
import os
import struct
from typing import Any

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

RP_ID = "panel.example.com"
ORIGIN = "https://panel.example.com"
UP, UV, AT = 0x01, 0x04, 0x40


class SoftwareAuthenticator:
    """`origin` is what the (software) browser writes in the client data, `rp_id` overrides the options' RP id in the
    authenticator data, `verifies` whether the person was verified (PIN or fingerprint), `counts` whether the sign
    count goes up (many synced passkeys report 0 every time)."""

    def __init__(
        self, *, origin: str = ORIGIN, rp_id: str | None = None, verifies: bool = True, counts: bool = True
    ) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(16)
        self.origin = origin
        self.rp_id = rp_id
        self.verifies = verifies
        self.counts = counts
        self.counter = 0
        self.user_handle: bytes | None = None

    @property
    def cid(self) -> str:
        return bytes_to_base64url(self.credential_id)

    def _cose(self) -> bytes:
        numbers = self.key.public_key().public_numbers()
        return cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32, "big"), -3: numbers.y.to_bytes(32, "big")})

    def _flags(self, extra: int = 0) -> int:
        return UP | (UV if self.verifies else 0) | extra

    def _client(self, kind: str, challenge: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False}).encode()

    def create(self, options: dict[str, Any]) -> dict[str, Any]:
        rp_hash = hashlib.sha256((self.rp_id or options["rp"]["id"]).encode()).digest()
        self.user_handle = base64url_to_bytes(options["user"]["id"])
        data = (
            rp_hash
            + bytes([self._flags(AT)])
            + struct.pack(">I", 0)
            + bytes(16)
            + struct.pack(">H", len(self.credential_id))
            + self.credential_id
            + self._cose()
        )
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": data})
        return {
            "id": self.cid,
            "rawId": self.cid,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(self._client("webauthn.create", options["challenge"])),
                "attestationObject": bytes_to_base64url(attestation),
                "transports": ["internal"],
            },
        }

    def get(self, options: dict[str, Any], *, handle: bytes | None = None) -> dict[str, Any]:
        rp_hash = hashlib.sha256((self.rp_id or options["rpId"]).encode()).digest()
        if self.counts:
            self.counter += 1
        data = rp_hash + bytes([self._flags()]) + struct.pack(">I", self.counter)
        client = self._client("webauthn.get", options["challenge"])
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        response: dict[str, Any] = {
            "clientDataJSON": bytes_to_base64url(client),
            "authenticatorData": bytes_to_base64url(data),
            "signature": bytes_to_base64url(signature),
        }
        given = handle if handle is not None else self.user_handle
        if given is not None:
            response["userHandle"] = bytes_to_base64url(given)
        return {"id": self.cid, "rawId": self.cid, "type": "public-key", "response": response}
