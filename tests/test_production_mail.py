"""The production outgoing mail switch (mailcatcher/production.py, web/v1/production_mail.py): the status line, Blocked
remembers exactly the mail servers it switched off and Allowed turns back on only those, stale waiting e-mails are
discarded only when chosen, "Send the queue now" is refused while blocked, a restore clears the record, a block left on
raises an alert, and every press needs the right, the typed name, a reason and "Confirm it's you". Odoo's databases
are a fake: no Docker, no PostgreSQL."""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, roles
from sudoo.config import live, settings
from sudoo.core import audit
from sudoo.instances import store
from sudoo.mailcatcher import production

Client = tuple[FlaskClient, dict[str, str]]
NAMES = ("pm-prod", "pm-stage")
HOUR = 3600.0


@dataclass
class FakeOdoo:
    """Each (instance, database): its mail servers {id: active} and its e-mails [(state, hours old)]. `down`: the
    databases cannot be read (the instance is not running)."""

    servers: dict[tuple[str, str], dict[int, bool]] = field(default_factory=dict)
    mails: dict[tuple[str, str], list[list[object]]] = field(default_factory=dict)
    queue_runs: list[tuple[str, str]] = field(default_factory=list)
    writes: list[str] = field(default_factory=list)
    down: bool = False

    def snapshot(self, name: str, db: str, stale_hours: float) -> production.Snapshot | None:
        if self.down:
            return None
        servers = self.servers.get((name, db), {})
        mails = self.mails.get((name, db), [])
        waiting = [float(age) for state, age in mails if state == "outgoing"]  # type: ignore[arg-type]
        return production.Snapshot(
            active_ids=sorted(i for i, on in servers.items() if on),
            waiting=len(waiting),
            failed_24h=sum(1 for state, age in mails if state == "exception" and float(age) < 24),  # type: ignore[arg-type]
            oldest_waiting=time.time() - max(waiting) * HOUR if waiting else None,
            stale_waiting=sum(1 for age in waiting if age > stale_hours),
        )

    def set_active(self, name: str, db: str, ids: list[int], active: bool) -> list[int]:
        self.writes.append(f"active={active} {db} {ids}")
        servers = self.servers.get((name, db), {})
        changed = [i for i in ids if i in servers and servers[i] is not active]
        for i in changed:
            servers[i] = active
        return changed

    def discard_older(self, name: str, db: str, hours: float) -> int:
        self.writes.append(f"discard {db} {hours}")
        count = 0
        for mail in self.mails.get((name, db), []):
            if mail[0] == "outgoing" and float(mail[1]) > hours:  # type: ignore[arg-type]
                mail[0] = "cancel"
                count += 1
        return count

    def run_queue(self, name: str, db: str) -> bool:
        self.queue_runs.append((name, db))
        return True


def _instance(name: str, stage: str, dbs: str) -> None:
    folder = store.folder(name)
    (folder / "config").mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    store.write_env(
        name,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": dbs, "STAGE": stage, "GIT_BRANCH": "main",
         "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false", "GATEWAY_PORT": 39500 + 2 * NAMES.index(name),
         "ODOO_PORT": 39501 + 2 * NAMES.index(name), "CREATED_AT": int(time.time()), "DELETE_AFTER_DAYS": "0",
         "AUTO_PAUSE": "false"},
    )  # fmt: skip
    (folder / "config" / "odoo.conf").write_text("[options]\ndb_host = db\n")


