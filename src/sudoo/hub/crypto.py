"""The cryptography the panel shares with the hub (hub.sudoo.sh): signed requests and answers, package signatures,
leases, commands, key endorsements and the server's fingerprint (the formats of the sudoo-hub README).

Signed requests
    Every request to the hub that needs to say which panel sends it carries X-Sudoo-Installation, X-Sudoo-Timestamp,
    X-Sudoo-Nonce and X-Sudoo-Signature, the base64url Ed25519 signature (installation key) of these lines:

        sudoo-hub-request-v1
        <METHOD>
        <path, with ?query when there is one>
        <installation id>
        <timestamp>
        <nonce>
        <SHA-256 of the body, hex>

Signed answers
    Every answer of the hub to a signed request (refusals included) carries
    `Sudoo-Signature: kid=<key id>, ts=<Unix seconds>, sig=<base64url>`, the hub key's Ed25519 signature of:

        sudoo-hub-response-v1
        <METHOD of the request>
        <path of the request, with ?query when there is one>
        <installation id of the request>
        <nonce of the request>
        <HTTP status>
        <ts>
        <SHA-256 of the answer's body, hex (a package download: its X-Sudoo-Package-SHA256)>

Package signatures
    The hub signs "sudoo-plugin-v1\\n<plugin id>\\n<version>\\n<sha256 of the package>" with its Ed25519 key, so a
    signature binds one package to one plugin and one version (an old release cannot be passed off as an update).

Premium packages
    The first-party premium packages (premium/) are signed with a separate premium key, never a hub key, over
    "sudoo-premium-v1\\n<id>\\n<version>\\n<sha256>\\n<python tag>\\n<platform>", so a marketplace signature can never
    pass as a premium one. Each download carries a binding to this server: the canonical JSON of {v, kind, server_id,
    hardware_fingerprint, package_id, version, sha256, iat, exp}, signed by a premium binding key (never the key
    that signs packages: premium/keys.py) over "sudoo-premium-binding-v1\\n" + that JSON.

Leases
    A heartbeat answers with a lease: a JWT signed by the hub key (alg EdDSA, kid = key id), for this installation
    (aud "sudoo-panel:<id>"), valid 72 hours. It says the standing of each reported plugin, the licence dates of
    the paid ones (with `run_until`, when the plugin must stop without a newer lease), the commands not acknowledged
    yet and the flags. Only the signed claims are trusted, never the plain JSON next to it.

Commands
    Each command is signed on its own: "sudoo-hub-command-v1\n<id>\n<installation id>\n<kind>\n<issued_at>\n<SHA-256 of
    the payload as canonical JSON (sorted keys, no spaces, UTF-8)>".

Key endorsements
    A new hub key is trusted only when the key active before it signed "sudoo-hub-key-v1\n<key id>\n<public key>\n
    <not_before, Unix seconds>" and that key is already trusted (and not revoked).

Fingerprint
    SHA-256 (hex) of "sudoo-fingerprint-v1\n<installation public key>\n<machine id>\n<primary MAC>".

Server fingerprint
    SHA-256 (hex) of "sudoo-server-v1\n<machine id>\n<primary MAC>": no installation key, so a reinstall on the same
    server gives the same value. Sent only when the machine id or the MAC is known.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from sudoo.config import settings

REQUEST_DOMAIN = "sudoo-hub-request-v1"
RESPONSE_DOMAIN = "sudoo-hub-response-v1"
COMMAND_DOMAIN = "sudoo-hub-command-v1"
KEY_DOMAIN = "sudoo-hub-key-v1"
FINGERPRINT_DOMAIN = "sudoo-fingerprint-v1"
SERVER_DOMAIN = "sudoo-server-v1"
RESPONSE_HEADER = "Sudoo-Signature"
PACKAGE_DOMAIN = b"sudoo-plugin-v1"
PREMIUM_DOMAIN = b"sudoo-premium-v1"
BINDING_DOMAIN = b"sudoo-premium-binding-v1"
BINDING_KIND = "sudoo-premium-binding"
PREMIUM_KEY_DOMAIN = "sudoo-premium-key-v1"
PREMIUM_BINDING_KEY_DOMAIN = "sudoo-premium-binding-key-v1"
LEASE_TYPE = "sudoo-lease+jwt"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class LeaseError(ValueError):
    """The lease is not valid: wrong signature, wrong installation, expired, or not a lease at all."""


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def from_b64url(text: str) -> bytes:
    """Decode base64url with or without padding; ValueError when it is not base64url."""
    if not text or not re.fullmatch(r"[A-Za-z0-9_=-]+", text):
        raise ValueError("not base64url")
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as error:
        raise ValueError("not base64url") from error


def public_key_b64url(key: Ed25519PublicKey) -> str:
    return b64url(key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def public_key_from_b64url(text: str) -> Ed25519PublicKey:
    raw = from_b64url(text)
    if len(raw) != 32:
        raise ValueError("an Ed25519 public key is 32 bytes")
    return Ed25519PublicKey.from_public_bytes(raw)


def key_id(key: Ed25519PublicKey) -> str:
    """The hub's name for a public key: the first 16 hex digits of the SHA-256 of its raw bytes."""
    raw = key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()[:16]


