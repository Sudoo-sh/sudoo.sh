"""`context.services` of a plugin: the SDK's service protocols over the panel's own API (docs/PLUGINS.md "Services").

Every call runs the panel's own /api/v1 route in this process, with the person or token behind the caller as its user
(web/security.py PLUGIN_ENVIRON). So a plugin meets exactly the checks a person meets: the role, the project's access,
locks, closed projects, limits, validation and the audit log are the same code, not a copy. Before that, each call is
checked here:

1. the caller is one the panel issued to this plugin, and its request still runs (plugin_callers.py);
2. the plugin was granted the manifest permission, and may run;
3. an API token's scope covers the call;
4. the plugin is on for the project (plugin_settings.on_for);
5. nothing that a person has to confirm: on a production instance only what needs no confirmation.

Then one audit entry is written with the plugin's id, and every entry the route writes carries it too (audit.ORIGIN).
Only the fields named here are passed on, only the routes named here are called, and a log goes through the redaction
of explain/scrub.py. What this version does not offer answers a typed ServiceError 501, so a plugin can tell.
"""

from __future__ import annotations

import contextvars
import json
import time
from collections.abc import Callable, Mapping
from typing import Any, NoReturn
from urllib.parse import quote, urlencode

from flask import Flask
from sudoo_plugin_sdk import Caller, ServiceError
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Response

from sudoo import plugin_callers, plugin_settings
from sudoo.config import settings
from sudoo.core import audit
from sudoo.explain import scrub

PREFIX = "/api/v1"
PAGE = 500  # the most the API lists at once
PRODUCTION_ACTIONS = frozenset({"start", "backup"})
ACTION_FIELDS: dict[str, frozenset[str]] = {
    "start": frozenset(),
    "restart": frozenset(),
    "pause": frozenset(),
    "update": frozenset(),
    "update-submodules": frozenset(),
    "upgrade": frozenset({"modules"}),
    "backup": frozenset({"comment"}),
}
"""The actions a plugin may run, and the fields it may send with each."""
CREATE_FIELDS = frozenset(
    {"repo", "branch", "version", "edition", "name", "stage", "project", "install_modules", "modules", "demo",
     "auto_update", "auto_upgrade", "auto_pause", "delete_after_days"}
)  # fmt: skip
CHANGE_FIELDS = frozenset({"auto_update", "auto_upgrade", "auto_pause", "delete_after_days", "stage"})
CONFIRMATIONS = frozenset({"confirm_production", "confirm_stage"})
FINISHED = frozenset({"success", "failed"})
_VIA = {"mcp": "MCP", "token": "API token", "session": "web app"}

_APP: list[Flask] = []


def bind(app: Flask) -> None:
    """The panel's application, whose routes the services run (web/__init__.py create_app)."""
    _APP[:] = [app]


def _unsupported(what: str) -> NoReturn:
    raise ServiceError(501, "Not available", f"{what} is not available to plugins in this version of the panel.")


def _refused(detail: str, status: int = 403) -> NoReturn:
    raise ServiceError(status, {404: "Not found", 400: "Bad request"}.get(status, "Not allowed"), detail)


def _segment(value: Any) -> str:
    """One part of a path: never a separator, so a name cannot lead to another route."""
    text = value if isinstance(value, str) else ""
    if not text or text in (".", "..") or len(text) > 200 or any(c in "/\\?#%;" or ord(c) < 33 for c in text):
        _refused("This name is not valid.", 400)
    return quote(text, safe="")


def _fields(given: Any, allowed: frozenset[str]) -> dict[str, Any]:
    if not isinstance(given, Mapping):
        _refused("Send the fields as an object.", 400)
    if CONFIRMATIONS & set(given):
        _refused("This needs a person's confirmation. Do it in the panel.")
    if unknown := sorted(str(key) for key in set(given) - allowed):
        _refused(f"These fields are not available to plugins: {', '.join(unknown)[:200]}.", 400)
    return dict(given)


