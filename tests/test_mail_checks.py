"""Mail checks (mailcatcher/inbound.py, instances/mail_status.py, web/v1/mail_checks.py): test inbound e-mails into
one staging or development instance only (MAIL_INBOUND_TEST, off by default), and production's outgoing mail
status (MAIL_STATUS_PRODUCTION, on). Docker never runs."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.instance_helpers import make_instance, remove

from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.instances import mail_status, monitor
from sudoo.mailcatcher import inbound

Client = tuple[FlaskClient, dict[str, str]]
MADE: list[str] = []
FIELDS = {"alias": "support", "from": "customer@example.com", "subject": "Help", "body": "It broke."}


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield from remove(MADE)
    for key in ("mail_inbound_test", "mail_inbound_domain", "mail_status_production", "mail_daily_limit"):
        live.change({key: None})


def test_inbound_is_off_by_default_and_never_for_production() -> None:
    assert settings.mail_inbound_test is False
    assert "switched off" in (inbound.refusal({"STAGE": "staging"}) or "")
    live.change({"mail_inbound_test": True})
    assert inbound.refusal({"STAGE": "staging"}) is None
    assert inbound.refusal({"STAGE": "development"}) is None
    assert "never production" in (inbound.refusal({"STAGE": "production"}) or "")


def test_the_address_needs_the_domain() -> None:
    assert inbound.address("acme-qa") is None
    live.change({"mail_inbound_domain": "Inbound.Example.com"})
    assert inbound.address("acme-qa") == "acme-qa@inbound.example.com"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"alias": "a b"}, "alias"),
        ({"alias": ""}, "alias"),
        ({"from": "not-an-address"}, "sender"),
        ({"subject": ""}, "subject"),
        ({"subject": "two\nlines"}, "subject"),
        ({"subject": "x" * 201}, "subject"),
        ({"body": "x" * (inbound.BODY_MAX + 1)}, "text"),
    ],
)
def test_the_form_is_checked(change: dict[str, str], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        inbound.clean({**FIELDS, **change})


def test_clean_keeps_the_fields() -> None:
    assert inbound.clean({**FIELDS, "subject": " Help "}) == FIELDS


def test_the_script_carries_the_fields_as_data_only() -> None:
    sneaky = {**FIELDS, "body": "'); import os; os.system('x') #"}
    code = inbound.script(sneaky)
    ast.parse(code)  # valid Python
    tree = ast.parse(code)
    # the only place the fields appear is the one JSON string given to json.loads
    strings = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert any("os.system" in s and s.startswith("{") for s in strings)
    assert "message_process" in code and "env.cr.commit()" in code


class _Odoo:
    """Just enough of an Odoo shell's env for the script: the catch-all domain, the alias domains and incoming mail."""

    def __init__(self, catchall: str = "", alias_domain: str = "", fail: bool = False) -> None:
        self.catchall, self.alias_domain, self.fail = catchall, alias_domain, fail
        self.received: list[bytes] = []
        self.done: list[str] = []
        self.cr = self

    def commit(self) -> None:
        self.done.append("commit")

    def rollback(self) -> None:
        self.done.append("rollback")

    def __contains__(self, model: str) -> bool:
        return model == "mail.alias.domain" and bool(self.alias_domain)

    def __getitem__(self, model: str) -> Any:
        odoo = self

        class Model:
            name = odoo.alias_domain

            def sudo(self) -> Any:
                return self

            def get_param(self, key: str) -> str:
                assert (model, key) == ("ir.config_parameter", "mail.catchall.domain")
                return odoo.catchall

            def search(self, domain: list[Any], limit: int) -> Any:
                assert model == "mail.alias.domain" and domain == [] and limit == 1
                return self

            def message_process(self, route: object, raw: bytes) -> None:
                assert model == "mail.thread" and route is False
                if odoo.fail:
                    raise ValueError("no route " + "y" * 400)
                odoo.received.append(raw)

        return Model()


def _run(code: str, odoo: _Odoo, capsys: pytest.CaptureFixture[str]) -> str:
    exec(compile(code, "inbound", "exec"), {"env": odoo})  # noqa: S102 - the script the panel generates
    return capsys.readouterr().out


