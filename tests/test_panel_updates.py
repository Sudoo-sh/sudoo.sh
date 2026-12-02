"""Updating the panel from the panel (panel_updates.py, Task 104): the version classes, the latest release, planning an
update (now, at a time, in the next default window), the standing rule, and the major gate: a major update never
runs by itself, whoever planned it, until a super admin confirms it or UPDATE_AUTO_MAJOR is on."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo import maintenance, panel_updates
from sudoo.config import live, settings
from sudoo.hub import client
from sudoo.storage import storage

DAY = 86400


@pytest.fixture(autouse=True)
def clean(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def wipe() -> None:
        for collection in (maintenance.COLLECTION, panel_updates.COLLECTION):
            for key in list(storage().all(collection)):
                storage().delete(collection, key)

    wipe()
    live.change({"timezone": "UTC"})
    monkeypatch.setattr(client, "sudoo_version", lambda: "3.4.1")
    yield
    wipe()
    live.change({"timezone": None, "update_auto_rule": None, "update_auto_major": None, "update_release_source": None})


def test_the_class_of_an_update_comes_from_the_numbers() -> None:
    assert panel_updates.classify("3.4.1", "3.4.2") == "patch"
    assert panel_updates.classify("3.4.1", "3.5.0") == "minor"
    assert panel_updates.classify("3.4.1", "4.0.0") == "major"
    assert panel_updates.classify("3.4.1", "v4.0.0") == "major"
    assert panel_updates.classify("3.4.1", "3.4.1") is None
    assert panel_updates.classify("3.4.1", "3.4.0") is None
    assert panel_updates.classify("3.4.1", "latest") is None
    assert panel_updates.classify("dev", "3.5.0") is None
    assert panel_updates.classify("3.4.1", "3.5.0-rc1") == "minor"


def test_a_release_is_remembered_with_its_notes_and_a_bad_version_is_refused() -> None:
    found = panel_updates.record_release("v3.5.0", "Notes.", "https://github.com/x/y/releases/tag/v3.5.0", "github")
    assert found["version"] == "3.5.0" and (panel_updates.latest() or {})["notes"] == "Notes."
    assert panel_updates.record_release("3.6.0", "n", "http://insecure.example/", "github")["url"] is None
    with pytest.raises(panel_updates.UpdateError):
        panel_updates.record_release("soon", "", None, "github")


def test_nothing_leaves_the_panel_while_the_release_source_is_off() -> None:
    assert settings.update_release_source == "off"
    with pytest.raises(panel_updates.UpdateError) as refused:
        panel_updates.check_now()
    assert refused.value.status == 409


def test_a_release_answer_is_read_and_a_draft_or_oversized_one_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"update_release_source": "github"})
    seen: list[str] = []

    class Answer:
        def __init__(self, body: bytes) -> None:
            self.body = body

        def __enter__(self) -> Answer:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, limit: int) -> bytes:
            return self.body[:limit]

    def answering(body: bytes) -> Any:
        def open_(request: Any, timeout: float) -> Answer:
            seen.append(request.full_url)
            return Answer(body)

        return open_

    good = json.dumps({"tag_name": "v3.6.0", "body": "What changed.", "html_url": "https://github.com/a/b/releases/1"})
    monkeypatch.setattr(panel_updates._OPENER, "open", answering(good.encode()))
    assert panel_updates.check_now()["version"] == "3.6.0"
    assert seen == ["https://api.github.com/repos/Sudoo-sh/sudoo-panel/releases/latest"]
    monkeypatch.setattr(
        panel_updates._OPENER, "open", answering(json.dumps({"tag_name": "v3.7.0", "draft": True}).encode())
    )
    with pytest.raises(panel_updates.UpdateError):
        panel_updates.check_now()
    monkeypatch.setattr(panel_updates._OPENER, "open", answering(b"x" * (panel_updates.ANSWER_MAX + 5)))
    with pytest.raises(panel_updates.UpdateError):
        panel_updates.check_now()


def test_the_release_check_does_not_follow_a_redirect() -> None:
    """The docstring says no redirects are followed: a 3xx from the source is an error, the target is never asked."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    asked: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            if self.path == "/start":
                self.send_response(302)
                self.send_header("Location", "/elsewhere")
                self.end_headers()
            else:
                body = json.dumps({"tag_name": "v9.9.9"}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            return None

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/start")  # noqa: S310
        with pytest.raises(urllib.error.HTTPError) as caught:
            panel_updates._OPENER.open(request, timeout=5)  # noqa: S310
        assert caught.value.code == 302 and asked == ["/start"]
    finally:
        server.shutdown()
        server.server_close()


def test_update_now_plans_the_soonest_start_and_a_chosen_time_is_kept() -> None:
    now = time.time()
    soon = panel_updates.propose("3.5.0", "root", "now", now=now)
    assert soon["status"] == "scheduled" and soon["version"] == "3.5.0"
    assert abs(soon["window_start"] - (now + int(settings.maintenance_lead_minutes) * 60)) < 2
    later = panel_updates.propose("3.5.0", "root", "at", start=now + 2 * DAY, now=now)
    assert later["id"] == soon["id"] and abs(later["window_start"] - (now + 2 * DAY)) < 2
    assert len([i for i in storage().all(maintenance.COLLECTION).values() if i["version"] == "3.5.0"]) == 1
    with pytest.raises(panel_updates.UpdateError):
        panel_updates.propose("3.4.1", "root", "now", now=now)
    with pytest.raises(panel_updates.UpdateError):
        panel_updates.propose("3.6.0", "root", "at", start=now + 90 * DAY, now=now)


def test_a_major_update_never_starts_unconfirmed() -> None:
    now = time.time()
    held = panel_updates.propose("4.0.0", panel_updates.RULE_WHO, "window", now=now)
    assert held["status"] == "proposed" and panel_updates.needs_confirmation(held)
    maintenance.tick(now=now + 30 * DAY - 3600)
    assert (maintenance.get(held["id"]) or {})["status"] == "proposed"  # not even given a default window
    assert maintenance.start_run(held["id"]) is False
    scheduled = maintenance._set_window(held["id"], now + 60, "panel", "admin", now)  # noqa: SLF001 - an admin's choice
    assert scheduled["status"] == "scheduled" and panel_updates.needs_confirmation(scheduled)
    assert maintenance.start_run(held["id"]) is False
    maintenance.tick(now=now + 3600)
    assert (maintenance.get(held["id"]) or {})["status"] == "scheduled"  # still waiting, not running


def test_a_super_admins_press_confirms_a_major_update_and_the_setting_allows_it_for_the_rule() -> None:
    now = time.time()
    confirmed = panel_updates.propose("4.0.0", "root", "at", start=now + DAY, now=now)
    assert confirmed["status"] == "scheduled" and confirmed["confirmed_by"] == "root"
    assert not panel_updates.needs_confirmation(confirmed)
    live.change({"update_auto_major": True})
    other = panel_updates.propose("5.0.0", panel_updates.RULE_WHO, "window", now=now)
    assert other["status"] == "scheduled" and not panel_updates.needs_confirmation(other)


def test_the_standing_rule_plans_minor_and_patch_updates_in_the_default_window_once() -> None:
    now = time.time()
    panel_updates.record_release("3.5.0", "n", None, "github", now)
    assert panel_updates.auto_rule(now) is None  # off
    live.change({"update_auto_rule": "window"})
    planned = panel_updates.auto_rule(now)
    assert planned is not None and planned["status"] == "scheduled" and planned["window_source"] == "default"
    assert panel_updates.auto_rule(now) is None  # not planned twice
    panel_updates.record_release("4.0.0", "n", None, "github", now)
    major = panel_updates.auto_rule(now)
    assert major is not None and major["status"] == "proposed"  # announced, waiting for a super admin


def test_a_hub_planned_major_update_is_held_the_same_way() -> None:
    now = int(time.time())
    code, why = maintenance.receive(
        "cmd-1",
        {
            "maintenance_id": "0b9f2d1e-7c1a-4f7e-9d2b-3a4c5d6e7f80",
            "kind": "panel_update",
            "scope": "panel",
            "targets": [],
            "version": "9.0.0",
            "reason": {"en": "Update.", "ar": "تحديث."},
            "estimated_minutes": 30,
            "earliest_start": now,
            "deadline": now + 7 * DAY,
            "required": True,
        },
    )
    assert (code, why) == ("done", None)
    item = maintenance.get("0b9f2d1e-7c1a-4f7e-9d2b-3a4c5d6e7f80") or {}
    assert panel_updates.needs_confirmation(item)
    assert maintenance.start_run(item["id"]) is False


def test_the_api_is_for_super_admins_and_plans_updates(admin: Any, operator: Any) -> None:
    web, headers = admin
    assert web.get("/api/v1/updates").status_code == 200
    other, other_headers = operator
    assert other.get("/api/v1/updates").status_code == 403
    assert (
        other.post("/api/v1/updates/plan", json={"version": "3.5.0", "mode": "now"}, headers=other_headers).status_code
        == 403
    )
    assert web.post("/api/v1/updates/check", json={}, headers=headers).status_code == 409  # the source is off
    refused = web.post("/api/v1/updates/plan", json={"version": "3.4.0", "mode": "now"}, headers=headers)
    assert refused.status_code == 409
    planned = web.post("/api/v1/updates/plan", json={"version": "4.0.0", "mode": "now"}, headers=headers)
    assert planned.status_code == 200
    data = planned.get_json()["data"]
    assert data["history"][0]["version"] == "4.0.0" and data["history"][0]["status"] == "scheduled"
    panel_updates.record_release("4.0.0", "Big.", None, "github")
    shown = web.get("/api/v1/updates").get_json()["data"]
    assert (
        shown["latest"]["class"] == "major" and shown["current"] == "3.4.1" and shown["planned"]["version"] == "4.0.0"
    )
    assert shown["needs_confirmation"] is False  # a super admin pressed the button
    bad = web.post("/api/v1/updates/plan", json={"version": "4.1.0", "mode": "at", "start": "soon"}, headers=headers)
    assert bad.status_code == 400


# ---------------------------------------------------------------- the background check and the e-mail


@pytest.fixture
def people(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[tuple[str, str, dict[str, Any]]]]:
    """Two super admins (one with Arabic), an admin, e-mail set up; every e-mail the panel would send."""
    import sudoo.mail
    from sudoo import accounts

    class Ready:
        ready = True

    sent: list[tuple[str, str, dict[str, Any]]] = []
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: Ready())
    monkeypatch.setattr(sudoo.mail, "send", lambda to, key, **values: sent.append((to, key, values)))
    names = ("pu-root-en", "pu-root-ar", "pu-admin")
    for name, role in zip(names, ("super_admin", "super_admin", "admin"), strict=True):
        accounts.create(name, role, f"lantern-orchard-cobalt-{name}", first_name=name, email=f"{name}@example.com")
    accounts.update("pu-root-ar", language="ar")
    yield sent
    for name in names:
        accounts.delete(name)


