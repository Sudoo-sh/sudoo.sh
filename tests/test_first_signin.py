"""ORDERS_FIRST_SIGNIN: how a store customer first signs in (sales/first_signin.py). The Odoo itself is a fake: the
script is checked as text and run through a fake job."""

from __future__ import annotations

from typing import Any

import pytest

from sudoo.config import live
from sudoo.core import audit
from sudoo.sales import first_signin, notify


class FakeJob:
    def __init__(self, code: int = 0) -> None:
        self.code, self.ran = code, []

    def run_unchecked(self, cmd: list[str], timeout: float | None = None, input: str | None = None) -> int:
        self.ran.append((cmd, input))
        return self.code


@pytest.fixture(autouse=True)
def reset() -> Any:
    yield
    live.change({"orders_first_signin": "odoo_invite", "orders_first_signin_access": "admin"})


@pytest.fixture
def fake_odoo(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import odoo

    monkeypatch.setattr(odoo, "databases", lambda name: ["acme"])
    monkeypatch.setattr(odoo, "run_cmd", lambda name, *args: ["odoo", name, *args])


ORDER = {"id": "o1", "customer_name": "Acme Trading", "customer_email": "huda@acme.example", "instance": "acme"}


def test_the_defaults_are_the_invitation_and_an_administrator() -> None:
    from sudoo.config import Settings

    assert Settings().orders_first_signin == "odoo_invite" and Settings().orders_first_signin_access == "admin"


def test_none_does_nothing(fake_odoo: None) -> None:
    live.change({"orders_first_signin": "none"})
    job = FakeJob()
    assert first_signin.invite(job, ORDER, "acme") == "skipped" and job.ran == []  # type: ignore[arg-type]
    assert notify._signin_note(ORDER)(False) == ""  # noqa: SLF001 - the e-mail says nothing more


def test_seller_sends_does_nothing_but_the_e_mail_says_so(fake_odoo: None) -> None:
    live.change({"orders_first_signin": "seller_sends"})
    job = FakeJob()
    assert first_signin.invite(job, ORDER, "acme") == "skipped" and job.ran == []  # type: ignore[arg-type]
    assert "follow" in notify._signin_note(ORDER)(False)  # noqa: SLF001


def test_odoo_invite_runs_the_script_in_the_customers_database(fake_odoo: None) -> None:
    live.change({"orders_first_signin": "odoo_invite"})
    job = FakeJob()
    assert first_signin.invite(job, ORDER, "acme") == "invited"  # type: ignore[arg-type]
    cmd, script = job.ran[0]
    assert cmd == ["odoo", "acme", "shell", "-d", "acme"]
    assert "huda@acme.example" in script and "action_reset_password" in script
    assert "'password'" not in script  # none is set or sent by us: the customer sets it from Odoo's invitation
    assert "base.group_system" in script and "if True" in script  # the default access is an administrator
    compile(script, "<odoo shell>", "exec")


def test_the_access_setting_changes_what_the_user_may_do(fake_odoo: None) -> None:
    live.change({"orders_first_signin": "odoo_invite", "orders_first_signin_access": "user"})
    job = FakeJob()
    first_signin.invite(job, ORDER, "acme")  # type: ignore[arg-type]
    assert "if False" in job.ran[0][1]


def test_an_existing_user_and_a_failure_are_told_apart_and_never_raise(fake_odoo: None) -> None:
    live.change({"orders_first_signin": "odoo_invite"})
    assert first_signin.invite(FakeJob(first_signin.EXISTS), ORDER, "acme") == "exists"  # type: ignore[arg-type]
    assert first_signin.invite(FakeJob(1), ORDER, "acme") == "failed"  # type: ignore[arg-type]
    assert audit.search({"event": "order first sign-in"})[0]


def test_no_address_means_no_invitation(fake_odoo: None) -> None:
    live.change({"orders_first_signin": "odoo_invite"})
    job = FakeJob()
    assert first_signin.invite(job, {**ORDER, "customer_email": "", "customer": ""}, "acme") == "skipped"  # type: ignore[arg-type]
    assert job.ran == []


def test_the_e_mail_promises_an_invitation_only_when_one_went_out() -> None:
    live.change({"orders_first_signin": "odoo_invite"})
    assert notify._signin_note(ORDER)(False) == ""  # noqa: SLF001 - nothing recorded: no promise
    failed = {**ORDER, "first_signin": {"result": "failed"}}
    assert notify._signin_note(failed)(False) == ""  # noqa: SLF001
    sent = {**ORDER, "first_signin": {"result": "invited"}}
    assert "invitation" in notify._signin_note(sent)(False)  # noqa: SLF001
    assert "your own Odoo address" in notify._signin_note(sent)(False)  # noqa: SLF001 - not mistaken for spam
    assert notify._signin_note(sent)(True) != notify._signin_note(sent)(False)  # noqa: SLF001 - Arabic
