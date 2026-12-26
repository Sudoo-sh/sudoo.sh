"""The live stream (web/v1/events.py) of a project shut by its client: a person it is shut to receives no event of
that project (instance, job, build), not when connected and not after a reconnect with Last-Event-ID; the client and
the people it lets in still do."""

# ruff: noqa: F811

from __future__ import annotations

import asyncio
import json
from collections import deque
from typing import Any

import pytest
from aiohttp.test_utils import TestClient, TestServer
from flask import Flask

from sudoo.config import settings
from sudoo.core import events
from sudoo.projects import clients
from sudoo.web.v1.events import make_app
from test_client_portal import PASSWORD, _sign_in, project  # noqa: F401

TOPICS = "instance,job,build"


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "closed_projects_shut", True)
    monkeypatch.setattr(settings, "closed_shut_super_admin", False)


def _cookie(app: Flask, name: str) -> dict[str, str]:
    web, _ = _sign_in(app, name)
    cookie = web.get_cookie("sudoo_session")
    assert cookie is not None
    return {"Cookie": f"sudoo_session={cookie.value}"}


def _frames(raw: str) -> list[dict[str, str]]:
    frames = []
    for block in raw.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line and not line.startswith(":"))
        if "event" in fields:
            frames.append(fields)
    return frames


def _publish(project_id: str, tag: str) -> None:
    """One event of each kind for the project's main branch: its instance, a job on it and a build."""
    events.publish("instance", "cp-main", {"name": "cp-main", "tag": tag})
    events.publish("job", f"job-{tag}", {"instance": "cp-main", "status": "running", "tag": tag})
    events.publish("build", f"build-{tag}", {"project": project_id, "branch": "main", "tag": tag, "messages": []})
    events.publish("job", f"job-{tag}-other", {"instance": "cp-other", "status": "running", "tag": "other"})


async def _listen(client: TestClient, headers: dict[str, str], expect: int, publish: Any = None) -> tuple[str, int]:
    """Open the stream, publish, read until `expect` events came (or a short quiet wait when none are expected)."""
    response = await client.get(f"/api/v1/events?topics={TOPICS}", headers=headers)
    assert response.status == 200
    if publish:
        publish()
    raw = b""
    try:
        while expect <= 0 or len(_frames(raw.decode())) < expect:  # expect 0: read until the stream is quiet
            raw += await asyncio.wait_for(response.content.readany(), 1.0 if expect <= 0 else 5)
    except TimeoutError:
        pass
    response.close()
    return raw.decode(), max([int(f["id"]) for f in _frames(raw.decode()) if "id" in f] or [0])


def _tags(raw: str) -> list[str]:
    return [json.loads(f["data"])["data"].get("tag", "") for f in _frames(raw)]


def test_a_shut_project_sends_no_event_to_who_it_is_shut_to_and_still_does_to_the_client(
    app: Flask, project: str, on: None
) -> None:
    clients.set_switch(project, None, "closed", "cp-client")
    staff = _cookie(app, "cp-admin")
    client = _cookie(app, "cp-client")

    async def scenario() -> tuple[str, str]:
        async with TestClient(TestServer(make_app(app))) as stream:
            shut_out, _ = await _listen(stream, staff, 0, lambda: _publish(project, "live"))
            let_in, _ = await _listen(stream, client, 3, lambda: _publish(project, "live"))
            return shut_out, let_in

    shut_out, let_in = asyncio.run(scenario())
    assert "cp-main" not in shut_out and "build-live" not in shut_out and 'job-live"' not in shut_out
    assert {f["event"] for f in _frames(let_in)} == {"instance", "job", "build"}
    assert "cp-main" in let_in


