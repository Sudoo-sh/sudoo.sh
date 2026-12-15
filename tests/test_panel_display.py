"""The display settings of the web app: PANEL_TEXT_SELECTION, PANEL_EFFECTS and PANEL_CONFETTI (the session tells the
web app) and OVERVIEW_RECENT_ACTIVITY (the Overview's own endpoint sends no entries while it is off)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from sudoo.config import live, settings
from sudoo.core import audit

Client = Any


@pytest.fixture(autouse=True)
def defaults() -> Iterator[None]:
    live.change({"overview_recent_activity": None, "panel_text_selection": None})
    yield
    live.change({"overview_recent_activity": None, "panel_text_selection": None})


def test_both_settings_are_off_by_default_and_live() -> None:
    assert settings.overview_recent_activity is False and settings.panel_text_selection is False


def test_the_overview_has_no_entries_while_the_setting_is_off(admin: Client) -> None:
    audit.record("ada", None, "overview off test")
    answer = admin[0].get("/api/v1/overview/activity")
    assert answer.status_code == 200
    assert answer.get_json()["data"] == {"enabled": False, "entries": []}
    # the audit log itself is not affected
    found = admin[0].get("/api/v1/audit?event=overview+off+test").get_json()["data"]
    assert [entry["event"] for entry in found] == ["overview off test"]


def test_the_overview_sends_the_last_ten_entries_newest_first_while_it_is_on(admin: Client) -> None:
    for number in range(12):
        audit.record("ada", None, "overview on test", detail=str(number))
    live.change({"overview_recent_activity": True})
    data = admin[0].get("/api/v1/overview/activity").get_json()["data"]
    assert data["enabled"] is True and len(data["entries"]) == 10
    stamps = [entry["ts"] for entry in data["entries"]]
    assert stamps == sorted(stamps, reverse=True)
    assert all(entry["event"] == "overview on test" for entry in data["entries"])
    live.change({"overview_recent_activity": False})
    assert admin[0].get("/api/v1/overview/activity").get_json()["data"]["entries"] == []


def test_the_overview_entries_need_the_audit_permission(operator: Client) -> None:
    for value in (False, True):
        live.change({"overview_recent_activity": value})
        assert operator[0].get("/api/v1/overview/activity").status_code == 403


def test_the_session_tells_the_web_app_about_text_selection(admin: Client) -> None:
    assert admin[0].get("/api/v1/session").get_json()["data"]["text_selection"] is False
    live.change({"panel_text_selection": True})
    assert admin[0].get("/api/v1/session").get_json()["data"]["text_selection"] is True


def test_the_session_tells_the_web_app_about_the_interface_effects(admin: Client) -> None:
    try:
        assert settings.panel_effects is True and settings.panel_confetti is True
        assert admin[0].get("/api/v1/session").get_json()["data"]["effects"] == {"on": True, "confetti": True}
        live.change({"panel_confetti": False})
        assert admin[0].get("/api/v1/session").get_json()["data"]["effects"] == {"on": True, "confetti": False}
        # with the effects off there is no confetti either, whatever PANEL_CONFETTI says
        live.change({"panel_effects": False, "panel_confetti": True})
        assert admin[0].get("/api/v1/session").get_json()["data"]["effects"] == {"on": False, "confetti": False}
    finally:
        live.change({"panel_effects": None, "panel_confetti": None})
