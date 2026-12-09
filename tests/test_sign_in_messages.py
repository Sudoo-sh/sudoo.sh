"""Sign-in answers: one generic message for a wrong password and an unknown account, a limit on repeated wrong
passwords, and no hint about which accounts exist for a person without the right to manage accounts."""

from __future__ import annotations

import time
from typing import Any

from flask.testing import FlaskClient

from conftest import ORIGIN
from sudoo import accounts

Client = tuple[FlaskClient, dict[str, str]]


def _person() -> str:
    """A fresh account, so the failed guesses of one test do not count against another's sign-in."""
    name = f"s{time.time_ns() % 10**10}"
    accounts.create(name, "developer", "orchid-pebble-summit-73", email=f"{name}@example.com")
    return name


def _try(app: Any, username: str, password: str = "not-the-password-1") -> Any:
    return app.test_client().post("/api/v1/session", json={"username": username, "password": password}, headers=ORIGIN)


def test_a_wrong_password_and_an_unknown_account_get_the_same_answer(app: Any) -> None:
    known = _try(app, _person())
    unknown = _try(app, "nobody-by-this-name")
    assert known.status_code == unknown.status_code == 401
    assert known.get_json()["detail"] == unknown.get_json()["detail"] == "Wrong e-mail address or password."


def test_repeated_wrong_passwords_are_limited(app: Any) -> None:
    name = _person()
    answers = [_try(app, name).status_code for _ in range(accounts.THROTTLE.MAX_PER_ACCOUNT_AND_ADDRESS + 2)]
    assert answers[0] == 401
    assert answers[-1] == 429
    # the right password is refused too while the limit holds
    assert _try(app, name, "orchid-pebble-summit-73").status_code == 429


def test_asking_about_an_unknown_account_tells_a_person_without_the_right_nothing(operator: Client) -> None:
    client, headers = operator
    unknown = client.post("/api/v1/users/nobody-by-this-name/password", json={}, headers=headers)
    known = client.post("/api/v1/users/admin1/password", json={}, headers=headers)
    assert unknown.status_code == known.status_code == 403


def test_an_administrator_is_told_an_unknown_account_is_not_found(admin: Client) -> None:
    client, headers = admin
    answer = client.post("/api/v1/users/nobody-by-this-name/password", json={}, headers=headers)
    assert answer.status_code == 404


def test_wrong_current_passwords_on_a_password_change_are_limited_like_sign_in(app: Any) -> None:
    from conftest import sign_in

    name = _person()
    client, headers = sign_in(app, name, "orchid-pebble-summit-73")
    body = {"current": "not-the-password-1", "new": "violet-harbor-engine-93"}
    answers = [
        client.put("/api/v1/session/password", json=body, headers=headers).status_code
        for _ in range(accounts.THROTTLE.MAX_PER_ACCOUNT_AND_ADDRESS + 2)
    ]
    assert answers[0] == 400
    assert answers[-1] == 429
    # the right current password is refused while the limit holds, and so is a sign-in
    right = {"current": "orchid-pebble-summit-73", "new": "violet-harbor-engine-93"}
    assert client.put("/api/v1/session/password", json=right, headers=headers).status_code == 429
    assert _try(app, name, "orchid-pebble-summit-73").status_code == 429
    assert accounts.check_password(name, "orchid-pebble-summit-73")  # the password was not changed