def test_super_admins_are_told_once_per_new_version(people: list[Any]) -> None:
    panel_updates.record_release("3.5.0", "n", None, "github")
    assert panel_updates.announce() >= 2
    recipients = {to: key for to, key, _ in people if to.startswith("pu-")}
    assert recipients == {
        "pu-root-en@example.com": "panel_update_available",
        "pu-root-ar@example.com": "panel_update_available_ar",
    }
    values = next(v for to, _, v in people if to == "pu-root-en@example.com")
    assert values["version"] == "3.5.0" and values["current"] == "3.4.1" and values["kind"] == "minor"
    assert (
        "super admin starts it" in values["approval"]
        and values["link"] in ("", "/updates")
        or "/updates" in values["link"]
    )
    before = len(people)
    assert panel_updates.announce() == 0 and len(people) == before  # the same version is not announced again
    panel_updates.record_release("3.5.1", "n", None, "github")
    assert panel_updates.announce() >= 2  # a newer version is


def test_a_major_version_says_it_waits_and_an_old_version_is_not_announced(people: list[Any]) -> None:
    panel_updates.record_release("4.0.0", "n", None, "github")
    assert panel_updates.announce() >= 2
    assert people[0][2]["kind"] == "major" and "confirms it" in people[0][2]["approval"]
    assert "تأكيد" in panel_updates.approval_words("major", True) or "يؤكّده" in panel_updates.approval_words(
        "major", True
    )
    people.clear()
    panel_updates.record_release("3.4.1", "n", None, "github")
    assert panel_updates.announce() == 0 and people == []


