"""Update trigger "github-webhook": GitHub calls the panel the moment code is pushed, so updates start in seconds.

Add a webhook to each repository on GitHub (repository Settings, Webhooks, Add webhook):

    Payload URL    <panel address>/hooks/github
    Content type   application/json
    Secret         the value of GITHUB_WEBHOOK_SECRET
    Events         Just the push event

Every call is checked with GitHub's signature (X-Hub-Signature-256: HMAC-SHA256 of the body with the secret), so
only GitHub, which knows the secret, can trigger updates. A push updates every instance that follows the pushed
repository and branch and has "Update automatically" on, and those that follow it for one of their apps
(instances/app_updates.py).

The panel needs an address that does not change (EXPOSURE=direct or proxy with a name): with a tunnel the
address changes when the server restarts and the webhook would have to be edited each time. Keep "polling" enabled
next to it as a safety net if you like: UPDATE_TRIGGERS=github-webhook,polling.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from flask import Blueprint, Response, abort, jsonify, request

from sudoo.config import Settings
from sudoo.core.state import STATE
from sudoo.instances import app_updates, store
from sudoo.repos import github
from sudoo.repos.gitrepo import origin_url
from sudoo.triggers import arrivals, deliveries
from sudoo.triggers.base import RequestUpdate


class GitHubWebhook:
    """Receives GitHub push events at /hooks/github."""

    path = "/hooks/github"
    endpoint = "github_webhook"
    via = arrivals.SHARED

    def __init__(self, settings: Settings) -> None:
        if len(settings.github_webhook_secret) < 20:
            raise ValueError(
                "UPDATE_TRIGGERS=github-webhook needs GITHUB_WEBHOOK_SECRET: 20 or more random characters."
            )
        self.secret = settings.github_webhook_secret.encode()
        self._request_update: RequestUpdate | None = None

    def start(self, request_update: RequestUpdate) -> None:
        self._request_update = request_update

    def blueprint(self) -> Blueprint | None:
        hooks = Blueprint(self.endpoint, __name__)
        hooks.add_url_rule(self.path, "receive", self.receive, methods=["POST"])
        return hooks

    def signature_valid(self, body: bytes, header: str) -> bool:
        expected = "sha256=" + hmac.new(self.secret, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, header)

    def receive(self) -> Response:
        if not self.signature_valid(request.get_data(), request.headers.get("X-Hub-Signature-256", "")):
            abort(401, "Invalid signature: check that the webhook's secret matches GITHUB_WEBHOOK_SECRET.")
        event = request.headers.get("X-GitHub-Event", "")
        if event == "ping":
            return jsonify(ok=True, message="Webhook received. Push events will update the matching instances.")
        if event != "push":
            return jsonify(ok=True, message=f"Ignored the {event or 'unknown'} event; only push events are used.")
        payload: dict[str, Any] = request.get_json(silent=True) or {}
        return deliveries.once(
            deliveries.keys_of(request.headers.get("X-GitHub-Delivery"), event, payload),
            lambda: self.push(payload),
            lambda: jsonify(ok=True, instances=[], duplicate=True, message="Delivered already: it was handled once."),
        )

    def push(self, payload: dict[str, Any]) -> Response:
        """Update the instances that follow the pushed repository and branch. A push that creates or deletes a
        branch tells its project (projects/automation.py: a development instance for a new branch, archiving for a
        deleted one); a deleted branch has no code to update."""
        from sudoo.projects import automation, charged  # late: projects/ imports the instances package

        repository = str((payload.get("repository") or {}).get("full_name", "")).lower()
        ref = str(payload.get("ref", ""))
        branch = ref.removeprefix("refs/heads/")
        if not ref.startswith("refs/heads/"):
            return jsonify(ok=True, instances=[])  # a tag
        arrivals.note(repository, branch, "" if payload.get("deleted") else str(payload.get("after") or ""), self.via)
        if payload.get("deleted"):
            return jsonify(ok=True, instances=[], branch_deleted=automation.branch_deleted(repository, branch))
        from sudoo.products import watch  # late: products/ imports the instances package

        watch.on_push(repository, branch)  # a product's repository: read and checked again, never applied
        sender = charged.sender_id(payload)  # GitHub's own statement of who pushed, not a name typed in a commit
        created = automation.branch_created(repository, branch, github_id=sender) if payload.get("created") else None
        updated = self.instances_following(repository, branch)
        assert self._request_update is not None
        from sudoo import triggers  # late: the package imports this module

        pusher = triggers.pusher_of(payload)
        for name in updated:
            if name != created:
                triggers.note_pusher(name, pusher)
                self._request_update(name, f"push to {repository} {branch}")
        apps = app_updates.following(repository, branch)
        for name in apps:  # who pushed is not kept: they may not see the instance, nor its people the app's repository
            self._request_update(name, app_updates.PUSHED)
        return jsonify(ok=True, instances=[*updated, *apps], created=created)

    def branch_event(self, event: str, payload: dict[str, Any]) -> Response:
        """A branch was created or deleted (the events "create" and "delete"): the instances following it show or
        clear the "branch deleted" warning, and the repository's project does what its options say."""
        from sudoo.projects import automation, charged  # late: projects/ imports the instances package

        repository = str((payload.get("repository") or {}).get("full_name", "")).lower()
        branch = str(payload.get("ref", ""))
        following = self.instances_following(repository, branch)
        for name in following:
            STATE.update(name, branch_missing=event == "delete")
        if event == "create":
            return jsonify(
                ok=True,
                instances=following,
                created=automation.branch_created(repository, branch, github_id=charged.sender_id(payload)),
            )
        return jsonify(ok=True, instances=following, branch_deleted=automation.branch_deleted(repository, branch))

    @staticmethod
    def instances_following(repository: str, branch: str) -> list[str]:
        """Instances whose code comes from `repository` (owner/name, lower case) and `branch`."""
        found = []
        for name in store.names():
            env = store.read_env(name)
            if env["GIT_BRANCH"] == branch and github.repo_id(origin_url(store.addons_dir(name))) == repository:
                found.append(name)
        return found
