"""The Suggestions board (sales/suggestions.py, web/v1/suggestions.py): the company's own people submit, vote and
comment; leads set the status with a reply; client accounts and API tokens never reach it; off by its setting."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from flask import Flask

from sales_support import client_of, person, project, signed_in, wipe
from sudoo.config import live
from sudoo.core import audit
from sudoo.sales import team


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    wipe()
    live.change(dict.fromkeys(live.overrides()))
    yield
    live.change(dict.fromkeys(live.overrides()))
    wipe()


def test_submit_vote_comment_and_a_lead_answers(app: Flask, admin: Any) -> None:
    author, author_headers = signed_in(app, person("idea1", "developer"))
    made = author.post("/api/v1/suggestions", json={"title": "A Product for clinics", "body": "Appointments",
                                                    "kind": "product"}, headers=author_headers)  # fmt: skip
    assert made.status_code == 201
    found = made.get_json()["data"]
    assert found["votes"] == 1 and found["voted"] and found["status"] == "new"
    suggestion_id = found["id"]

    other, other_headers = signed_in(app, person("idea2", "member"))
    voted = other.post(f"/api/v1/suggestions/{suggestion_id}/vote", json={"on": True}, headers=other_headers)
    assert voted.get_json()["data"]["votes"] == 2
    again = other.post(f"/api/v1/suggestions/{suggestion_id}/vote", json={"on": True}, headers=other_headers)
    assert again.get_json()["data"]["votes"] == 2  # one vote per person
    commented = other.post(f"/api/v1/suggestions/{suggestion_id}/comments", json={"text": "Yes please"},
                           headers=other_headers)  # fmt: skip
    assert commented.status_code == 201 and commented.get_json()["data"]["comments"][0]["text"] == "Yes please"

    # not a lead: cannot set the status, cannot delete someone else's
    refused = other.post(f"/api/v1/suggestions/{suggestion_id}/status", json={"status": "planned", "reply": "x"},
                         headers=other_headers)  # fmt: skip
    assert refused.status_code == 403
    assert other.delete(f"/api/v1/suggestions/{suggestion_id}", headers=other_headers).status_code == 403
    assert other.get("/api/v1/suggestions").get_json()["meta"]["lead"] is False

    # a lead named in Selling settings answers; a reply is needed
    team.save("admin1", leads=["idea2"])
    assert other.post(f"/api/v1/suggestions/{suggestion_id}/status", json={"status": "planned"},
                      headers=other_headers).status_code == 400  # fmt: skip
    answered = other.post(f"/api/v1/suggestions/{suggestion_id}/status",
                          json={"status": "planned", "reply": "Next quarter"}, headers=other_headers)  # fmt: skip
    assert answered.get_json()["data"]["reply"]["text"] == "Next quarter"
    assert audit.search({"event": "suggestion planned"})[0]
    # the author cannot change it any more once answered
    assert author.patch(f"/api/v1/suggestions/{suggestion_id}", json={"title": "x"},
                        headers=author_headers).status_code == 409  # fmt: skip


def test_client_accounts_never_reach_the_board(app: Flask) -> None:
    head = client_of(project(), "ideaclient")
    client, headers = signed_in(app, head)
    assert client.get("/api/v1/suggestions").status_code == 403
    assert client.post("/api/v1/suggestions", json={"title": "x"}, headers=headers).status_code == 403


def test_the_board_can_be_turned_off(app: Flask) -> None:
    live.change({"suggestions_enabled": False})
    client, _ = signed_in(app, person("idea3", "developer"))
    assert client.get("/api/v1/suggestions").status_code == 404


def test_most_votes_first(app: Flask) -> None:
    client, headers = signed_in(app, person("idea4", "developer"))
    first = client.post("/api/v1/suggestions", json={"title": "One"}, headers=headers).get_json()["data"]
    second = client.post("/api/v1/suggestions", json={"title": "Two"}, headers=headers).get_json()["data"]
    other, other_headers = signed_in(app, person("idea5", "developer"))
    other.post(f"/api/v1/suggestions/{first['id']}/vote", json={"on": True}, headers=other_headers)
    listed = client.get("/api/v1/suggestions").get_json()["data"]
    assert [s["id"] for s in listed] == [first["id"], second["id"]]
