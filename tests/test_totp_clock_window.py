"""TOTP_CLOCK_WINDOW_STEPS (auth/totp.py): how many 30-second steps before and after the current one an authenticator
code may come from. 1 by default (as before), 0 only the current code, 2 two of each; a code still works once only."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

from sudoo.auth import totp
from sudoo.config import Settings, live

SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


@pytest.fixture(autouse=True)
def reset() -> Iterator[None]:
    yield
    live.change({"totp_clock_window_steps": None})


def _code(offset: int) -> tuple[str, int]:
    step = int(time.time() // totp.STEP_SECONDS) + offset
    return totp.code_at(SECRET, step), step


def test_default_is_one_step_as_before() -> None:
    assert Settings.model_fields["totp_clock_window_steps"].default == 1
    for offset in (-1, 0, 1):
        code, step = _code(offset)
        assert totp._matching_step(SECRET, code, 0) == step
    code, _ = _code(3)
    assert totp._matching_step(SECRET, code, 0) is None


def test_zero_accepts_only_the_current_code() -> None:
    live.change({"totp_clock_window_steps": 0})
    code, step = _code(0)
    assert totp._matching_step(SECRET, code, 0) == step
    code, _ = _code(-3)
    assert totp._matching_step(SECRET, code, 0) is None


def test_two_accepts_two_steps_each_side() -> None:
    live.change({"totp_clock_window_steps": 2})
    for offset in (-2, 2):
        code, step = _code(offset)
        assert totp._matching_step(SECRET, code, 0) == step


def test_a_used_step_is_not_accepted_again() -> None:
    live.change({"totp_clock_window_steps": 2})
    code, step = _code(-1)
    assert totp._matching_step(SECRET, code, step) is None


def test_out_of_range_values_are_refused() -> None:
    with pytest.raises(ValueError):
        Settings(totp_clock_window_steps=3)
    with pytest.raises(ValueError):
        Settings(totp_clock_window_steps=-1)
