"""Personal preferences (preferences.py, web/v1/preferences.py): kept per person, checked, limited in size."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import sign_in
from sudoo import accounts, preferences, projects
from sudoo.config import live
from sudoo.storage import storage

URL = "/api/v1/account/preferences"


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    yield
    for key in list(storage().all(preferences.COLLECTION)):
        storage().delete(preferences.COLLECTION, key)
    live.change(dict.fromkeys(live.overrides()))


def _viewer(app: Flask) -> tuple[FlaskClient, dict[str, str]]:
    if accounts.get("prefviewer") is None:
        accounts.create("prefviewer", "viewer", "harbour-tulip-quartz-58")
    return sign_in(app, "prefviewer", "harbour-tulip-quartz-58")


def test_starts_empty_and_lists_the_keys(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, _ = admin
    answer = client.get(URL).get_json()
    assert answer["data"] == {}
    assert "notifications" in answer["meta"]["keys"] and answer["meta"]["max_bytes"] == 16 * 1024


def test_put_sets_the_keys_given_and_keeps_the_others(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    assert client.put(URL, json={"projects.view": "list"}, headers=headers).status_code == 200
    answer = client.put(URL, json={"sidebar.favourites": ["/projects", "/projects"]}, headers=headers)
    assert answer.get_json()["data"] == {"projects.view": "list", "sidebar.favourites": ["/projects"]}
    # null: back to the default
    answer = client.put(URL, json={"projects.view": None}, headers=headers)
    assert answer.get_json()["data"] == {"sidebar.favourites": ["/projects"]}
    assert client.get(URL).get_json()["data"] == {"sidebar.favourites": ["/projects"]}


def test_notification_choices(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    choice = {
        "events": {"build_failed": {"sound": True, "toast": True, "desktop": False}, "push_received": {"sound": False}},
        "volume": 40,
        "scope": "mine",
        "quiet": {"on": True, "from": "22:00", "to": "07:30"},
        "muted": False,
        "desktop": True,
    }
    answer = client.put(URL, json={"notifications": choice}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["notifications"] == choice


@pytest.mark.parametrize(
    "body",
    [
        {"unknown.key": 1},
        {"projects.view": "table"},
        {"projects.view": 1},
        {"audit.size": True},
        {"audit.size": 75},
        {"audit.sort": "-password"},
        {"sidebar.favourites": ["https://example.com/"]},
        {"sidebar.favourites": "/projects"},
        {"sidebar.folded": ["Bad Name"]},
        {"notifications": {"volume": 101}},
        {"notifications": {"volume": "50"}},
        {"notifications": {"scope": "nobody"}},
        {"notifications": {"quiet": {"from": "25:00"}}},
        {"notifications": {"events": {"build_failed": {"sound": "yes"}}}},
        {"notifications": {"events": {"deploy": {"sound": True}}}},
        {"notifications": {"extra": True}},
        {"projects.filters": {"status": "x" * 101}},
        {},
    ],
)
def test_wrong_values_are_refused(admin: tuple[FlaskClient, dict[str, str]], body: dict[str, object]) -> None:
    client, headers = admin
    answer = client.put(URL, json=body, headers=headers)
    assert answer.status_code == 400, body
    assert client.get(URL).get_json()["data"] == {}


def test_a_list_is_refused(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    assert client.put(URL, json=["projects.view"], headers=headers).status_code == 400


def test_size_limit(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    live.change({"preferences_max_kb": 4})
    long = [f"/{'a' * 190}{i:03d}" for i in range(30)]  # about 6 KB
    answer = client.put(URL, json={"sidebar.favourites": long}, headers=headers)
    assert answer.status_code == 413
    assert client.get(URL).get_json()["data"] == {}


def test_each_person_has_their_own(app: Flask, admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    client.put(URL, json={"projects.view": "list"}, headers=headers)
    other, other_headers = _viewer(app)
    assert other.get(URL).get_json()["data"] == {}
    other.put(URL, json={"projects.view": "grid"}, headers=other_headers)
    assert client.get(URL).get_json()["data"] == {"projects.view": "list"}


def test_reset(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    client.put(URL, json={"projects.view": "list"}, headers=headers)
    assert client.delete(URL, headers=headers).status_code == 204
    assert client.get(URL).get_json()["data"] == {}


def test_needs_a_session_and_the_csrf_token(app: Flask, admin: tuple[FlaskClient, dict[str, str]]) -> None:
    assert app.test_client().get(URL).status_code == 401
    client, _ = admin
    assert client.put(URL, json={"projects.view": "list"}, headers={"Origin": "http://localhost"}).status_code == 403


def test_deleting_the_account_deletes_them(app: Flask) -> None:
    accounts.create("prefgone", "viewer", "lantern-violet-cobalt-73")
    preferences.change("prefgone", {"projects.view": "list"})
    accounts.delete("prefgone")
    assert preferences.get("prefgone") == {}


def test_search_history_keeps_only_recent_ids_is_private_and_clears_on_opt_out(
    app: Flask, admin: tuple[FlaskClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(preferences, "time", SimpleNamespace(time=lambda: now))
    client, headers = admin
    project = projects.create(
        repository="Acme/Search", odoo_version="18.0", edition="community", origin="linked", user="t", name="Olive"
    )
    entries = [
        {"id": "project:olive", "at": now - 5},
        {"id": "page:/projects", "at": now - 1},
        {"id": "page:/projects", "at": now - 10},
        {"id": "page:/help", "at": now - preferences.SEARCH_HISTORY_SECONDS - 1},
    ]
    enabled: dict[str, object] = {"enabled": True, "entries": entries}
    reply = client.put(URL, json={"search_history": enabled}, headers=headers)
    assert reply.status_code == 200
    assert reply.get_json()["data"]["search_history"] == {"enabled": True, "entries": [entries[1], entries[0]]}
    viewer, _ = _viewer(app)
    assert "search_history" not in viewer.get(URL).get_json()["data"]
    projects.remove(project["id"])
    assert client.get(URL).get_json()["data"]["search_history"]["entries"] == [entries[1]]
    assert client.put(URL, json={"projects.view": "grid"}, headers=headers).status_code == 200
    stored = storage().get(preferences.COLLECTION, "admin1")
    assert stored is not None and stored["values"]["search_history"]["entries"] == [entries[1]]
    off = client.put(URL, json={"search_history": {"enabled": False, "entries": entries}}, headers=headers)
    assert off.status_code == 200
    assert client.get(URL).get_json()["data"]["search_history"] == {"enabled": False, "entries": []}


@pytest.mark.parametrize(
    "entries",
    [
        [{"id": "page:/help", "at": 0}] * 51,
        [{"id": "page:/help", "at": True}],
        [{"id": "page:/help", "at": 0, "query": "private test text"}],
        [{"id": "action:restart:demo", "at": 0}],
        [{"id": "page:/settings?email=fake@example.test", "at": 0}],
    ],
)
def test_search_history_refuses_over_limit_and_extra_data(
    admin: tuple[FlaskClient, dict[str, str]], entries: list[dict[str, object]]
) -> None:
    client, headers = admin
    reply = client.put(URL, json={"search_history": {"enabled": True, "entries": entries}}, headers=headers)
    assert reply.status_code == 400
    assert "search_history" not in client.get(URL).get_json()["data"]


def test_search_history_follows_the_admin_default_until_the_person_chooses(
    admin: tuple[FlaskClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(preferences, "time", SimpleNamespace(time=lambda: now))
    client, headers = admin
    entries = [{"id": "page:/projects", "at": now - 1}]
    assert client.get("/api/v1/session").get_json()["data"]["search_history"] == {"enabled": True, "default": True}
    unchosen = client.put(URL, json={"search_history": {"enabled": None, "entries": entries}}, headers=headers)
    assert unchosen.status_code == 200
    assert unchosen.get_json()["data"]["search_history"] == {"enabled": None, "entries": entries}

    live.change({"search_history_default": False})
    assert client.get("/api/v1/session").get_json()["data"]["search_history"] == {"enabled": True, "default": False}
    assert "search_history" not in client.get(URL).get_json()["data"]  # off by default now: nothing shown
    again = client.put(URL, json={"search_history": {"enabled": None, "entries": entries}}, headers=headers)
    assert "search_history" not in again.get_json()["data"]
    assert "search_history" not in (storage().get(preferences.COLLECTION, "admin1") or {}).get("values", {})

    chosen = client.put(URL, json={"search_history": {"enabled": True, "entries": entries}}, headers=headers)
    assert chosen.get_json()["data"]["search_history"] == {"enabled": True, "entries": entries}  # own choice wins
    live.change({"search_history_default": True})
    client.put(URL, json={"search_history": {"enabled": False, "entries": entries}}, headers=headers)
    assert client.get(URL).get_json()["data"]["search_history"] == {"enabled": False, "entries": []}


def test_search_history_switched_off_for_everyone_keeps_nothing(
    admin: tuple[FlaskClient, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_800_000_000
    monkeypatch.setattr(preferences, "time", SimpleNamespace(time=lambda: now))
    client, headers = admin
    entries = [{"id": "page:/projects", "at": now - 1}]
    kept = client.put(URL, json={"search_history": {"enabled": True, "entries": entries}}, headers=headers)
    assert kept.get_json()["data"]["search_history"]["entries"] == entries
    live.change({"search_history_enabled": False})
    assert client.get("/api/v1/session").get_json()["data"]["search_history"]["enabled"] is False
    assert client.get(URL).get_json()["data"]["search_history"] == {"enabled": True, "entries": []}
    client.put(URL, json={"search_history": {"enabled": True, "entries": entries}}, headers=headers)
    stored = storage().get(preferences.COLLECTION, "admin1")
    assert stored is not None and stored["values"]["search_history"]["entries"] == []
    live.change({"search_history_enabled": True})
    assert client.get(URL).get_json()["data"]["search_history"]["entries"] == []


def test_a_persons_own_columns_per_list(admin: tuple[FlaskClient, dict[str, str]]) -> None:
    client, headers = admin
    choice = {"projects": {"hidden": ["address", "address"], "shown": ["branches"]}, "accounts": {"hidden": []}}
    answer = client.put(URL, json={"columns": choice}, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert answer.get_json()["data"]["columns"] == {
        "projects": {"hidden": ["address"], "shown": ["branches"]},
        "accounts": {"hidden": []},
    }


@pytest.mark.parametrize(
    "columns",
    [
        ["projects"],
        {"Bad List": {"hidden": []}},
        {"projects": {"order": ["a"]}},
        {"projects": {"hidden": "address"}},
        {"projects": {"hidden": ["<b>"]}},
        {"projects": {"hidden": [f"c{n}" for n in range(41)]}},
        {f"list{n}": {"hidden": []} for n in range(21)},
    ],
)
def test_bad_columns_are_refused(admin: tuple[FlaskClient, dict[str, str]], columns: object) -> None:
    client, headers = admin
    assert client.put(URL, json={"columns": columns}, headers=headers).status_code == 400
