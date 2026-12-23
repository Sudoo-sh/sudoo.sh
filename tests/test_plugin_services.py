"""The services of a plugin (plugin_services.py): what they answer, and above all what they refuse. No Docker."""

from __future__ import annotations

import dataclasses
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask
from sudoo_plugin_sdk import Caller, ServiceError

from instance_helpers import clear
from plugin_helpers import change_record, full_instance, plugin
from sudoo import accounts, api_tokens, plugin_callers, plugin_settings, projects
from sudoo.config import live
from sudoo.core import audit, jobs
from sudoo.instances import odoo
from sudoo.plugin_services import PanelServices
from sudoo.storage import storage
from sudoo.web import security

TOOLS = "com.example.tools"
OTHER = "com.example.other"
SUPER = {"name": "admin1", "role": "super_admin"}


@pytest.fixture
def shop(app: Flask, passwords: dict[str, str]) -> Iterator[dict[str, Any]]:
    """Two projects, each with a development instance; the first also with a production one."""
    made: list[str] = []
    one = projects.create(repository="Acme/Shop", odoo_version="18.0", edition="community", origin="linked", user="t")
    two = projects.create(repository="Acme/Bank", odoo_version="18.0", edition="community", origin="linked", user="t")
    full_instance(made, "shop-dev", "development", PROJECT=one["id"], GIT_BRANCH="dev")
    full_instance(made, "shop-live", "production", PROJECT=one["id"], GIT_BRANCH="main")
    full_instance(made, "bank-dev", "development", PROJECT=two["id"], GIT_BRANCH="dev")
    if accounts.get("viewer1") is None:
        accounts.create("viewer1", "viewer", "amber-falcon-harbor-93")
    yield {"one": one["id"], "two": two["id"]}
    clear(made)
    accounts.delete("viewer1")
    projects.remove(one["id"])
    projects.remove(two["id"])
    live.change(dict.fromkeys(live.overrides()))


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch, shop: dict[str, Any]) -> Iterator[PanelServices]:
    """The plugin's services: read and write, on for the first project only."""
    with plugin(
        monkeypatch,
        TOOLS,
        group="sudoo.mcp",
        kind="mcp",
        source="class Plugin: pass\n",
        permissions=["instances.read", "instances.write", "network.inbound"],
    ):
        plugin_settings.set_projects(TOOLS, False, [shop["one"]], "admin1", None)
        yield PanelServices(TOOLS)


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    def start(instance: str, action: str, kind: str, fn: Any, *args: Any, user: str = "", **_: Any) -> jobs.Job:
        calls.append((instance, action))
        return jobs.Job(instance, action, kind, user)

    monkeypatch.setattr(jobs, "start", start)
    return calls


def _as(user: dict[str, Any], plugin_id: str = TOOLS, scope: str | None = None) -> Any:
    return plugin_callers.issue(plugin_id, user, via="mcp", ip="203.0.113.9", scope=scope)


def _refused(status: int, call: Any, *args: Any, **values: Any) -> ServiceError:
    with pytest.raises(ServiceError) as raised:
        call(*args, **values)
    assert raised.value.status == status, raised.value.detail
    return raised.value


# ---------------------------------------------------------------- what works


def test_reads_are_the_panels_own_answers_and_audited(tools: PanelServices) -> None:
    with _as(SUPER) as caller:
        assert [i["name"] for i in tools.instances.list(caller)] == ["shop-dev", "shop-live"]
        assert tools.instances.get(caller, "shop-dev")["stage"] == "development"
        assert tools.instances.quota(caller) and tools.versions.list(caller)
        assert tools.docs.list(caller)
    entry = audit.latest(20, instance="shop-dev")[0]
    assert entry["event"] == "plugin call: instances.get" and entry["user"] == "admin1"
    assert entry["ip"] == "203.0.113.9" and entry["detail"] == f"[{TOOLS}, MCP]"


def test_an_action_starts_the_panels_job_and_both_entries_name_the_plugin(
    tools: PanelServices, started: list[tuple[str, str]]
) -> None:
    with _as(SUPER) as caller:
        assert tools.instances.run(caller, "shop-dev", "restart")["status"] == "queued"
    assert started == [("shop-dev", "Restart")]
    entries = audit.latest(2, instance="shop-dev")
    assert {e["event"] for e in entries} == {"Restart", "plugin call: instances.run restart"}
    assert all(TOOLS in e["detail"] for e in entries)
    assert audit.ORIGIN.get() is None