@pytest.fixture
def odoo(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOdoo]:
    fake = FakeOdoo()
    fake.servers[("pm-prod", "shop")] = {1: True, 2: True, 3: False}
    fake.servers[("pm-prod", "shop2")] = {7: True}
    fake.mails[("pm-prod", "shop")] = [["outgoing", 1], ["outgoing", 30], ["exception", 2], ["exception", 48]]
    fake.mails[("pm-prod", "shop2")] = [["outgoing", 50], ["sent", 1]]
    monkeypatch.setattr(production, "DATABASE", fake)
    _instance("pm-prod", "production", "shop,shop2")
    _instance("pm-stage", "staging", "stage")
    yield fake
    from sudoo.alerts import watch

    watch._ACTIVE.difference_update({f"mail_blocked:{name}" for name in NAMES})
    for name in NAMES:
        production.forget(name)
        shutil.rmtree(store.folder(name), ignore_errors=True)
    live.change(dict.fromkeys(live.overrides()))


# ---------------------------------------------------------------- the right


def test_only_super_admins_and_administrators_hold_the_mail_switch_right() -> None:
    assert "instances.mail_switch" in roles.PERMISSIONS
    assert "instances.mail_switch" in roles.permissions("super_admin")
    assert "instances.mail_switch" in roles.permissions("admin")
    for role in ("maintainer", "developer", "viewer", "client", "member"):
        assert "instances.mail_switch" not in roles.permissions(role)


# ---------------------------------------------------------------- the status line


def test_the_status_counts_every_database_of_the_instance(odoo: FakeOdoo) -> None:
    found = production.status("pm-prod")
    assert found["blocked"] is False
    assert found["readable"] is True
    assert found["active_servers"] == 3  # 1, 2 in shop and 7 in shop2; 3 is off already
    assert found["waiting"] == 3
    assert found["failed_24h"] == 1  # the one of 48 hours ago is older
    assert found["stale_waiting"] == 2  # older than PRODUCTION_MAIL_STALE_HOURS (24)
    assert found["stale_hours"] == 24
    assert found["oldest_waiting"] == pytest.approx(time.time() - 50 * HOUR, abs=5)
    assert found["cron_off"] is False


def test_the_status_says_when_scheduled_actions_are_off(odoo: FakeOdoo) -> None:
    live.change({"production_odoo_cron_threads": -1})
    assert production.status("pm-prod")["cron_off"] is True
    live.change({"production_odoo_cron_threads": 2})
    assert production.status("pm-prod")["cron_off"] is False


def test_a_database_that_cannot_be_read_gives_no_counts(odoo: FakeOdoo) -> None:
    odoo.down = True
    found = production.status("pm-prod")
    assert found["readable"] is False
    assert found["active_servers"] is None and found["waiting"] is None and found["failed_24h"] is None


# ---------------------------------------------------------------- blocking and allowing


def test_blocking_switches_off_exactly_the_active_servers_and_remembers_them(odoo: FakeOdoo) -> None:
    result = production.block("pm-prod", "ada", "127.0.0.1", "Data migration this evening")
    assert odoo.servers[("pm-prod", "shop")] == {1: False, 2: False, 3: False}
    assert odoo.servers[("pm-prod", "shop2")] == {7: False}
    assert result["switched_off"] == {"shop": [1, 2], "shop2": [7]}
    record = production.record("pm-prod")
    assert record is not None
    assert record["servers"] == {"shop": [1, 2], "shop2": [7]}
    assert record["by"] == "ada" and record["reason"] == "Data migration this evening"
    found = production.status("pm-prod")
    assert found["blocked"] is True and found["blocked_by"] == "ada"
    assert found["active_servers"] == 0


def test_blocking_twice_or_with_nothing_to_switch_off_is_refused(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "first")
    with pytest.raises(production.SwitchError) as error:
        production.block("pm-prod", "ada", None, "again")
    assert error.value.status == 409
    production.forget("pm-prod")
    with pytest.raises(production.SwitchError) as error:  # every server is off now: nothing to remember
        production.block("pm-prod", "ada", None, "nothing on")
    assert error.value.status == 409
    assert production.record("pm-prod") is None


def test_blocking_needs_readable_databases(odoo: FakeOdoo) -> None:
    odoo.down = True
    with pytest.raises(production.SwitchError) as error:
        production.block("pm-prod", "ada", None, "while stopped")
    assert error.value.status == 409
    assert odoo.writes == [] and production.record("pm-prod") is None