def test_a_reconnect_with_last_event_id_does_not_replay_a_shut_project_to_who_it_is_shut_to(
    app: Flask, project: str, on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # a history of its own, large enough: in a full run, events other tests leave publishing could otherwise push
    # this test's own events out of the 1000 kept, and the reconnect would get "reset" instead of the replay
    monkeypatch.setattr(events.BUS, "_recent", deque(maxlen=100_000))
    staff = _cookie(app, "cp-admin")
    client = _cookie(app, "cp-client")

    async def scenario() -> tuple[str, str, str, str]:
        async with TestClient(TestServer(make_app(app))) as stream:
            await _listen(stream, staff, 0)  # a first connection: nothing yet
            last = events.BUS.last_id  # where that connection stood: the reconnect asks for what came after
            _publish(project, "while-open")  # the project is open here: staff may have seen these
            clients.set_switch(project, None, "closed", "cp-client")
            _publish(project, "after-close")  # published after the client shut it
            again = {**staff, "Last-Event-ID": str(last)}
            replay_staff, _ = await _listen(stream, again, 0)
            replay_client, _ = await _listen(stream, {**client, "Last-Event-ID": str(last)}, 0)
            clients.set_allow(project, ["cp-admin"], "cp-client")
            replay_allowed, _ = await _listen(stream, again, 0)
            return replay_staff, replay_client, replay_allowed, str(last)

    replay_staff, replay_client, replay_allowed, _ = asyncio.run(scenario())
    assert "cp-main" not in replay_staff and "build-after-close" not in replay_staff
    assert 'job-after-close"' not in replay_staff and 'job-while-open"' not in replay_staff
    assert "cp-other" in replay_staff  # another project's events still arrive: the stream is not cut off
    assert "build-after-close" in replay_client and "build-while-open" in replay_client
    assert "build-after-close" in replay_allowed  # the client let the person in: the replay reaches them again


def test_notification_and_forwarded_output_events_of_a_shut_project_do_not_reach_who_it_is_shut_to(
    app: Flask, project: str, on: None
) -> None:
    from sudoo.core.events import Event
    from sudoo.web.v1 import events as stream

    staff = {"name": "cp-admin", "role": "admin"}
    notice = {"id": "ch1", "last": {"kind": "production_down", "ok": False}}
    output = {"instance": "cp-main", "line": "log text"}
    shown_before = [
        stream.for_caller(staff, Event(1, "notification", project, notice), notice),
        stream.for_caller(staff, Event(2, "job.output", "job-x", output), output),
    ]
    assert shown_before == [notice, output]  # open project: an administrator still receives them
    clients.set_switch(project, None, "closed", "cp-client")
    assert stream.for_caller(staff, Event(3, "notification", project, notice), notice) is None
    assert stream.for_caller(staff, Event(4, "job.output", "job-x", output), output) is None
    assert stream.for_caller(staff, Event(5, "unlisted-topic", "k", {"a": 1}), {"a": 1}) is None


def test_a_client_account_reads_its_logs_in_the_portal_only(app: Flask, project: str) -> None:
    client, staff = _cookie(app, "cp-client"), _cookie(app, "cp-admin")

    async def scenario() -> tuple[int, int, int]:
        async with TestClient(TestServer(make_app(app))) as stream:
            path = "/api/v1/instances/cp-main/logs/stream"
            answers = [await stream.get(path, headers=who) for who in (client, staff)]
            events_of_its_own = await stream.get("/api/v1/events?topics=instance", headers=client)
            for answer in (*answers, events_of_its_own):
                answer.close()
            return answers[0].status, answers[1].status, events_of_its_own.status

    assert asyncio.run(scenario()) == (403, 200, 200)


def test_an_open_stream_follows_the_rights_of_its_caller(project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import accounts, api_tokens
    from sudoo.projects import access
    from sudoo.web.v1 import events as stream
    from sudoo.web.v1 import log_stream

    accounts.create("cp-reader", "developer", "saffron-bridge-willow-84")
    token = api_tokens.create("cp reader", "read", "cp-reader")
    token_id = next(str(t["id"]) for t in api_tokens.all_tokens() if t["name"] == "cp reader")
    assert token
    user = {"name": "api:cp reader", "role": "viewer", "token_id": token_id, "owner": "cp-reader"}
    try:
        assert stream._still_allowed(user, None)
        monkeypatch.setattr(access, "instance_refusal", lambda *_: None)
        assert log_stream._still_reads(user, None, "cp-main")
        monkeypatch.setattr(access, "instance_refusal", lambda *_: (404, "This instance does not exist."))
        assert not log_stream._still_reads(user, None, "cp-main")
        monkeypatch.setattr(access, "instance_refusal", lambda *_: None)
        accounts.update("cp-reader", disabled=True)
        assert not stream._still_allowed(user, None) and not log_stream._still_reads(user, None, "cp-main")
    finally:
        api_tokens.revoke(token_id)
        accounts.delete("cp-reader")


def test_an_open_stream_ends_when_the_role_changes_and_opens_again_with_the_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from sudoo.web.v1 import events as stream

    now = {"name": "cp-admin", "role": "admin"}
    monkeypatch.setattr(stream, "user_of_session", lambda *_, **__: dict(now))
    session: dict[str, Any] = {"user": "cp-admin"}
    assert stream._still_allowed({"name": "cp-admin", "role": "admin"}, session)
    now["role"] = "viewer"
    assert not stream._still_allowed({"name": "cp-admin", "role": "admin"}, session)


def test_a_session_that_must_finish_its_set_up_opens_no_stream() -> None:
    from sudoo.web.security import stream_refusal

    person = {"name": "cp-admin", "role": "admin"}
    assert stream_refusal(person, {"restricted": True}, "/api/v1/events")
    assert stream_refusal(person, {}, "/api/v1/events") is None
    assert stream_refusal(person, None, "/api/v1/events") is None


def test_events_that_need_a_right_reach_only_who_still_holds_it() -> None:
    from sudoo.core.events import Event
    from sudoo.web.v1 import events as stream

    [topic, *_] = stream.RESTRICTED
    event = Event(1, topic, "k", {"id": "k"})
    assert stream.for_caller({"name": "cp-admin", "role": "admin"}, event, {"id": "k"}) is not None
    assert stream.for_caller({"name": "cp-dev1", "role": "viewer"}, event, {"id": "k"}) is None