def test_lists_are_paged_after_the_projects_are_picked(tools: PanelServices) -> None:
    with _as(SUPER) as caller:
        assert [i["name"] for i in tools.instances.list(caller, limit=1, offset=1)] == ["shop-live"]


def test_a_caller_works_on_another_thread_and_inside_a_request(app: Flask, tools: PanelServices) -> None:
    from flask import g

    found: list[Any] = []
    with app.test_request_context("/mcp"), _as(SUPER) as caller:
        g.user = "the outer request's"
        thread = threading.Thread(target=lambda: found.append(tools.instances.list(caller)))
        thread.start()
        thread.join()
        assert tools.instances.list(caller) and g.user == "the outer request's"
    assert len(found[0]) == 2


# ---------------------------------------------------------------- whose request it is


def test_a_caller_the_panel_did_not_issue_is_refused(tools: PanelServices) -> None:
    made_up = Caller(name="admin1", permissions=frozenset({"instances.view"}), via="mcp", request_id="x" * 43)
    _refused(403, tools.instances.list, made_up)
    _refused(403, tools.instances.list, None)
    with _as({"name": "viewer1", "role": "viewer"}) as caller:
        _refused(403, tools.instances.list, dataclasses.replace(caller, name="admin1"))
        more = dataclasses.replace(caller, permissions=frozenset({"instances.delete"}))
        _refused(403, tools.instances.list, more)


def test_a_caller_ends_with_its_request_and_belongs_to_one_plugin(tools: PanelServices) -> None:
    with _as(SUPER) as caller:
        _refused(403, PanelServices(OTHER).instances.list, caller)
    _refused(403, tools.instances.list, caller)


def test_the_plugins_own_caller_reaches_nothing(tools: PanelServices) -> None:
    own = Caller(name=f"plugin:{TOOLS}", permissions=frozenset({"instances.view"}), via="plugin")
    _refused(501, tools.instances.list, own)


def test_a_disabled_account_and_a_revoked_token_stop_at_once(tools: PanelServices) -> None:
    token, _ = api_tokens.create("plugin test", "read", "admin1")
    record = {"id": token.split("_")[1], "scope": "read", "created_by": "admin1"}
    with _as(security.user_of_token(record, "api:plugin test"), scope="read") as caller:
        assert tools.instances.list(caller)
        api_tokens.revoke(record["id"])
        _refused(403, tools.instances.list, caller)


# ---------------------------------------------------------------- rights