def private_key_bytes(key: Ed25519PrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())


def verify(key: Ed25519PublicKey, signature: bytes, message: bytes) -> bool:
    if len(signature) != 64:
        return False
    try:
        key.verify(signature, message)
    except InvalidSignature:
        return False
    return True


# ---------------------------------------------------------------- signed requests


def request_message(
    method: str, path_with_query: str, installation_id: str, timestamp: int, nonce: str, body: bytes
) -> bytes:
    lines = (
        REQUEST_DOMAIN,
        method.upper(),
        path_with_query,
        installation_id,
        str(timestamp),
        nonce,
        hashlib.sha256(body).hexdigest(),
    )
    return "\n".join(lines).encode()


def signed_headers(
    key: Ed25519PrivateKey, installation_id: str, method: str, path_with_query: str, body: bytes, timestamp: int
) -> dict[str, str]:
    """The four headers that prove this panel sent the request (a new nonce every time)."""
    nonce = secrets.token_urlsafe(24)
    signature = key.sign(request_message(method, path_with_query, installation_id, timestamp, nonce, body))
    return {
        "X-Sudoo-Installation": installation_id,
        "X-Sudoo-Timestamp": str(timestamp),
        "X-Sudoo-Nonce": nonce,
        "X-Sudoo-Signature": b64url(signature),
    }


# ---------------------------------------------------------------- signed answers


def response_message(
    method: str, path_with_query: str, installation_id: str, nonce: str, status: int, timestamp: int, body_sha256: str
) -> bytes:
    lines = (
        RESPONSE_DOMAIN,
        method.upper(),
        path_with_query,
        installation_id,
        nonce,
        str(status),
        str(timestamp),
        body_sha256,
    )
    return "\n".join(lines).encode()


def parse_response_signature(header: str) -> tuple[str, int, bytes] | None:
    """(key id, ts, signature) of a Sudoo-Signature header, or None when it is malformed."""
    parts: dict[str, str] = {}
    for item in header.split(","):
        name, _, value = item.strip().partition("=")
        parts[name] = value
    try:
        timestamp = parts["ts"]
        if not timestamp.isdigit() or len(timestamp) > 12:
            return None
        signature = from_b64url(parts["sig"])
        if not re.fullmatch(r"[0-9a-f]{16}", parts["kid"]):
            return None
        return parts["kid"], int(timestamp), signature
    except (KeyError, ValueError):
        return None


class AnswerError(ValueError):
    """An answer of the hub that the panel must not believe: unsigned, badly signed, too old, or by a key it does
    not accept. `unknown_key` is set when only the key was unknown (fetching the hub's keys may help)."""

    def __init__(self, message: str, unknown_key: str | None = None) -> None:
        super().__init__(message)
        self.unknown_key = unknown_key


def verify_answer(
    keys: dict[str, Ed25519PublicKey],
    header: str | None,
    *,
    method: str,
    path_with_query: str,
    installation_id: str,
    nonce: str,
    status: int,
    body_sha256: str,
    now: float,
) -> str:
    """Check the Sudoo-Signature of one answer; returns the key id, raises AnswerError."""
    parsed = parse_response_signature(header or "")
    if parsed is None:
        raise AnswerError("the answer is not signed")
    kid, timestamp, signature = parsed
    if abs(timestamp - now) > settings.hub_answer_skew_seconds:
        raise AnswerError(
            f"the answer's time is more than {settings.hub_answer_skew_seconds} seconds from this server's clock "
            "(check the clock)"
        )
    key = keys.get(kid)
    if key is None:
        raise AnswerError("the answer is signed with a key this panel does not accept", unknown_key=kid)
    message = response_message(method, path_with_query, installation_id, nonce, status, timestamp, body_sha256)
    if not verify(key, signature, message):
        raise AnswerError("the answer's signature is not valid")
    return kid