def test_allowing_turns_back_on_only_the_servers_it_switched_off(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "maintenance")
    result = production.allow("pm-prod", "ada", None, "done")
    assert odoo.servers[("pm-prod", "shop")] == {1: True, 2: True, 3: False}  # 3 was off before: it stays off
    assert odoo.servers[("pm-prod", "shop2")] == {7: True}
    assert result["switched_on"] == {"shop": [1, 2], "shop2": [7]}
    assert result["mismatches"] == []
    assert production.record("pm-prod") is None
    assert production.status("pm-prod")["blocked"] is False


def test_allowing_reports_servers_changed_by_hand_and_does_not_overwrite_them(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "maintenance")
    odoo.servers[("pm-prod", "shop")][2] = True  # someone switched 2 on by hand meanwhile
    odoo.servers[("pm-prod", "shop")][3] = True  # and 3, which was never in the list
    del odoo.servers[("pm-prod", "shop2")][7]  # and deleted 7
    result = production.allow("pm-prod", "ada", None, "done")
    assert result["switched_on"] == {"shop": [1]}
    assert {"database": "shop", "server": 2, "found": "already on"} in result["mismatches"]
    assert {"database": "shop", "server": 3, "found": "turned on while blocked"} in result["mismatches"]
    assert {"database": "shop2", "server": 7, "found": "gone"} in result["mismatches"]
    assert odoo.writes[-2:] == ["active=True shop [1, 2]", "active=True shop2 [7]"]  # only ids of the list


def test_allowing_without_a_block_is_refused(odoo: FakeOdoo) -> None:
    with pytest.raises(production.SwitchError) as error:
        production.allow("pm-prod", "ada", None, "nothing")
    assert error.value.status == 409


def test_stale_waiting_mail_is_discarded_only_when_chosen(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "maintenance")
    kept = production.allow("pm-prod", "ada", None, "done")
    assert kept["discarded"] == 0 and not any(w.startswith("discard") for w in odoo.writes)
    production.block("pm-prod", "ada", None, "again")
    live.change({"production_mail_stale_hours": 40})
    result = production.allow("pm-prod", "ada", None, "done", discard_stale=True)
    assert result["discarded"] == 1  # the 50-hour one of shop2; the 30-hour one is newer than 40 hours
    assert [m[0] for m in odoo.mails[("pm-prod", "shop")]] == ["outgoing", "outgoing", "exception", "exception"]
    assert odoo.mails[("pm-prod", "shop2")][0][0] == "cancel"
    assert odoo.writes[-4:] == [  # discarded before the servers send again
        "discard shop 40.0",
        "discard shop2 40.0",
        "active=True shop [1, 2]",
        "active=True shop2 [7]",
    ]


def test_the_switch_is_for_production_only(odoo: FakeOdoo) -> None:
    with pytest.raises(production.SwitchError) as error:
        production.block("pm-stage", "ada", None, "not production")
    assert error.value.status == 409