def test_a_viewer_reads_and_changes_nothing(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    with _as({"name": "viewer1", "role": "viewer"}) as caller:
        assert not caller.can("instances.update")
        assert tools.instances.get(caller, "shop-dev")
        _refused(403, tools.instances.run, caller, "shop-dev", "restart")
        _refused(403, tools.instances.delete, caller, "shop-dev", "shop-dev")
        _refused(403, tools.instances.change, caller, "shop-dev", {"auto_pause": False})
        _refused(403, tools.instances.create, caller, {"repo": "https://github.com/Acme/Shop", "version": "18.0"})
        _refused(403, tools.backups.list, caller)
    assert not started


def test_another_project_is_refused_and_left_out(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    """On for one project: the other's instances are not listed, read or changed, whoever asks."""
    with _as(SUPER) as caller:
        for refused in (
            lambda: tools.instances.get(caller, "bank-dev"),
            lambda: tools.instances.logs(caller, "bank-dev"),
            lambda: tools.instances.run(caller, "bank-dev", "restart"),
            lambda: tools.instances.create(caller, {"repo": "https://github.com/Acme/Bank", "version": "18.0"}),
            lambda: tools.instances.create(caller, {"version": "18.0", "edition": "community"}),
            lambda: tools.jobs.list(caller, "bank-dev"),
        ):
            assert "off for" in _refused(403, refused).detail
    assert not started


def test_a_project_the_person_cannot_see_does_not_exist(tools: PanelServices, shop: dict[str, Any]) -> None:
    projects.change(
        shop["one"], lambda found: {**found, "access": {"mode": "restricted", "grants": [], "model": "legacy"}}
    )
    with _as({"name": "viewer1", "role": "viewer"}) as caller:
        _refused(404, tools.instances.get, caller, "shop-dev")
        assert tools.instances.list(caller) == []


def test_a_missing_manifest_permission_and_a_plugin_that_is_off(tools: PanelServices) -> None:
    with _as(SUPER) as caller:
        change_record(TOOLS, permissions=["instances.read"])
        assert "instances.write" in _refused(403, tools.instances.run, caller, "shop-dev", "restart").detail
        assert tools.instances.get(caller, "shop-dev")
        change_record(TOOLS, permissions=[])
        _refused(403, tools.instances.list, caller)
        change_record(TOOLS, permissions=["instances.read"], enabled=False)
        _refused(403, tools.instances.list, caller)
    assert audit.latest(1)[0]["ok"] is False


def test_the_plugins_permissions_are_a_ceiling_over_the_persons(tools: PanelServices) -> None:
    """The panel's own route refuses too: a super admin calling through a reading plugin is a reader there."""
    from sudoo.projects import access

    change_record(TOOLS, permissions=["instances.read"])
    with _as(SUPER) as caller:
        assert caller.permissions == {"instances.view", "instances.logs"}
        user = plugin_callers.resolve(TOOLS, caller).user
        assert not access.allowed_instance(user, "instances.update", "shop-dev")
        assert not access.allowed(user, "settings.manage")


@pytest.mark.parametrize("scope", ["read", "developer", "instances", "support.read", "orders.write"])
def test_a_tokens_scope_applies(tools: PanelServices, started: list[tuple[str, str]], scope: str) -> None:
    token, _ = api_tokens.create(f"scope {scope}", scope, "admin1")
    record = {"id": token.split("_")[1], "scope": scope, "created_by": "admin1"}
    try:
        with _as(security.user_of_token(record, f"api:scope {scope}"), scope=scope) as caller:
            _refused(403, tools.instances.run, caller, "shop-dev", "upgrade")
            _refused(403, tools.backups.list, caller)
            if scope in ("support.read", "orders.write"):
                _refused(403, tools.instances.list, caller)
    finally:
        api_tokens.revoke(record["id"])
    assert not started


# ---------------------------------------------------------------- production


def test_production_needs_a_person(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    with _as(SUPER) as caller:
        for action in ("restart", "pause", "update", "update-submodules", "upgrade"):
            assert "confirmation" in _refused(403, tools.instances.run, caller, "shop-live", action).detail
        _refused(403, tools.instances.delete, caller, "shop-live", "shop-live")
        _refused(403, tools.instances.change, caller, "shop-live", {"stage": "development"})
        _refused(403, tools.instances.change, caller, "shop-dev", {"stage": "production"})
        new = {"repo": "https://github.com/Acme/Shop", "version": "18.0", "stage": "production"}
        _refused(403, tools.instances.create, caller, new)
        for key in ("confirm_production", "confirm_stage"):
            _refused(403, tools.instances.run, caller, "shop-dev", "pause", {key: True})
    assert not started


def test_a_backup_of_production_is_allowed(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    with _as(SUPER) as caller:
        tools.instances.run(caller, "shop-live", "backup", {"comment": "before the release"})
    assert started == [("shop-live", "Back up")]


# ---------------------------------------------------------------- secrets


def test_logs_are_redacted_and_limited(tools: PanelServices, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[int] = []

    def log(_name: str, lines: int = 300) -> str:
        asked.append(lines)
        return "INFO started\nsmtp_password = hunter2-secret\nAuthorization: Bearer abcdefghijklmnop\n"

    monkeypatch.setattr(odoo, "recent_log", log)
    live.change({"plugin_log_lines": 40})
    with _as(SUPER) as caller:
        found = "\n".join(tools.instances.logs(caller, "shop-dev", 100_000))
        _refused(400, tools.instances.logs, caller, "shop-dev", 0)
    assert "INFO started" in found and "hunter2" not in found and "abcdefghijklmnop" not in found
    assert asked == [40]


def test_what_is_never_offered_answers_501(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    with _as(SUPER) as caller:
        for call in (
            lambda: tools.instances.credentials(caller, "shop-dev"),
            lambda: tools.instances.plan(caller, "https://github.com/Acme/Shop", "dev", None, "x.zip"),
            lambda: tools.jobs.log(caller, "j1"),
            lambda: tools.jobs.get(caller, "j1", include_log=True),
            lambda: tools.backups.delete(caller, "x.zip"),
            lambda: tools.server.figures(caller),
            lambda: tools.events.subscribe(None, print),
            lambda: tools.routes.list(),
            *(
                (lambda action=action: tools.instances.run(caller, "shop-dev", action))
                for action in ("restore", "rollback", "switch-off", "switch-branch", "repair", "add-submodule")
            ),
        ):
            _refused(501, call)
    assert not started


@pytest.mark.parametrize(
    "name", ["../settings", "shop-dev/credentials", "shop-dev?x=1", "..", "", "a%2fb", "x\r\ny", 5]
)
def test_a_name_cannot_lead_to_another_route(tools: PanelServices, name: Any) -> None:
    with _as(SUPER) as caller:
        _refused(400, tools.instances.get, caller, name)
        _refused(400, tools.jobs.get, caller, name)


def test_unknown_fields_are_not_passed_on(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    with _as(SUPER) as caller:
        copied = {"repo": "https://github.com/Acme/Shop", "version": "18.0", "starter_data": {"instance": "bank-dev"}}
        _refused(400, tools.instances.create, caller, copied)
        _refused(400, tools.instances.create, caller, {**copied, "from_backup": "x.zip"})
        _refused(400, tools.instances.change, caller, "shop-dev", {"owner": "sync1"})
    assert not started


def test_modules_are_upgraded_by_checked_names(tools: PanelServices, started: list[tuple[str, str]]) -> None:
    with _as(SUPER) as caller:
        for names in (
            "",
            "sale;rm",
            "../x",
            ["sale", "a b!"],
            ",".join(f"m{i}" for i in range(101)),
            [f"m{i}" for i in range(101)],
        ):
            _refused(400, tools.instances.run, caller, "shop-dev", "upgrade", {"modules": names})
        _refused(400, tools.instances.run, caller, "shop-dev", "restart", {"modules": "sale"})
        _refused(403, tools.instances.run, caller, "shop-live", "upgrade", {"modules": "sale"})
        assert not started
        for names in ("sale,stock", ["sale", "stock"]):
            assert tools.instances.run(caller, "shop-dev", "upgrade", {"modules": names})["kind"] == "upgrade"
    assert [name for name, _ in started] == ["shop-dev", "shop-dev"]


# ---------------------------------------------------------------- jobs


def test_jobs_of_other_projects_and_of_the_panel_stay_hidden(tools: PanelServices, monkeypatch: Any) -> None:
    ours, theirs = jobs.Job("shop-dev", "Restart", "restart", "t"), jobs.Job("bank-dev", "Restart", "restart", "t")
    panel = jobs.Job("panel:plugins", "Install", "plugin-install", "t")
    ours.finish("failed", "password=hunter2-secret") if hasattr(ours, "finish") else None
    kept = {job.id: job for job in (ours, theirs, panel)}
    monkeypatch.setattr(jobs, "all_jobs", lambda name=None: [j for j in kept.values() if name in (None, j.instance)])
    monkeypatch.setattr(jobs, "find", kept.get)
    live.change({"plugin_wait_seconds": 1})
    with _as(SUPER) as caller:
        assert [j["id"] for j in tools.jobs.list(caller)] == [ours.id]
        assert tools.jobs.get(caller, ours.id)["instance"] == "shop-dev"
        assert tools.jobs.wait(caller, ours.id, timeout=600)["id"] == ours.id  # ends at the panel's limit
        _refused(403, tools.jobs.get, caller, theirs.id)
        _refused(404, tools.jobs.get, caller, panel.id)


# ---------------------------------------------------------------- the way in


def test_the_network_cannot_claim_to_be_a_plugin(app: Flask) -> None:
    for header in ("sudoo.plugin_caller", "Sudoo.Plugin-Caller", "sudoo-plugin-caller"):
        assert app.test_client().get("/api/v1/instances", headers={header: "admin1"}).status_code == 401


def test_uninstalling_forgets_everything_that_was_decided(tools: PanelServices, shop: dict[str, Any]) -> None:
    plugin_settings.forget(TOOLS)
    assert not plugin_settings.on_for(TOOLS, shop["one"])
    assert storage().get(plugin_settings.COLLECTION, TOOLS) is None
