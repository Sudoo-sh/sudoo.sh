"""Instant updates: a repository's own webhook tells the panel about its pushes, set up on the Code access page.

Each repository gets its own address (<panel address>/hooks/push/<random id>) and its own random secret. The secret is
shown once and kept encrypted; it can be replaced or removed. It works as soon as it is set up, whatever
UPDATE_TRIGGERS says, and next to the other ways (github_webhook.py, github_app.py): a push told twice is handled once.

What a message must pass, in this order: the sender's rate (PUSH_MESSAGES_PER_MINUTE), its size (PUSH_MESSAGE_MAX_KB),
the signature with the secret of the address it came to (HMAC-SHA256, compared in constant time), and that it is about
the repository the secret belongs to: one repository's secret never triggers another. A message handled already, or
older than handled messages are remembered (deliveries.py), does nothing. Then pushes, and branches created or deleted,
are handled as the GitHub App's are; a deletion only once the repository itself shows that the branch is gone.

A burst: a push refused only by the sender's rate is still answered 429 and not read, but when its signature is right the
repository is looked at once, PUSH_LOOK_AGAIN_SECONDS later, so the last push of a burst is not missed. While that look is
due no further signature is checked, and in all at most PUSH_LOOK_AGAIN_CEILING times the rate per repository and
minute are, never more than MOST_EXAMINED.

A refusal says why on the page, by a code (never the message, its signature or the secret), and nothing of it is logged.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, NoReturn
from urllib.parse import parse_qs

from flask import Blueprint, Response, abort, jsonify, request
from werkzeug.exceptions import RequestEntityTooLarge

from sudoo import limits
from sudoo.config import settings
from sudoo.core import jobs, vault
from sudoo.instances import app_updates, store
from sudoo.repos import github, readings
from sudoo.repos.gitrepo import origin_url
from sudoo.storage import Document, storage
from sudoo.triggers import arrivals, deliveries, polling
from sudoo.triggers.github_webhook import GitHubWebhook

COLLECTION = "push_channels"
PATH = "/hooks/push/"
REFUSALS = ("signature", "repository", "too_large", "too_old", "unreadable", "too_many", "branch_exists")
FAILING = ("signature", "repository", "too_large", "unreadable")  # the webhook is set up wrongly: every message fails
_SAME_REFUSAL_SECONDS = 60  # the same refusal is written again after this long at the earliest
MOST_EXAMINED = 5000  # refused messages examined a minute for one repository, whatever the settings say
_looking: set[str] = set()  # repositories that are looked at again soon (_look_again)
_looking_lock = threading.Lock()
_NOBODY = secrets.token_bytes(32)  # checked against for an unknown address, so it answers as slowly as a known one


# ---------------------------------------------------------------- the repositories' secrets


def _label(rid: str) -> str:
    return f"push-secret:{rid}"


def get(rid: str) -> Document | None:
    return storage().get(COLLECTION, rid)


def everything() -> dict[str, Document]:
    return storage().all(COLLECTION)


def create(rid: str, spelling: str, base: str, user: str) -> str | None:
    """Set up Instant updates for `rid` at the panel address `base`; returns the secret, or None when they are
    set up already."""
    secret = secrets.token_hex(32)
    made: list[bool] = []

    def apply(doc: Document | None) -> Document:
        if doc is not None:
            return doc
        made.append(True)
        return {
            "id": secrets.token_hex(16),
            "repository": spelling,
            "secret": vault.encrypt(secret, _label(rid)),
            "base": base,
            "created": time.time(),
            "created_by": user,
        }

    storage().change(COLLECTION, rid, apply)
    return secret if made else None


def rotate(rid: str, base: str) -> str | None:
    """A new secret for `rid`: the old one stops working at once, and messages must be proven again. None when
    Instant updates are not set up."""
    secret = secrets.token_hex(32)
    found: list[bool] = []

    def apply(doc: Document | None) -> Document | None:
        if doc is None:
            return None
        found.append(True)
        kept = {k: doc[k] for k in ("id", "repository", "created", "created_by")}
        return {**kept, "secret": vault.encrypt(secret, _label(rid)), "base": base, "rotated": time.time()}

    storage().change(COLLECTION, rid, apply)
    _unproven(rid)
    return secret if found else None


def remove(rid: str) -> bool:
    removed = storage().delete(COLLECTION, rid)
    _unproven(rid)
    return removed


def _unproven(rid: str) -> None:
    if (arrivals.get(rid) or {}).get("via") == arrivals.REPOSITORY:
        arrivals.forget(rid)


def _record(rid: str, **facts: Any) -> None:
    storage().change(COLLECTION, rid, lambda doc: None if doc is None else {**doc, **facts})


# ---------------------------------------------------------------- receiving


class RepositoryMessages(GitHubWebhook):
    """Receives one repository's messages at /hooks/push/<id>."""

    endpoint = "push_messages"
    via = arrivals.REPOSITORY

    def __init__(self) -> None:
        self._request_update = None

    def blueprint(self) -> Blueprint:
        hooks = Blueprint(self.endpoint, __name__)
        hooks.add_url_rule(f"{PATH}<channel>", "receive", self.receive_for, methods=["POST"])
        return hooks

    def receive_for(self, channel: str) -> Response:
        rid, doc = next(
            ((r, d) for r, d in everything().items() if hmac.compare_digest(str(d["id"]).encode(), channel.encode())),
            ("", None),
        )
        self._within_rate(rid, doc)
        body = self._body(rid)
        if not self._signed(rid, doc, body) or doc is None:
            self._refuse(rid, "signature", 401, "Invalid signature: check the secret.")
        payload = self._payload(rid, body)
        about = payload.get("repository")
        if not isinstance(about, dict) or str(about.get("full_name", "")).lower() != rid:
            self._refuse(rid, "repository", 403, "This secret belongs to another repository.")
        event = request.headers.get("X-GitHub-Event", "")
        now = time.time()
        _record(rid, ok_at=now, repository=str(about["full_name"]))  # as GitHub itself writes it
        github.learn_spelling(str(about["full_name"]))
        if event == "ping":
            return jsonify(ok=True, message="Message received. Pushes will update the matching instances.")
        if event != "push" and not (event in ("create", "delete") and payload.get("ref_type") == "branch"):
            return jsonify(ok=True, message=f"Ignored the {event[:40] or 'unknown'} event.")
        if now - _pushed_at(about, now) > deliveries.KEEP_SECONDS:
            self._refuse(rid, "too_old", 409, "This message is too old.")
        keys = deliveries.keys_of(request.headers.get("X-GitHub-Delivery"), event, payload)
        # the delivery's id is not signed: the signed message itself is what may not come twice
        keys.append(f"body:{rid}:{hashlib.sha256(body).hexdigest()}")
        return deliveries.once(
            keys,
            lambda: self._handle(rid, event, payload),
            lambda: jsonify(ok=True, duplicate=True, message="Delivered already: it was handled once."),
        )

    def _handle(self, rid: str, event: str, payload: dict[str, Any]) -> Response:
        from sudoo import triggers  # late: the package imports this module's neighbours

        self._request_update = triggers.request_update
        branch = str(payload.get("ref", "")).removeprefix("refs/heads/")
        if (event == "delete" or payload.get("deleted")) and not branch.startswith("refs/"):
            # an instance may be archived or deleted for this: only when the repository says the same
            found, _, error = github.heads(f"https://github.com/{rid}")
            if error or not found:
                arrivals.forget(rid)  # read at the next check, which handles the deletion
                return jsonify(ok=True, message="The deletion is handled at the next check of the repository.")
            if branch in found:
                self._refuse(rid, "branch_exists", 409, "The branch still exists.")
        if event == "push":
            answer = self.push(payload)
            if branch.startswith("refs/"):  # a tag
                return answer
            if payload.get("deleted") or payload.get("created"):
                self._mark(rid, branch, gone=bool(payload.get("deleted")))
            _record(rid, last_push={"at": time.time(), "branch": branch[:255]})
            return answer
        return self.branch_event(event, payload)

    def _mark(self, rid: str, branch: str, gone: bool) -> None:
        from sudoo.core.state import STATE

        for name in self.instances_following(rid, branch):
            STATE.update(name, branch_missing=gone)

    @staticmethod
    def _signed(rid: str, doc: Document | None, body: bytes) -> bool:
        secret = vault.decrypt(doc["secret"], _label(rid)).encode() if doc else _NOBODY
        expected = "sha256=" + hmac.new(secret, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected.encode(), request.headers.get("X-Hub-Signature-256", "").encode())

    @staticmethod
    def _within_rate(rid: str, doc: Document | None) -> None:
        from sudoo.web.security import client_ip  # late: web/ imports the triggers

        limit = int(settings.push_messages_per_minute)
        if limit and not limits.limiter().hit(f"push:{rid or '-'}:{client_ip()}", limit).allowed:
            RepositoryMessages._refused_by_rate(rid, doc, limit)
            RepositoryMessages._refuse(rid, "too_many", 429, "Too many messages. Try again in a minute.")

    @staticmethod
    def _refused_by_rate(rid: str, doc: Document | None, limit: int) -> None:
        """Look at the repository soon when this refused message is a signed push. Cheap answers come first: nothing is
        read for an unknown address, for another event, while a look is due, or above the ceiling."""
        if doc is None or rid in _looking or request.headers.get("X-GitHub-Event") != "push":
            return
        most = min(limit * (int(settings.push_look_again_ceiling) - 1), MOST_EXAMINED)
        if most < 1 or not limits.limiter().hit(f"push-refused:{rid}", most).allowed:
            return
        if not RepositoryMessages._signed(rid, doc, RepositoryMessages._body(rid)):
            return
        with _looking_lock:
            if rid in _looking:
                return
            _looking.add(rid)
        later(settings.push_look_again_seconds, lambda: _look_again(rid))

    @staticmethod
    def _body(rid: str) -> bytes:
        request.max_content_length = int(settings.push_message_max_kb) * 1024
        try:
            return request.get_data()
        except RequestEntityTooLarge:
            RepositoryMessages._refuse(rid, "too_large", 413, "The message is too large.")

    @staticmethod
    def _payload(rid: str, body: bytes) -> dict[str, Any]:
        """The message, sent as JSON or in the form field "payload" (the other content type a webhook can have)."""
        try:
            text = body.decode()
            if request.mimetype == "application/x-www-form-urlencoded":
                text = parse_qs(text)["payload"][0]
            found = json.loads(text)
        except (ValueError, KeyError, RecursionError):
            found = None
        if not isinstance(found, dict):
            RepositoryMessages._refuse(rid, "unreadable", 400, "The message cannot be read.")
        return found

    @staticmethod
    def _refuse(rid: str, reason: str, status: int, message: str) -> NoReturn:
        """Answer `status`, and remember why for the page. Anyone who knows the address can cause this, so only the
        reason's code is kept, and a repeated one is not written again at once."""
        before = (get(rid) or {}).get("refused") or {} if rid else {}
        if rid and (before.get("reason") != reason or time.time() - before.get("at", 0) > _SAME_REFUSAL_SECONDS):
            _record(rid, refused={"at": time.time(), "reason": reason})
            if reason in FAILING:
                arrivals.doubt(rid, arrivals.REPOSITORY)
        abort(status, message)