def test_the_script_hands_odoo_the_e_mail(capsys: pytest.CaptureFixture[str]) -> None:
    import email

    odoo = _Odoo(catchall="acme.example")
    assert _run(inbound.script(FIELDS), odoo, capsys).strip() == "SUDOO_INBOUND_DELIVERED"
    assert odoo.done == ["commit"] and len(odoo.received) == 1
    message = email.message_from_bytes(odoo.received[0])
    assert message["From"] == "customer@example.com" and message["To"] == "support@acme.example"
    assert message["Subject"] == "Help" and message.get_payload().strip() == "It broke."
    assert message["Message-Id"].endswith("@sudoo.test>")
    alias = _Odoo(alias_domain="alias.example")
    _run(inbound.script({**FIELDS, "body": ""}), alias, capsys)
    assert email.message_from_bytes(alias.received[0])["To"] == "support@alias.example"
    nowhere = _Odoo()
    _run(inbound.script(FIELDS), nowhere, capsys)
    assert email.message_from_bytes(nowhere.received[0])["To"] == "support@localhost"


def test_the_script_rolls_back_and_says_why_when_odoo_refuses(capsys: pytest.CaptureFixture[str]) -> None:
    odoo = _Odoo(fail=True)
    with pytest.raises(SystemExit) as stopped:
        _run(inbound.script(FIELDS), odoo, capsys)
    assert odoo.done == ["rollback"] and not odoo.received
    assert str(stopped.value) == "Odoo did not accept the e-mail: no route " + "y" * 291


def test_scrub_removes_addresses() -> None:
    assert mail_status.scrub("550 user bob@example.com unknown\n at x") == "550 user (address) unknown at x"
    assert len(mail_status.scrub("x" * 1000)) == mail_status.ERROR_MAX


def test_parse_counts_adds_up_the_states() -> None:
    out = "n_sent|10\nn_exception|2\nn_bounce|1\nn_ready|3\ntoday|4\nqueued|5\nbroken\nn_sent|x\n"
    assert mail_status.parse_counts(out) == {"sent": 10, "failed": 3, "queued": 8, "sent_today": 4}
    assert mail_status.parse_counts("") == {"sent": 0, "failed": 0, "queued": 0, "sent_today": 0}


def test_parse_last_error() -> None:
    assert mail_status.parse_last_error("1700000000|Connection refused for a@b.co") == {
        "at": 1700000000,
        "text": "Connection refused for (address)",
    }
    assert mail_status.parse_last_error("") is None
    assert mail_status.parse_last_error("soon|x") is None
    assert mail_status.parse_last_error("5|") == {"at": 5, "text": None}


def test_counts_sql_uses_the_days_as_a_number() -> None:
    assert "interval '7 days'" in mail_status.counts_sql(7)


def test_status_without_a_running_database_is_not_measured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(monitor.STATUS, "ms-prod", {"db_running": False})
    found = mail_status.status("ms-prod")
    assert found["measured"] is False and found["sent"] is None and found["daily_limit"] is None


def test_status_asks_the_instance_database_and_reports_what_it_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import engines
    from sudoo.core import shell
    from sudoo.instances import odoo

    live.change({"mail_daily_limit": 500})
    monkeypatch.setitem(monitor.STATUS, "ms-prod", {"db_running": True})
    monkeypatch.setattr(odoo, "databases", lambda name: ["prod-db", "other"])
    asked: list[list[str]] = []

    class Engine:
        def exec_cmd(self, name: str, service: str, *command: str) -> list[str]:
            assert (name, service) == ("ms-prod", "db")
            asked.append(list(command))
            return list(command)

    answers = {
        mail_status.counts_sql(7): "n_sent|10\ntoday|2\nqueued|1",
        mail_status.LAST_ERROR_SQL: "5|refused a@b.co",
    }
    monkeypatch.setattr(engines, "of", lambda name: Engine())
    monkeypatch.setattr(shell, "capture", lambda command: answers[command[-1]])
    assert mail_status.status("ms-prod") == {
        "days": 7, "daily_limit": 500, "measured": True, "sent": 10, "failed": 0, "queued": 1, "sent_today": 2,
        "last_error": {"at": 5, "text": "refused (address)"},
    }  # fmt: skip
    assert asked[0] == ["psql", "-U", "odoo", "-d", "prod-db", "-tA", "-F", "|", "-c", mail_status.counts_sql(7)]
    answers[mail_status.counts_sql(7)] = ""  # the database answered nothing: not measured
    found = mail_status.status("ms-prod")
    assert found["measured"] is False and found["sent"] is None and found["last_error"] is None


