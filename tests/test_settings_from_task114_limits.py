"""Task 114, class A with a safe range: the replay windows of signed requests and the size guards are settings that
default to what they were, keep a floor and a ceiling, and take effect when changed. They are security settings: only a
super admin changes them, after confirming (web/v1/settings.py SENSITIVE)."""

from __future__ import annotations

import time
import zipfile
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import api_tokens, plugin_manager
from sudoo.config import Settings, live
from sudoo.hub import crypto
from sudoo.premium import loader
from sudoo.repo_guard import files
from sudoo.web.v1 import settings as settings_routes
from sudoo.webshell import sessions

LIMITS = [
    ("api_clock_skew_seconds", 300, 30, 900),
    ("hub_answer_skew_seconds", 300, 30, 900),
    ("premium_max_unpacked_mb", 400, 50, 2048),
    ("plugin_max_package_mb", 25, 5, 200),
    ("plugin_max_unpacked_mb", 200, 20, 1024),
    ("addon_xml_max_mb", 20, 1, 100),
    ("webshell_input_max_kb", 64, 4, 1024),
]


@pytest.fixture
def restore() -> Iterator[None]:
    yield
    live.change({key: today for key, today, _low, _high in LIMITS})


@pytest.mark.parametrize(("key", "today", "low", "high"), LIMITS)
def test_the_default_is_what_was_fixed_before_and_the_range_is_kept(key: str, today: int, low: int, high: int) -> None:
    assert getattr(Settings(), key) == today
    for bad in (low - 1, high + 1):
        with pytest.raises(ValueError):
            Settings.model_validate({key: bad})
    assert getattr(Settings.model_validate({key: low}), key) == low
    assert getattr(Settings.model_validate({key: high}), key) == high


def test_each_one_is_a_security_setting_that_needs_a_super_admin_and_a_confirmation() -> None:
    for key, *_ in LIMITS:
        assert key in settings_routes.SENSITIVE


def test_a_signed_request_is_refused_beyond_the_window_and_the_window_follows_the_setting(restore: None) -> None:
    token, secret = api_tokens.create("limits-token", "read", "admin1")

    def attempt(age: int, nonce: str) -> None:
        stamp = str(int(time.time()) - age)
        message = api_tokens.string_to_sign(stamp, nonce, "GET", "/api/v1/projects", b"", None)
        api_tokens.verify(
            f"Bearer {token}", stamp, nonce, api_tokens.sign(secret, message), "GET", "/api/v1/projects", b""
        )

    attempt(200, "limits-nonce-0000001")  # inside the default 300 seconds
    with pytest.raises(PermissionError, match="300 seconds"):
        attempt(400, "limits-nonce-0000002")
    live.change({"api_clock_skew_seconds": 600})
    attempt(400, "limits-nonce-0000003")  # a wider window lets it in
    live.change({"api_clock_skew_seconds": 60})
    with pytest.raises(PermissionError, match="60 seconds"):
        attempt(200, "limits-nonce-0000004")


def test_the_hub_answer_window_follows_the_setting(restore: None) -> None:
    from test_marketplace import ANSWER_SIGNATURE, HUB_KID, HUB_PUBLIC, _answer

    keys = {HUB_KID: crypto.public_key_from_b64url(HUB_PUBLIC)}
    late = _answer(now=1793534400.0 + 400)
    with pytest.raises(crypto.AnswerError, match="300 seconds"):
        crypto.verify_answer(keys, ANSWER_SIGNATURE, **late)
    live.change({"hub_answer_skew_seconds": 600})
    assert crypto.verify_answer(keys, ANSWER_SIGNATURE, **late) == HUB_KID


class _Archive:
    """Only the list of members: a package whose parts are large, without making large files."""

    def __init__(self, megabytes: int) -> None:
        info = zipfile.ZipInfo("src/part.py")
        info.file_size = megabytes * 1024 * 1024
        self._infos = [info]

    def infolist(self) -> list[zipfile.ZipInfo]:
        return self._infos


def test_the_unpacked_size_of_a_plugin_follows_the_setting(restore: None) -> None:
    assert plugin_manager._members(_Archive(150))  # type: ignore[arg-type]  # noqa: SLF001
    live.change({"plugin_max_unpacked_mb": 100})
    with pytest.raises(plugin_manager.PluginRefused, match="too large once unpacked"):
        plugin_manager._members(_Archive(150))  # type: ignore[arg-type]  # noqa: SLF001
    live.change({"plugin_max_unpacked_mb": 400})
    assert plugin_manager._members(_Archive(300))  # type: ignore[arg-type]  # noqa: SLF001


def test_the_unpacked_size_of_a_premium_package_follows_the_setting(restore: None) -> None:
    assert loader._members(_Archive(300), True)  # type: ignore[arg-type]  # noqa: SLF001
    live.change({"premium_max_unpacked_mb": 100})
    with pytest.raises(loader.PremiumRefused, match="too large once unpacked"):
        loader._members(_Archive(300), True)  # type: ignore[arg-type]  # noqa: SLF001


def test_the_web_shell_input_limit_follows_the_setting(restore: None) -> None:
    assert sessions.max_input_bytes() == 64 * 1024
    live.change({"webshell_input_max_kb": 8})
    assert sessions.max_input_bytes() == 8 * 1024


def test_the_xml_limit_is_written_into_the_check_file_of_a_guarded_repository(restore: None) -> None:
    assert "MAX_XML_BYTES = 20000000" in files.script()
    live.change({"addon_xml_max_mb": 5})
    written: Any = files.script()
    assert "MAX_XML_BYTES = 5000000" in written and "MAX_XML_BYTES = 20_000_000" not in written
