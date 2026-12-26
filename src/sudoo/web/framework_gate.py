"""What the API does for an instance of another framework than the default one: only what is listed here. Everything
under /instances/<name> was written for the default one and reads its database, its files or its settings; an endpoint
joins the list once it works for any framework, and until then it answers 404 (docs/FRAMEWORKS.md, section 6)."""

from __future__ import annotations

from flask import Flask, abort, g, request

from sudoo import frameworks
from sudoo.instances import site_import, store
from sudoo.projects import access

from .v1.responses import PREFIX

INSTANCE = f"{PREFIX}/instances/<name>"

ALLOWED = frozenset({
    ("GET", ""), ("PATCH", ""), ("DELETE", ""),
    ("GET", "/metrics"), ("GET", "/metrics/history"),
    ("GET", "/domains"), ("POST", "/domains"), ("PATCH", "/domains/<domain>"), ("DELETE", "/domains/<domain>"),
    ("POST", "/domains/<domain>/check"),
    ("GET", "/ownership"), ("PUT", "/owner"), ("GET", "/responsibility"),
    ("GET", "/logs"), ("GET", "/logs/files"), ("GET", "/logs/entries"), ("GET", "/logs/download"),
    ("GET", "/shell"), ("POST", "/shell/tickets"),
    ("GET", "/releases"), ("GET", "/credentials"), ("POST", "/admin-password/reveal"),
    ("GET", "/resources"),  # only the right-size advice, which says there is none
    ("POST", "/admin-password/rotate"), ("DELETE", "/deploy/queue"),
})  # fmt: skip

ACTIONS = frozenset({
    "start", "restart", "pause", "switch-off", "update", "change-release", "backup", "restore", "rollback", "refresh-copy",
    "repair", "delete",
})  # fmt: skip


IMPORTS = frozenset({
    ("POST", "/imports"), ("GET", "/imports/<upload_id>"), ("PUT", "/imports/<upload_id>"),
    ("DELETE", "/imports/<upload_id>"), ("POST", "/imports/<upload_id>/restore"),
})  # fmt: skip
"""Only where data can be imported and the framework is offered (instances/site_import.py possible)."""


def install(app: Flask) -> None:
    app.before_request(_refuse_what_is_not_listed)


def _refuse_what_is_not_listed() -> None:
    rule, given = request.url_rule, request.view_args or {}
    if rule is None or not rule.rule.startswith(INSTANCE) or not g.get("user"):
        return
    name = str(given.get("name"))
    if not store.exists(name):
        return  # the endpoint says so
    framework_id = frameworks.id_of(store.read_env(name))
    if framework_id == frameworks.DEFAULT or not access.sees_instance(g.user, name):
        return  # what it runs is not told to who may not see it: the endpoint refuses, as for any instance
    method = "GET" if request.method == "HEAD" else request.method
    asked = (method, rule.rule.removeprefix(INSTANCE))
    if asked in ALLOWED or given.get("action") in ACTIONS or (asked in IMPORTS and site_import.possible(name)):
        return
    abort(404, f"{frameworks.title_of(name)} instances do not support this.")