def later(seconds: float, fn: Callable[[], None]) -> None:
    """Run `fn` in `seconds` (tests run it themselves)."""
    timer = threading.Timer(seconds, fn)
    timer.daemon = True
    timer.start()


def _look_again(rid: str) -> None:
    """Read the repository once and update the instances whose branch has new code, as the regular check does. One
    that is busy cannot be looked at now: its repository is looked at again later."""
    from sudoo import triggers  # late: the package imports this module's neighbours

    with _looking_lock:
        _looking.discard(rid)  # a push refused from here on asks for another look
    checks, busy = polling.Polling(settings), False
    arrivals.read_next(rid)
    with readings.since(time.monotonic()):
        apps = set(app_updates.following(rid))
        for name in store.names():
            try:
                if name not in apps and github.repo_id(origin_url(store.addons_dir(name))) != rid:
                    continue
                if jobs.unfinished(name):
                    busy = True
                elif checks.idle_and_new(name):
                    triggers.request_update(name, "new code on GitHub")
            except Exception:  # noqa: BLE001 - one instance's trouble never stops the others' updates
                logging.getLogger(__name__).exception("looking again at the code of %s failed", name)
    if not busy or get(rid) is None:
        return
    with _looking_lock:
        if rid in _looking:
            return
        _looking.add(rid)
    later(settings.push_look_again_seconds, lambda: _look_again(rid))


def _pushed_at(repository: dict[str, Any], now: float) -> float:
    """When the repository was last pushed to, as the signed message says; `now` when it does not say."""
    value = repository.get("pushed_at")
    try:
        if isinstance(value, str):
            return datetime.fromisoformat(value).timestamp()
        return float(value) if value is not None else now
    except (ValueError, TypeError, OverflowError):
        return now


def blueprint() -> Blueprint:
    return RepositoryMessages().blueprint()
