"""core/shared.py SharedWindow, the throttle every worker process shares: processes racing for the last places never
let in more than the limit; the access-rule wrong-code count, the e-mail code limits and the invitation limit use it,
with their limits as settings; and it fails closed when the storage cannot be used."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
from typing import Any

import pytest

from sudoo.auth import email_sign_in
from sudoo.config import live
from sudoo.core.shared import SharedWindow
from sudoo.web.v1 import access_rules as endpoint

CHILD = textwrap.dedent(
    """
    import json, sys, time
    from sudoo.core.shared import SharedWindow
    start = float(sys.argv[1])
    while time.time() < start:
        time.sleep(0.001)
    window = SharedWindow("throttle_test_race")
    print(json.dumps([window.allow("k", 5, 60) for _ in range(8)]))
    """
)


def test_processes_racing_for_the_last_places_never_exceed_the_limit() -> None:
    window = SharedWindow("throttle_test_race")
    window.clear()
    start = str(time.time() + 2.0)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    procs = [subprocess.Popen([sys.executable, "-c", CHILD, start], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) for _ in range(4)]  # fmt: skip
    answers: list[bool] = []
    for p in procs:
        out, err = p.communicate(timeout=90)
        assert p.returncode == 0, err
        answers += json.loads(out)
    assert answers.count(True) == 5 and len(answers) == 32
    assert window.wait_seconds("k", 5, 60) > 0
    window.clear()


def test_a_window_forgets_and_clear_resets(monkeypatch: pytest.MonkeyPatch) -> None:
    window = SharedWindow("throttle_test_forget")
    window.clear()
    assert [window.allow("a", 2, 1) for _ in range(3)] == [True, True, False]
    assert window.allow("b", 2, 1)  # another key has its own count
    time.sleep(1.1)
    assert window.allow("a", 2, 1)
    window.clear()


def test_it_fails_closed_when_the_storage_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    window = SharedWindow("throttle_test_closed")

    def broken() -> Any:
        raise OSError("storage unavailable")

    monkeypatch.setattr("sudoo.core.shared.storage", broken)
    assert window.allow("a", 5, 60) is False
    assert window.full("a", 5, 60) is True
    assert window.wait_seconds("a", 5, 60) == 60


def test_the_email_code_limits_count_in_the_storage_and_follow_the_setting() -> None:
    email_sign_in.SEND_LIMIT.clear()
    live.change({"email_code_sends_per_hour": 2})
    try:
        assert [email_sign_in.SEND_LIMIT.allow("203.0.113.9") for _ in range(3)] == [True, True, False]
        assert email_sign_in.SEND_LIMIT.full("203.0.113.9")
        live.change({"email_code_sends_per_hour": 3})  # an administrator raises it: applies at once
        assert email_sign_in.SEND_LIMIT.allow("203.0.113.9")
    finally:
        live.change(dict.fromkeys(live.overrides()))
        email_sign_in.SEND_LIMIT.clear()


CHILD_RULES = textwrap.dedent(
    """
    import json, sys, time
    from sudoo.web.v1 import access_rules as endpoint
    start = float(sys.argv[1])
    while time.time() < start:
        time.sleep(0.001)
    print(json.dumps([endpoint._reserve_try(("someone", "prod1")) for _ in range(8)]))
    """
)


def test_the_try_is_taken_before_the_code_is_checked_so_racing_requests_check_at_most_the_limit() -> None:
    endpoint._WRONG.clear()
    start = str(time.time() + 3.0)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    procs = [subprocess.Popen([sys.executable, "-c", CHILD_RULES, start], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) for _ in range(4)]  # fmt: skip
    answers: list[bool] = []
    for p in procs:
        out, err = p.communicate(timeout=90)
        assert p.returncode == 0, err
        answers += json.loads(out)
    assert answers.count(True) == 5 and len(answers) == 32  # ACCESS_RULE_WRONG_CODES: no more codes are checked
    endpoint._WRONG.clear()


def test_a_right_code_gives_its_try_back_and_the_limit_follows_the_setting() -> None:
    endpoint._WRONG.clear()
    key = ("someone", "prod1")
    try:
        assert [endpoint._reserve_try(key) for _ in range(5)] == [True] * 5
        assert not endpoint._reserve_try(key)  # all five tries are used: the sixth is refused unchecked
        live.change({"access_rule_wrong_codes": 6})
        assert endpoint._reserve_try(key)
        endpoint._give_back_try(key)  # that code was right
        assert endpoint._reserve_try(key)  # its try is free again
        assert not endpoint._reserve_try(key)
    finally:
        live.change(dict.fromkeys(live.overrides()))
        endpoint._WRONG.clear()


def test_the_access_rule_tries_fail_closed_when_the_storage_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> Any:
        raise OSError("storage unavailable")

    monkeypatch.setattr("sudoo.core.shared.storage", broken)
    assert endpoint._reserve_try(("someone", "prod1")) is False