# ---------------------------------------------------------------- commands and keys


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def command_message(command_id: str, installation_id: str, kind: str, issued_at: int, payload: Any) -> bytes:
    lines = (
        COMMAND_DOMAIN,
        command_id,
        installation_id,
        kind,
        str(issued_at),
        hashlib.sha256(canonical_json(payload)).hexdigest(),
    )
    return "\n".join(lines).encode()


def endorsement_message(key_id: str, public_key: str, not_before: int) -> bytes:
    return "\n".join((KEY_DOMAIN, key_id, public_key, str(not_before))).encode()


def premium_endorsement_message(key_id: str, public_key: str, not_before: int) -> bytes:
    """What the previous premium key signs to endorse a new one (GET /api/v1/premium/keys)."""
    return "\n".join((PREMIUM_KEY_DOMAIN, key_id, public_key, str(not_before))).encode()


def premium_binding_endorsement_message(key_id: str, public_key: str, not_before: int) -> bytes:
    """What a premium release key signs to endorse a binding key (listed with "role": "binding")."""
    return "\n".join((PREMIUM_BINDING_KEY_DOMAIN, key_id, public_key, str(not_before))).encode()


def fingerprint(public_key: str, machine_id: str, mac: str) -> str:
    """The hardware fingerprint the hub keeps (as a keyed digest): installation key, machine id and primary MAC."""
    return hashlib.sha256("\n".join((FINGERPRINT_DOMAIN, public_key, machine_id, mac)).encode()).hexdigest()


def server_fingerprint(machine_id: str, mac: str) -> str | None:
    """The key-independent server fingerprint (what the hub's server history uses to see a server again after a
    reinstall): machine id and primary MAC, never the installation key. None when both are empty, so servers
    without either never look like one server."""
    if not machine_id and not mac:
        return None
    return hashlib.sha256("\n".join((SERVER_DOMAIN, machine_id, mac)).encode()).hexdigest()


# ---------------------------------------------------------------- packages


def package_statement(plugin_id: str, version: str, sha256: str) -> bytes:
    """What the hub signs for a package (the same format as hub.signing.signing_message)."""
    if not SHA256_RE.match(sha256):
        raise ValueError("sha256 must be 64 lower-case hex digits")
    if not plugin_id or not version or any(c in plugin_id + version for c in "\n\r\0"):
        raise ValueError("plugin id and version must be single-line and not empty")
    return b"\n".join((PACKAGE_DOMAIN, plugin_id.encode(), version.encode(), sha256.encode()))


def verify_package(key: Ed25519PublicKey, plugin_id: str, version: str, sha256: str, signature: str) -> bool:
    """True only when `signature` is the hub's signature of a package with this SHA-256 as this plugin and
    version."""
    try:
        raw = from_b64url(signature)
        message = package_statement(plugin_id, version, sha256)
    except ValueError:
        return False
    return verify(key, raw, message)


def premium_statement(package_id: str, version: str, sha256: str, python_tag: str, platform: str) -> bytes:
    """What the premium key signs for a premium package: one package, one version, one build."""
    if not SHA256_RE.match(sha256):
        raise ValueError("sha256 must be 64 lower-case hex digits")
    parts = (package_id, version, python_tag, platform)
    if not all(parts) or any(c in "".join(parts) for c in "\n\r\0"):
        raise ValueError("id, version, python tag and platform must be single-line and not empty")
    return b"\n".join((PREMIUM_DOMAIN, *(p.encode() for p in (package_id, version, sha256, python_tag, platform))))


def verify_premium_package(
    key: Ed25519PublicKey, package_id: str, version: str, sha256: str, python_tag: str, platform: str, signature: str
) -> bool:
    """True only when `signature` is the premium key's signature of this package, version and build."""
    try:
        raw = from_b64url(signature)
        message = premium_statement(package_id, version, sha256, python_tag, platform)
    except ValueError:
        return False
    return verify(key, raw, message)


def binding_message(binding_json: bytes) -> bytes:
    return BINDING_DOMAIN + b"\n" + binding_json