class _Call:
    """One service call: its checks, the routes it runs and its audit entry."""

    def __init__(self, plugin_id: str, caller: Any, method: str, instance: str | None = None) -> None:
        self.plugin_id = plugin_id
        self.method = method
        self.instance = instance if isinstance(instance, str) else None
        self.issued = plugin_callers.resolve(plugin_id, caller)
        self.user = self.issued.user

    @property
    def origin(self) -> str:
        via = self.issued.caller.via
        return f"{self.plugin_id}, {_VIA.get(via, via)}"

    def run[T](self, permission: str | None, work: Callable[[], T]) -> T:
        """`work` after the manifest permission; one audit entry, whatever happens."""
        try:
            held = plugin_callers.permissions_of(self.plugin_id)
            if permission is not None and permission not in held:
                _refused(f"The plugin was not given the permission {permission}, or is switched off.")
            result = work()
        except ServiceError as error:
            self._log(False, f"{error.status} {error.detail}")
            raise
        except Exception:
            self._log(False, "failed")
            raise
        self._log(True, "")
        return result

    def _log(self, ok: bool, detail: str) -> None:
        token = audit.ORIGIN.set(self.origin)
        try:
            audit.record(
                self.issued.caller.name,
                self.issued.caller.ip,
                f"plugin call: {self.method}" if ok else f"refused: plugin call {self.method}",
                instance=self.instance,
                ok=ok,
                detail=detail or None,
            )
        finally:
            audit.ORIGIN.reset(token)

    # ------------------------------------------------------------ the panel's routes

    def api(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any] | None = None,
        query: Mapping[str, Any] | None = None,
        user: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """The answer of the panel's own route, as the person behind the caller gets it; ServiceError otherwise."""
        from sudoo.web import security

        address = f"{PREFIX}{path}" + (f"?{urlencode(query)}" if query else "")
        if self.issued.scope is not None:
            try:
                security.refuse_outside_scope(
                    self.issued.scope, self.issued.caller.name, self.issued.caller.ip, method, address
                )
            except PermissionError as error:
                _refused(str(error.args[0]))
        if not _APP:
            _unsupported("This")
        # a context of its own: the route has its own `g` and request, and the outer request (of /mcp) keeps its own
        answer = contextvars.Context().run(self._send, method, address, body, user or self.user)
        found = _document(answer.get_data())
        if answer.status_code >= 400:
            raise ServiceError(
                answer.status_code, str(found.get("title") or "Refused"), str(found.get("detail") or "Refused.")
            )
        return found

    def _send(self, method: str, address: str, body: Mapping[str, Any] | None, user: Mapping[str, Any]) -> Response:
        from sudoo.web import security

        audit.ORIGIN.set(self.origin)
        environ = EnvironBuilder(
            path=address,
            method=method,
            base_url="http://panel.invalid",
            data=None if method == "GET" else json.dumps(body or {}),
            content_type=None if method == "GET" else "application/json",
            environ_base={
                "REMOTE_ADDR": self.issued.caller.ip or "127.0.0.1",
                security.PLUGIN_ENVIRON: dict(user),
            },
        ).get_environ()
        return Response.from_app(_APP[0], environ)

    # ------------------------------------------------------------ projects

    def on_for(self, project_id: str | None) -> bool:
        return plugin_settings.on_for(self.plugin_id, project_id)

    def project_of(self, name: str) -> str | None:
        from sudoo.projects import access

        project, _branch = access.scope_of_instance(name)
        return str(project["id"]) if project else None

    def in_scope(self, name: str) -> bool:
        return self.on_for(self.project_of(name))

    def check_instance(self, name: str) -> dict[str, Any]:
        """The instance as its page shows it: 404 when the person may not see it, 403 when the plugin is off there."""
        found = self.api("GET", f"/instances/{_segment(name)}")["data"]
        if not self.in_scope(name):
            _refused("This plugin is off for the project of this instance.")
        return dict(found)

    def refuse_production(self, instance: Mapping[str, Any]) -> None:
        if instance.get("stage") == "production":
            _refused("This changes a production instance and needs a person's confirmation. Do it in the panel.")

    def every(self, path: str, query: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """Every item of a paged list (the plugin's projects are picked from it before it is paged again)."""
        found: list[dict[str, Any]] = []
        while True:
            answer = self.api("GET", path, query={**(query or {}), "limit": PAGE, "offset": len(found)})
            found += answer["data"]
            if not answer["data"] or len(found) >= int((answer.get("meta") or {}).get("total") or 0):
                return found


def _document(body: bytes) -> dict[str, Any]:
    """The JSON object of an answer; {} when it is not one."""
    try:
        found = json.loads(body or b"{}")
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _page(items: list[dict[str, Any]], limit: Any, offset: Any) -> list[dict[str, Any]]:
    if not all(isinstance(n, int) and not isinstance(n, bool) for n in (limit, offset)) or offset < 0:
        _refused("limit and offset must be whole numbers.", 400)
    return items[offset : offset + max(1, min(limit, PAGE))]


def _hide(value: Any) -> Any:
    """Every text in `value` with likely secrets hidden."""
    if isinstance(value, str):
        return scrub.scrub(value)[0]
    if isinstance(value, list):
        return [_hide(item) for item in value]
    if isinstance(value, dict):
        return {key: _hide(item) for key, item in value.items()}
    return value


def _job(found: Mapping[str, Any]) -> dict[str, Any]:
    """A job without likely secrets in the texts that come from a log."""
    return {key: _hide(value) if key in ("failure", "error", "notes") else value for key, value in found.items()}


class _Instances:
    def __init__(self, plugin_id: str) -> None:
        self._id = plugin_id

    def list(self, caller: Caller, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        call = _Call(self._id, caller, "instances.list")

        def work() -> Any:
            return _page([i for i in call.every("/instances") if call.in_scope(str(i["name"]))], limit, offset)

        return call.run("instances.read", work)

    def get(self, caller: Caller, name: str) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.get", name)
        return call.run("instances.read", lambda: _without_log(call.check_instance(name)))

    def plan(
        self, caller: Caller, repo: str, branch: str, name: str | None = None, from_backup: str | None = None
    ) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.plan")

        def work() -> Any:
            if from_backup:
                _unsupported("Planning an instance from a backup")
            self._check_repository(call, repo)
            found = call.api(
                "GET", "/instance-plan", query={"repo": repo or "", "branch": branch or "", "name": name or ""}
            )
            return {key: found["data"].get(key) for key in ("name", "database", "defaults", "production")}

        return call.run("instances.write", work)

    def quota(self, caller: Caller) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.quota")
        return call.run("instances.read", lambda: dict(call.api("GET", "/instance-quota")["data"]))

    @staticmethod
    def _check_repository(call: _Call, repo: Any) -> None:
        from sudoo import projects
        from sudoo.repos import github

        found = projects.by_repository(github.repo_name(str(repo)) or "") if repo else None
        if not call.on_for(str(found["id"]) if found else None):
            _refused("This plugin is off for the project of this repository.")

    def create(self, caller: Caller, fields: Mapping[str, Any]) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.create")

        def work() -> Any:
            data = _fields(fields, CREATE_FIELDS)
            if data.get("stage") == "production":
                _refused("A production instance is created in the panel, by a person.")
            if data.get("repo"):
                self._check_repository(call, data["repo"])
            elif not call.on_for(str(data.get("project") or "") or None):
                _refused("This plugin is off for this project.")
            return _job(call.api("POST", "/instances", data)["data"])

        return call.run("instances.write", work)

    def change(self, caller: Caller, name: str, fields: Mapping[str, Any]) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.change", name)

        def work() -> Any:
            data = _fields(fields, CHANGE_FIELDS)
            call.refuse_production(call.check_instance(name))
            if data.get("stage") == "production":
                _refused("Moving an instance to production is done in the panel, by a person.")
            return _without_log(call.api("PATCH", f"/instances/{_segment(name)}", data)["data"])

        return call.run("instances.write", work)

    def run(self, caller: Caller, name: str, action: str, fields: Mapping[str, Any] | None = None) -> dict[str, Any]:
        call = _Call(self._id, caller, f"instances.run {str(action)[:40]}", name)

        def work() -> Any:
            if action not in ACTION_FIELDS:
                _unsupported("This action")
            data = _fields(fields or {}, ACTION_FIELDS[action])
            if isinstance(
                names := data.get("modules"), list | tuple
            ):  # the route takes them as one text, and checks it
                data["modules"] = ",".join(str(name) for name in names)
            instance = call.check_instance(name)
            if action not in PRODUCTION_ACTIONS:
                call.refuse_production(instance)
            return _job(call.api("POST", f"/instances/{_segment(name)}/actions/{action}", data)["data"])

        return call.run("instances.write", work)

    def delete(self, caller: Caller, name: str, confirm: str) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.delete", name)

        def work() -> Any:
            if confirm != name:
                _refused("To delete an instance, send its exact name as confirm.", 400)
            call.refuse_production(call.check_instance(name))
            return _job(call.api("DELETE", f"/instances/{_segment(name)}", {"confirm": name})["data"])

        return call.run("instances.write", work)

    def credentials(self, caller: Caller, name: str) -> dict[str, Any]:
        call = _Call(self._id, caller, "instances.credentials", name)
        return call.run(None, lambda: _unsupported("Reading an instance's passwords"))

    def logs(self, caller: Caller, name: str, lines: int = 200) -> list[str]:  # type: ignore[valid-type]
        call = _Call(self._id, caller, "instances.logs", name)

        def work() -> Any:
            if not isinstance(lines, int) or isinstance(lines, bool) or lines < 1:
                _refused("lines must be a whole number from 1.", 400)
            call.check_instance(name)
            wanted = min(lines, settings.plugin_log_lines)
            found = call.api("GET", f"/instances/{_segment(name)}/logs", query={"lines": wanted})
            return scrub.scrub(str(found["data"]["text"]))[0].splitlines()[-wanted:]

        return call.run("instances.read", work)


def _without_log(instance: Mapping[str, Any]) -> dict[str, Any]:
    return {key: _hide(value) if key == "update_failure" else value for key, value in instance.items()}


class _Jobs:
    def __init__(self, plugin_id: str) -> None:
        self._id = plugin_id

    def list(
        self, caller: Caller, instance: str | None = None, limit: int = 50, offset: int = 0
    ) -> list[dict[str, Any]]:
        from sudoo.core import jobs

        call = _Call(self._id, caller, "jobs.list", instance)

        def work() -> Any:
            if instance is not None:
                call.check_instance(instance)
            found = call.every("/jobs", {"instance": instance} if instance is not None else None)
            shown = [
                j for j in found if not jobs.is_panel_job(str(j["instance"])) and call.in_scope(str(j["instance"]))
            ]
            return [_job(job) for job in _page(shown, limit, offset)]

        return call.run("instances.read", work)

    @staticmethod
    def _read(call: _Call, job_id: str) -> dict[str, Any]:
        from sudoo.core import jobs

        found = call.api("GET", f"/jobs/{_segment(job_id)}")["data"]
        name = str(found["instance"])
        if jobs.is_panel_job(name):  # the panel's own work, not an instance's
            _refused("This job does not exist or is too old to be kept.", 404)
        if not call.in_scope(name):
            _refused("This plugin is off for the project of this job.")
        return _job(found)

    def get(self, caller: Caller, job_id: str, include_log: bool = False) -> dict[str, Any]:
        call = _Call(self._id, caller, "jobs.get")

        def work() -> Any:
            if include_log:
                _unsupported("A job's technical log")
            return self._read(call, job_id)

        return call.run("instances.read", work)

    def log(self, caller: Caller, job_id: str, offset: int = 0) -> dict[str, Any]:  # noqa: ARG002 - the protocol's
        call = _Call(self._id, caller, "jobs.log")
        return call.run(None, lambda: _unsupported("A job's technical log"))

    def wait(self, caller: Caller, job_id: str, timeout: float = 60.0) -> dict[str, Any]:
        call = _Call(self._id, caller, "jobs.wait")

        def work() -> Any:
            until = time.monotonic() + max(0.0, min(float(timeout), float(settings.plugin_wait_seconds)))
            while True:
                found = self._read(call, job_id)
                left = until - time.monotonic()
                if found["status"] in FINISHED or left <= 0:
                    return found
                time.sleep(min(1.0, left))

        return call.run("instances.read", work)


class _Backups:
    def __init__(self, plugin_id: str) -> None:
        self._id = plugin_id

    @staticmethod
    def _found(call: _Call, instance: str | None = None) -> list[dict[str, Any]]:
        from sudoo.instances import backups

        def project(item: Mapping[str, Any]) -> str | None:
            recorded = backups.scope(str(item["file"]))  # also for an instance that is gone
            return (recorded[0] if recorded else None) or call.project_of(str(item["instance"]))

        query = {"instance": instance} if instance is not None else None
        return [item for item in call.api("GET", "/backups", query=query)["data"] if call.on_for(project(item))]

    def list(self, caller: Caller, instance: str | None = None, version: str | None = None) -> list[dict[str, Any]]:
        call = _Call(self._id, caller, "backups.list", instance)

        def work() -> Any:
            found = self._found(call, instance)
            return [item for item in found if version is None or self._fits(item, version)]

        return call.run("instances.write", work)

    @staticmethod
    def _fits(item: Mapping[str, Any], version: str) -> bool:
        from sudoo.instances import backups

        return backups.problem(str(item["file"]), version, "enterprise") is None

    def compatible(self, caller: Caller, file: str, version: str) -> bool:
        call = _Call(self._id, caller, "backups.compatible")

        def work() -> bool:
            item = next((found for found in self._found(call) if found["file"] == file), None)
            if item is None:
                _refused("This backup does not exist.", 404)
            return self._fits(item, version)

        return call.run("instances.write", work)

    def delete(self, caller: Caller, file: str) -> None:  # noqa: ARG002 - the protocol's
        call = _Call(self._id, caller, "backups.delete")
        call.run(None, lambda: _unsupported("Deleting a backup"))


class _Versions:
    def __init__(self, plugin_id: str) -> None:
        self._id = plugin_id

    def list(self, caller: Caller) -> list[dict[str, Any]]:
        call = _Call(self._id, caller, "versions.list")
        return call.run("instances.read", lambda: list(call.api("GET", "/versions")["data"]))


class _Docs:
    """The documentation is the same for everyone who may sign in, so it needs no manifest permission."""

    def __init__(self, plugin_id: str) -> None:
        self._id = plugin_id

    @staticmethod
    def _reader(call: _Call) -> dict[str, Any]:
        return {**call.user, plugin_callers.CEILING: frozenset({"instances.view"})}

    def list(self, caller: Caller) -> list[dict[str, Any]]:
        call = _Call(self._id, caller, "docs.list")
        return call.run(None, lambda: list(call.api("GET", "/docs", user=self._reader(call))["data"]["sections"]))

    def get(self, caller: Caller, path: str) -> dict[str, Any]:
        call = _Call(self._id, caller, "docs.get")

        def work() -> Any:
            address = "/".join(_segment(part) for part in str(path).strip("/").split("/"))
            return call.api("GET", f"/docs/{address}", user=self._reader(call))["data"]

        return call.run(None, work)


class _Unsupported:
    """A service this version does not offer: every method answers a typed 501."""

    def __init__(self, name: str) -> None:
        self._name = name

    def __getattr__(self, method: str) -> Callable[..., NoReturn]:
        if method.startswith("_"):
            raise AttributeError(method)

        def refuse(*_args: Any, **_values: Any) -> NoReturn:
            _unsupported(f"{self._name}.{method}")

        return refuse


class PanelServices:
    """The services of one plugin (sudoo_plugin_sdk.context.Services)."""

    def __init__(self, plugin_id: str) -> None:
        self.instances: Any = _Instances(plugin_id)
        self.jobs: Any = _Jobs(plugin_id)
        self.backups: Any = _Backups(plugin_id)
        self.versions: Any = _Versions(plugin_id)
        self.docs: Any = _Docs(plugin_id)
        self.server: Any = _Unsupported("server")
        self.events: Any = _Unsupported("events")
        self.routes: Any = _Unsupported("routes")