def test_blocking_and_allowing_are_audit_logged_with_the_counts(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", "127.0.0.1", "Data migration")
    production.allow("pm-prod", "ada", "127.0.0.1", "Migration finished")
    entries = audit.latest(20, instance="pm-prod")
    blocked = next(e for e in entries if e["event"] == "production outgoing mail blocked")
    assert "Data migration" in blocked["detail"] and "3 active servers" in blocked["detail"]
    assert "3 waiting" in blocked["detail"] and "1 failed in 24 hours" in blocked["detail"]
    assert "shop:1,2" in blocked["detail"] and "shop2:7" in blocked["detail"]
    allowed = next(e for e in entries if e["event"] == "production outgoing mail allowed")
    assert "Migration finished" in allowed["detail"]


# ---------------------------------------------------------------- send the queue now


def test_the_queue_is_sent_only_while_allowed_and_with_scheduled_actions_on(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "maintenance")
    with pytest.raises(production.SwitchError) as error:
        production.send_queue("pm-prod", "ada", None, "flush")
    assert error.value.status == 409 and odoo.queue_runs == []
    production.allow("pm-prod", "ada", None, "done")
    live.change({"production_odoo_cron_threads": -1})
    with pytest.raises(production.SwitchError) as error:
        production.send_queue("pm-prod", "ada", None, "flush")
    assert error.value.status == 409 and odoo.queue_runs == []
    live.change({"production_odoo_cron_threads": None})
    result = production.send_queue("pm-prod", "ada", None, "flush")
    assert odoo.queue_runs == [("pm-prod", "shop"), ("pm-prod", "shop2")]
    assert result["databases"] == ["shop", "shop2"]
    assert any(e["event"] == "production mail queue sent now" for e in audit.latest(5, instance="pm-prod"))


# ---------------------------------------------------------------- restores and deletions


def test_a_restore_clears_the_record(odoo: FakeOdoo, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import backups

    production.block("pm-prod", "ada", None, "maintenance")

    class Job:
        def write(self, text: str) -> None:
            pass

        def run(self, cmd: list[str], timeout: float = 0) -> None:
            pass

    monkeypatch.setattr(backups, "_database_up", lambda job, name: None)
    backups.recreate_database(Job(), "pm-prod", "shop")  # type: ignore[arg-type]
    assert production.record("pm-prod") is None


# ---------------------------------------------------------------- the alert of a forgotten block


def test_a_block_left_on_raises_an_alert_after_the_hours_and_never_unblocks(
    odoo: FakeOdoo, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.alerts import watch

    sent: list[tuple[str, str]] = []
    over: list[str] = []
    monkeypatch.setattr(watch, "send", lambda alert, now=None: sent.append((alert.type, alert.key or "")))
    monkeypatch.setattr(watch, "recover", lambda key, alert, now=None: over.append(key))
    monkeypatch.setattr(watch, "close", lambda key, now=None: over.append(key))
    production.block("pm-prod", "ada", None, "maintenance")
    start = time.time()
    watch._check_mail_blocks(start + 3.9 * HOUR)
    assert sent == []
    watch._check_mail_blocks(start + 4.1 * HOUR)
    assert sent == [("mail_blocked", "mail_blocked:pm-prod")]
    watch._check_mail_blocks(start + 9 * HOUR)  # once
    assert len(sent) == 1
    assert production.record("pm-prod") is not None  # still blocked: never an automatic unblock
    production.allow("pm-prod", "ada", None, "done")
    watch._check_mail_blocks(start + 10 * HOUR)
    assert over == ["mail_blocked:pm-prod"]


def test_the_alert_hours_are_a_setting_and_zero_means_no_alert(odoo: FakeOdoo, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.alerts import watch

    sent: list[str] = []
    monkeypatch.setattr(watch, "send", lambda alert, now=None: sent.append(alert.type))
    production.block("pm-prod", "ada", None, "maintenance")
    live.change({"production_mail_block_alert_hours": 0})
    watch._check_mail_blocks(time.time() + 100 * HOUR)
    assert sent == []
    live.change({"production_mail_block_alert_hours": 1})
    watch._check_mail_blocks(time.time() + 1.5 * HOUR)
    assert sent == ["mail_blocked"]
    assert production.status("pm-prod")["alert"] is False  # the note: only after the hours
    assert production.status("pm-prod", now=time.time() + 1.5 * HOUR)["alert"] is True


# ---------------------------------------------------------------- the real database layer


def test_the_real_layer_reads_in_read_only_transactions_and_writes_only_the_active_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _instance("pm-prod", "production", "shop")
    ran: list[list[str]] = []
    answers = iter(["t|t", "1,2\n3|1|1700000000|2", "1\n2", "4", "9"])
    monkeypatch.setattr(production, "capture", lambda cmd, timeout=30: ran.append(cmd) or next(answers))
    try:
        layer = production.Psql()
        found = layer.snapshot("pm-prod", "shop", 24)
        assert found == production.Snapshot([1, 2], 3, 1, 1700000000.0, 2)
        for cmd in ran:
            assert "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY" in cmd
            assert not any("UPDATE" in part or "INSERT" in part or "DELETE" in part for part in cmd)
        ran.clear()
        assert layer.set_active("pm-prod", "shop", [1, 2], False) == [1, 2]
        sql = ran[-1][-1]
        assert sql.startswith("UPDATE ir_mail_server SET active = false WHERE id IN (1,2) AND active")
        assert layer.discard_older("pm-prod", "shop", 24) == 1
        assert "UPDATE mail_mail SET state = 'cancel'" in ran[-1][-1] and "state = 'outgoing'" in ran[-1][-1]
        assert layer.run_queue("pm-prod", "shop") is True
        assert "UPDATE ir_cron SET nextcall" in ran[-1][-1]
        assert layer.set_active("pm-prod", "shop", [], True) == []  # nothing to change: nothing runs
    finally:
        shutil.rmtree(store.folder("pm-prod"), ignore_errors=True)


def test_the_real_layer_without_the_mail_module_counts_no_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("pm-prod", "production", "shop")
    answers = iter(["t|f", "5"])
    ran: list[list[str]] = []
    monkeypatch.setattr(production, "capture", lambda cmd, timeout=30: ran.append(cmd) or next(answers))
    try:
        assert production.Psql().snapshot("pm-prod", "shop", 24) == production.Snapshot([5], 0, 0, None, 0)
        assert ran[-1][-1] == production.SERVERS_SQL and "shop" in ran[-1]  # its servers only, in that database
    finally:
        shutil.rmtree(store.folder("pm-prod"), ignore_errors=True)


def test_the_real_layer_gives_nothing_when_the_database_does_not_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("pm-prod", "production", "shop")
    monkeypatch.setattr(production, "capture", lambda cmd, timeout=30: "")
    try:
        assert production.Psql().snapshot("pm-prod", "shop", 24) is None
    finally:
        shutil.rmtree(store.folder("pm-prod"), ignore_errors=True)


# ---------------------------------------------------------------- the API


def _account(name: str, role: str, password: str) -> None:
    if accounts.get(name) is None:  # a second run in the same storage (the mutation check) finds it there
        accounts.create(name, role, password)


@pytest.fixture(scope="module")
def administrator(app: Flask) -> Client:
    _account("pmadmin", "admin", "willow-garnet-harbor-61")
    return sign_in(app, "pmadmin", "willow-garnet-harbor-61")


@pytest.fixture(scope="module")
def maintainer(app: Flask) -> Client:
    _account("pmmaint", "maintainer", "saffron-quarry-otter-73")
    return sign_in(app, "pmmaint", "saffron-quarry-otter-73")


URL = "/api/v1/instances/pm-prod/production-mail"


def _press(blocked: bool, **extra: object) -> dict[str, object]:
    return {"blocked": blocked, "confirm_name": "pm-prod", "reason": "Planned maintenance", **extra}


def test_the_api_shows_the_status_and_who_may_change_it(
    odoo: FakeOdoo, administrator: Client, maintainer: Client
) -> None:
    client, _ = administrator
    data = client.get(URL).get_json()["data"]
    assert data["available"] is True and data["production"] is True
    assert data["active_servers"] == 3 and data["can_change"] is True
    assert data["failed_path"].startswith("/odoo/action-mail.action_view_mail_mail")
    client, _ = maintainer
    assert client.get(URL).get_json()["data"]["can_change"] is False


def test_the_setting_off_hides_the_switch(odoo: FakeOdoo, administrator: Client) -> None:
    client, headers = administrator
    live.change({"production_mail_switch": False})
    assert client.get(URL).get_json()["data"] == {"available": False}
    assert client.post(URL, json=_press(True), headers=headers).status_code == 404
    assert odoo.writes == []


def test_a_staging_instance_has_no_switch(odoo: FakeOdoo, administrator: Client) -> None:
    client, headers = administrator
    data = client.get("/api/v1/instances/pm-stage/production-mail").get_json()["data"]
    assert data["production"] is False
    answer = client.post("/api/v1/instances/pm-stage/production-mail", json=_press(True, confirm_name="pm-stage"),
                         headers=headers)  # fmt: skip
    assert answer.status_code == 409


def test_the_api_refuses_without_the_right(odoo: FakeOdoo, maintainer: Client) -> None:
    client, headers = maintainer  # holds projects.manage, not instances.mail_switch
    assert client.post(URL, json=_press(True), headers=headers).status_code == 403
    assert odoo.writes == []


def test_the_api_refuses_without_the_typed_name_or_a_reason(odoo: FakeOdoo, administrator: Client) -> None:
    client, headers = administrator
    assert client.post(URL, json=_press(True, confirm_name="pm"), headers=headers).status_code == 400
    assert client.post(URL, json=_press(True, reason="  "), headers=headers).status_code == 400
    assert odoo.writes == []


def test_the_api_refuses_without_confirm_its_you(odoo: FakeOdoo, app: Flask) -> None:
    _account("pmadmin2", "admin", "cobalt-meadow-fennel-29")
    client, headers = sign_in(app, "pmadmin2", "cobalt-meadow-fennel-29")
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code == 204
    answer = client.post(URL, json=_press(True), headers=headers)
    assert answer.status_code == 403 and answer.get_json()["code"] == "confirm_required"
    assert odoo.writes == []


def test_the_api_blocks_allows_and_sends_the_queue(odoo: FakeOdoo, administrator: Client) -> None:
    client, headers = administrator
    answer = client.post(URL, json=_press(True), headers=headers)
    assert answer.status_code == 200, answer.get_json()
    data = answer.get_json()["data"]
    assert data["blocked"] is True and data["result"]["switched_off"] == {"shop": [1, 2], "shop2": [7]}
    queue = URL + "/send-queue"
    body = {"confirm_name": "pm-prod", "reason": "Flush", "confirm_send": True}
    assert client.post(queue, json=body, headers=headers).status_code == 409  # blocked
    answer = client.post(URL, json=_press(False, discard_stale=True), headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["result"]["discarded"] == 2
    assert client.post(queue, json={**body, "confirm_send": False}, headers=headers).status_code == 400
    answer = client.post(queue, json=body, headers=headers)
    assert answer.status_code == 200 and odoo.queue_runs == [("pm-prod", "shop"), ("pm-prod", "shop2")]


def test_settings_have_the_owner_defaults() -> None:
    assert settings.production_mail_switch is True
    assert settings.production_mail_stale_hours == 24
    assert settings.production_mail_block_alert_hours == 4


# ---------------------------------------------------------------- exact words, figures and commands


def _refusal(press: object, *args: object, **kwargs: object) -> str:
    with pytest.raises(production.SwitchError) as error:
        press(*args, **kwargs)  # type: ignore[operator]
    assert error.value.status == 409
    return str(error.value)


def test_each_refusal_says_why_in_plain_words(odoo: FakeOdoo) -> None:
    assert _refusal(production.block, "pm-stage", "ada", None, "x") == (
        "The outgoing mail switch is for production instances."
    )
    assert _refusal(production.allow, "pm-prod", "ada", None, "x") == "Outgoing mail is not blocked."
    production.block("pm-prod", "ada", None, "x")
    assert _refusal(production.block, "pm-prod", "ada", None, "x") == "Outgoing mail is blocked already."
    assert _refusal(production.send_queue, "pm-prod", "ada", None, "x") == (
        "Outgoing mail is blocked: allow it before sending the queue."
    )
    production.allow("pm-prod", "ada", None, "x")
    live.change({"production_odoo_cron_threads": -1})
    assert _refusal(production.send_queue, "pm-prod", "ada", None, "x") == (
        "Scheduled actions are off for this instance (no cron workers): the queue cannot run."
    )
    live.change({"production_odoo_cron_threads": None})
    odoo.down = True
    assert _refusal(production.send_queue, "pm-prod", "ada", None, "x") == (
        "The instance's database does not answer. Start the instance, then try again."
    )


def test_the_status_of_a_block_and_of_unreadable_figures_names_every_field(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "Migration")
    found = production.status("pm-prod")
    assert found["blocked_at"] == pytest.approx(time.time(), abs=5)
    assert found["reason"] == "Migration"
    odoo.down = True
    found = production.status("pm-prod")
    for key in ("active_servers", "waiting", "failed_24h", "oldest_waiting", "stale_waiting"):
        assert key in found and found[key] is None


def test_no_waiting_mail_has_no_oldest(odoo: FakeOdoo) -> None:
    odoo.mails.clear()
    found = production.status("pm-prod")
    assert found["waiting"] == 0 and found["oldest_waiting"] is None


def test_the_alert_starts_exactly_at_the_hours(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "x")
    at = float((production.record("pm-prod") or {})["at"])
    assert production.overdue(production.record("pm-prod"), at + 4 * HOUR) is True
    assert production.overdue(production.record("pm-prod"), at + 4 * HOUR - 1) is False
    assert production.overdue(None, at + 100 * HOUR) is False


def test_a_database_added_while_blocked_is_reported_not_switched(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "x")
    store.update_env("pm-prod", DB_NAME="shop,shop2,shop3")
    odoo.servers[("pm-prod", "shop3")] = {4: True}
    result = production.allow("pm-prod", "ada", None, "x")
    assert {"database": "shop3", "server": 4, "found": "turned on while blocked"} in result["mismatches"]
    assert "shop3" not in result["switched_on"]


def test_the_activity_log_lines_in_full(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", "10.0.0.9", "Data migration")
    odoo.servers[("pm-prod", "shop")][2] = True
    production.allow("pm-prod", "ada", "10.0.0.9", "Done", discard_stale=True)
    production.send_queue("pm-prod", "ada", "10.0.0.9", "Flush")
    entries = {e["event"]: e for e in reversed(audit.latest(10, instance="pm-prod"))}  # the newest of each
    blocked = entries["production outgoing mail blocked"]
    assert blocked["ip"] == "10.0.0.9"
    assert blocked["detail"] == (
        "Data migration | 3 active servers, 3 waiting, 1 failed in 24 hours | switched off shop:1,2 shop2:7"
    )
    allowed = entries["production outgoing mail allowed"]
    assert allowed["ip"] == "10.0.0.9"
    assert allowed["detail"] == (
        "Done | 1 active servers, 3 waiting, 1 failed in 24 hours | switched on shop:1 shop2:7 | "
        "discarded 2 waiting e-mails older than 24 hours | not as remembered: shop:2 already on"
    )
    sent = entries["production mail queue sent now"]
    assert sent["ip"] == "10.0.0.9"
    assert sent["detail"] == "Flush | 3 active servers, 1 waiting, 1 failed in 24 hours | databases shop, shop2"


def test_nothing_switched_is_said_as_none_in_the_log(odoo: FakeOdoo) -> None:
    production.block("pm-prod", "ada", None, "x")
    for servers in odoo.servers.values():
        for server in servers:
            servers[server] = True  # every server switched on by hand meanwhile
    production.allow("pm-prod", "ada", None, "y")
    odoo.run_queue = lambda name, db: False  # type: ignore[method-assign]
    production.send_queue("pm-prod", "ada", None, "z")
    entries = {e["event"]: e["detail"] for e in reversed(audit.latest(10, instance="pm-prod"))}
    assert "| switched on none |" in entries["production outgoing mail allowed"]
    assert entries["production mail queue sent now"].endswith("| databases none")


def test_the_real_layer_runs_exactly_these_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import engines

    _instance("pm-prod", "production", "shop")
    ran: list[tuple[list[str], float]] = []
    answers = iter(["t|t", "\n0|0||0", "", "3", "", "7"])
    monkeypatch.setattr(production, "capture", lambda cmd, timeout=0: ran.append((cmd, timeout)) or next(answers))
    try:
        psql = engines.of("pm-prod").exec_cmd("pm-prod", "db", "psql", "-q", "-X", "-U", "odoo", "-d", "shop", "-tA")
        assert psql[-8:] == ["psql", "-q", "-X", "-U", "odoo", "-d", "shop", "-tA"]
        layer = production.Psql()
        assert layer.snapshot("pm-prod", "shop", 12) == production.Snapshot([], 0, 0, None, 0)
        read_only = "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY"
        assert ran[0] == (
            [*psql, "-c", read_only, "-c",
             "SELECT to_regclass('ir_mail_server') IS NOT NULL, to_regclass('mail_mail') IS NOT NULL"],
            30,
        )  # fmt: skip
        assert ran[1] == (
            [*psql, "-c", read_only, "-c",
             "SELECT coalesce(string_agg(id::text, ',' ORDER BY id), '') FROM ir_mail_server WHERE active; "
             "SELECT count(*) FILTER (WHERE state = 'outgoing'), "
             "count(*) FILTER (WHERE state = 'exception' AND write_date > (now() AT TIME ZONE 'utc') - interval "
             "'24 hours'), "
             "coalesce(extract(epoch FROM min(create_date) FILTER (WHERE state = 'outgoing'))::bigint::text, ''), "
             "count(*) FILTER (WHERE state = 'outgoing' AND create_date < (now() AT TIME ZONE 'utc') - interval "
             "'12.0 hours') FROM mail_mail"],
            30,
        )  # fmt: skip
        assert layer.set_active("pm-prod", "shop", [5], True) == []
        assert ran[2] == (
            [*psql, "-c", "UPDATE ir_mail_server SET active = true WHERE id IN (5) AND NOT active RETURNING id"],
            60,
        )
        assert layer.set_active("pm-prod", "shop", [3, 4], False) == [3]
        assert ran[3][0][-1] == "UPDATE ir_mail_server SET active = false WHERE id IN (3,4) AND active RETURNING id"
        assert layer.discard_older("pm-prod", "shop", 6) == 0
        assert ran[4] == (
            [*psql, "-c",
             "UPDATE mail_mail SET state = 'cancel' WHERE state = 'outgoing' AND create_date < (now() AT TIME ZONE "
             "'utc') - interval '6.0 hours' RETURNING id"],
            60,
        )  # fmt: skip
        assert layer.run_queue("pm-prod", "shop") is True
        assert ran[5] == (
            [*psql, "-c",
             "UPDATE ir_cron SET nextcall = (now() AT TIME ZONE 'utc') WHERE active AND id = (SELECT res_id FROM "
             "ir_model_data WHERE module = 'mail' AND name = 'ir_cron_mail_scheduler_action' AND model = 'ir.cron') "
             "RETURNING id"],
            60,
        )  # fmt: skip
    finally:
        shutil.rmtree(store.folder("pm-prod"), ignore_errors=True)


def test_the_real_layer_reads_a_partial_answer_as_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    _instance("pm-prod", "production", "shop")
    answers = iter(["t|t", "8\n2"])
    monkeypatch.setattr(production, "capture", lambda cmd, timeout=0: next(answers))
    try:
        assert production.Psql().snapshot("pm-prod", "shop", 24) == production.Snapshot([8], 2, 0, None, 0)
    finally:
        shutil.rmtree(store.folder("pm-prod"), ignore_errors=True)