def read_binding(encoded: str, signature: str, key: Ed25519PublicKey) -> dict[str, Any]:
    """The binding a premium download carries, once its signature verifies; ValueError otherwise. The JSON must be
    canonical (what was signed is exactly what is read)."""
    raw = from_b64url(encoded)
    if not verify(key, from_b64url(signature), binding_message(raw)):
        raise ValueError("the binding's signature is not valid")
    try:
        binding = json.loads(raw)
    except ValueError:
        raise ValueError("the binding is not JSON") from None
    if not isinstance(binding, dict) or canonical_json(binding) != raw:
        raise ValueError("the binding is not canonical JSON")
    if binding.get("kind") != BINDING_KIND or binding.get("v") != 1:
        raise ValueError("not a premium binding")
    for name in ("server_id", "hardware_fingerprint", "package_id", "version", "sha256"):
        if not isinstance(binding.get(name), str) or not binding[name]:
            raise ValueError(f"the binding has no {name}")
    for name in ("iat", "exp"):
        if not isinstance(binding.get(name), int) or isinstance(binding.get(name), bool):
            raise ValueError(f"the binding has no {name}")
    return binding


# ---------------------------------------------------------------- leases


@dataclass(frozen=True)
class Lease:
    token: str
    claims: dict[str, Any]

    @property
    def issued_at(self) -> int:
        return int(self.claims["iat"])

    @property
    def expires_at(self) -> int:
        return int(self.claims["exp"])

    @property
    def plugins(self) -> dict[str, str]:
        """Standing of each reported plugin: free, licensed, grace, expired, unlicensed or unknown."""
        value = self.claims.get("plugins") or {}
        return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}

    @property
    def licences(self) -> dict[str, dict[str, Any]]:
        """For each paid plugin with a licence: {"state", "expires_at", "grace_until", "run_until", "perpetual"}
        (Unix seconds or None; run_until: when the plugin must stop unless a newer lease arrives)."""
        value = self.claims.get("licenses") or {}
        if not isinstance(value, dict):
            return {}
        result: dict[str, dict[str, Any]] = {}
        for plugin_id, item in value.items():
            if isinstance(item, dict):
                result[str(plugin_id)] = {
                    "state": str(item.get("state") or ""),
                    "expires_at": _int_or_none(item.get("expires_at")),
                    "grace_until": _int_or_none(item.get("grace_until")),
                    "run_until": _int_or_none(item.get("run_until")),
                    "perpetual": item.get("perpetual") is True,
                }
        return result

    @property
    def flags(self) -> list[str]:
        """Why licences are withheld: ["fingerprint_mismatch"] for a server that reported from another machine."""
        value = self.claims.get("flags") or []
        return [str(flag) for flag in value] if isinstance(value, list) else []


def _int_or_none(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def read_lease(token: str, keys: dict[str, Ed25519PublicKey], issuer: str, installation_id: str, now: float) -> Lease:
    """Verify a lease with the pinned hub keys (by kid) and check what it is for; raises LeaseError."""
    parts = token.split(".")
    if len(parts) != 3:
        raise LeaseError("not a JWT")
    try:
        header = json.loads(from_b64url(parts[0]))
        claims = json.loads(from_b64url(parts[1]))
        signature = from_b64url(parts[2])
    except ValueError as error:
        raise LeaseError("not a JWT") from error
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise LeaseError("not a JWT")
    if header.get("alg") != "EdDSA":  # never "none", never an HMAC algorithm with the public key as secret
        raise LeaseError("the lease is not signed with Ed25519")
    if header.get("typ") not in (None, LEASE_TYPE):
        raise LeaseError("not a lease")
    key = keys.get(str(header.get("kid")))
    if key is None:
        raise LeaseError("the lease is signed with a key this panel does not trust")
    if not verify(key, signature, f"{parts[0]}.{parts[1]}".encode()):
        raise LeaseError("the lease signature is not valid")
    for claim in ("iat", "exp", "iss", "aud", "sub"):
        if claim not in claims:
            raise LeaseError(f"the lease has no {claim}")
    if str(claims["iss"]).rstrip("/") != issuer.rstrip("/"):
        raise LeaseError("the lease comes from another hub")
    audience = claims["aud"] if isinstance(claims["aud"], list) else [claims["aud"]]
    if f"sudoo-panel:{installation_id}" not in audience or str(claims["sub"]) != installation_id:
        raise LeaseError("the lease is for another installation")
    try:
        expires, not_before = float(claims["exp"]), float(claims["nbf"] if "nbf" in claims else claims["iat"])
    except (TypeError, ValueError) as error:
        raise LeaseError("the lease has wrong dates") from error
    if expires <= now:
        raise LeaseError("the lease has expired")
    if not_before > now + 300:
        raise LeaseError("the lease is not valid yet (check the server's clock)")
    return Lease(token, claims)