def test_counts_sql_reads_each_state_of_the_period() -> None:
    sql = mail_status.counts_sql(3)
    for part in ("'n_' || notification_status", "notification_type = 'email'", "interval '3 days'",
                 "GROUP BY notification_status", "SELECT 'today'", "notification_status = 'sent'",
                 "date_trunc('day', now())", "SELECT 'queued'", "state = 'outgoing'"):  # fmt: skip
        assert part in sql
    assert "state = 'exception'" in mail_status.LAST_ERROR_SQL and "LIMIT 1" in mail_status.LAST_ERROR_SQL


def test_the_api_sends_a_test_e_mail_into_staging(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    make_instance(MADE, "mc-qa", "staging")
    assert client.post("/api/v1/instances/mc-qa/inbound-mail", json=FIELDS, headers=headers).status_code == 409
    live.change({"mail_inbound_test": True, "mail_inbound_domain": "in.example.com"})
    read = client.get("/api/v1/instances/mc-qa/inbound-mail").get_json()["data"]
    assert read == {"enabled": True, "reason": None, "address": "mc-qa@in.example.com"}
    started: list[Any] = []
    monkeypatch.setattr(jobs, "start", lambda *a, **k: started.append(a) or jobs.Job("mc-qa", "x", "inbound-mail", "t"))
    bad = client.post("/api/v1/instances/mc-qa/inbound-mail", json={**FIELDS, "alias": "a b"}, headers=headers)
    assert bad.status_code == 400 and not started
    answer = client.post("/api/v1/instances/mc-qa/inbound-mail", json=FIELDS, headers=headers)
    assert answer.status_code == 202 and started[0][3] is inbound.deliver
    assert (
        client.get("/api/v1/audit?limit=2").get_json()["data"][0]["event"] == "test e-mail delivered into an instance"
    )


def test_the_api_refuses_a_test_e_mail_into_production(admin: Client) -> None:
    client, headers = admin
    make_instance(MADE, "mc-prod", "production")
    live.change({"mail_inbound_test": True})
    assert client.post("/api/v1/instances/mc-prod/inbound-mail", json=FIELDS, headers=headers).status_code == 409
    assert client.get("/api/v1/instances/mc-prod/inbound-mail").get_json()["data"]["enabled"] is False


def test_the_mail_status_is_for_production(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = admin
    make_instance(MADE, "mc-prod2", "production")
    make_instance(MADE, "mc-dev", "development")
    monkeypatch.setattr(mail_status, "status", lambda name: {"days": 7, "measured": True, "sent": 3})
    assert client.get("/api/v1/instances/mc-dev/mail-status").get_json()["data"] == {"enabled": False}
    found = client.get("/api/v1/instances/mc-prod2/mail-status").get_json()["data"]
    assert found == {"enabled": True, "days": 7, "measured": True, "sent": 3}
    live.change({"mail_status_production": False})
    assert client.get("/api/v1/instances/mc-prod2/mail-status").get_json()["data"] == {"enabled": False}


def test_parse_counts_reads_every_waiting_state_and_adds_repeated_lines() -> None:
    out = "n_process|2\nn_pending|3\nn_sent|1\nn_sent|4\nbroken\nn_bounce|2\n"
    assert mail_status.parse_counts(out) == {"sent": 5, "failed": 2, "queued": 5, "sent_today": 0}
    assert mail_status.parse_last_error("7|a|b") == {"at": 7, "text": "a|b"}