def test_nothing_is_marked_while_e_mail_is_not_set_up(people: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    import sudoo.mail

    class NotReady:
        ready = False

    panel_updates.record_release("3.5.0", "n", None, "github")
    monkeypatch.setattr(sudoo.mail, "mailer", lambda: NotReady())
    assert panel_updates.announce() == 0 and people == []

    class Ready:
        ready = True

    monkeypatch.setattr(sudoo.mail, "mailer", lambda: Ready())
    assert panel_updates.announce() >= 2  # tried again when e-mail works


def test_the_background_check_asks_at_most_every_six_hours_and_only_when_on(
    people: list[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int] = []

    def fetch() -> tuple[str, str, str | None]:
        asked.append(1)
        return "v3.5.0", "notes", None

    monkeypatch.setattr(panel_updates, "fetch_release", fetch)
    panel_updates.refresh(now=1_000_000.0)
    assert asked == [] and people == []  # the source is off
    live.change({"update_release_source": "github"})
    panel_updates.refresh(now=1_000_000.0)
    assert asked == [1] and len(people) >= 2
    sent_first = len(people)
    panel_updates.refresh(now=1_000_000.0 + 3600)
    assert asked == [1]
    panel_updates.refresh(now=1_000_000.0 + panel_updates.CHECK_EVERY_SECONDS + 1)
    assert asked == [1, 1] and len(people) == sent_first  # asked again, not announced again


def test_a_failed_background_check_is_not_repeated_sooner_and_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    live.change({"update_release_source": "github"})
    asked: list[int] = []

    def failing() -> tuple[str, str, str | None]:
        asked.append(1)
        raise panel_updates.UpdateError("down", 502)

    monkeypatch.setattr(panel_updates, "fetch_release", failing)
    panel_updates.refresh(now=5_000_000.0)
    panel_updates.refresh(now=5_000_000.0 + 60)
    assert asked == [1]
