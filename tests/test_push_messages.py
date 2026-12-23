"""Instant updates: a repository's own webhook (triggers/push_messages.py), its page (web/v1/github.py), and reading
a repository less often while its push messages are proven to arrive (triggers/arrivals.py)."""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
import time
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import urlencode

import pytest
from flask.testing import FlaskClient
from tests.instance_helpers import clear, make_instance

from sudoo import exposure, limits, projects, triggers
from sudoo.config import Settings, settings
from sudoo.core import audit, jobs
from sudoo.core.state import STATE
from sudoo.instances import store
from sudoo.projects import automation, previews
from sudoo.repos import github, github_app, readings
from sudoo.storage import storage
from sudoo.triggers import arrivals, polling, push_messages
from sudoo.triggers.github_app import GitHubAppWebhook

Client = tuple[FlaskClient, dict[str, str]]
SHOP, OTHER = "acme/push-shop", "acme/push-other"
NAME = "push-shop"
_numbers = itertools.count(1)


def commit() -> str:
    return hashlib.sha256(f"{next(_numbers)}-{time.time_ns()}".encode()).hexdigest()[:40]


def _forget() -> None:
    for rid in (SHOP, OTHER):
        storage().delete(push_messages.COLLECTION, rid)
        arrivals.forget(rid)
    arrivals._read_at.clear()
    readings.forget()
    getattr(limits.limiter(), "_counts", {}).clear()


@pytest.fixture(autouse=True)
def nothing_kept(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    _forget()
    monkeypatch.setattr(exposure, "address", lambda name: "https://panel.example.com/")
    yield
    _forget()


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """The updates asked for; the instance NAME follows the main branch of SHOP."""
    found: list[tuple[str, str]] = []
    monkeypatch.setattr(triggers, "request_update", lambda name, reason: found.append((name, reason)))
    monkeypatch.setattr(push_messages.RepositoryMessages, "instances_following",
                        staticmethod(lambda repo, branch: [NAME] if (repo, branch) == (SHOP, "main") else []))  # fmt: skip
    return found


class Sender:
    """What the code host does with an address and a secret."""

    def __init__(self, client: FlaskClient, made: dict[str, Any]) -> None:
        self.client, self.made = client, made
        self.path = made["address"].removeprefix("https://panel.example.com")

    def send(self, payload: Any, event: str = "push", secret: str | None = None, delivery: str | None = None,
             body: bytes | None = None, kind: str = "application/json") -> Any:  # fmt: skip
        body = json.dumps(payload).encode() if body is None else body
        key = (self.made["secret"] if secret is None else secret).encode()
        headers = {"X-Hub-Signature-256": "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest(),
                   "X-GitHub-Event": event, "X-GitHub-Delivery": delivery or commit()}  # fmt: skip
        return self.client.post(self.path, data=body, headers=headers, content_type=kind)


def push(after: str | None = None, repo: str = SHOP, branch: str = "main", **more: Any) -> dict[str, Any]:
    about = {"full_name": repo.replace("acme", "Acme"), "pushed_at": int(time.time())}
    return {"ref": f"refs/heads/{branch}", "before": commit(), "after": after or commit(), "repository": about, **more}


def set_up(admin: Client, repo: str = SHOP) -> Sender:
    client, headers = admin
    answer = client.post("/api/v1/push-messages", json={"repo": repo}, headers=headers)
    assert answer.status_code == 201, answer.get_json()
    return Sender(client, answer.get_json()["data"])


def shown(admin: Client, repo: str = SHOP) -> dict[str, Any]:
    listed = admin[0].get("/api/v1/push-messages").get_json()["data"]
    return next(entry for entry in listed if entry["repo"] == repo)


# ---------------------------------------------------------------- the page


def test_each_repository_gets_its_own_secret_shown_once_and_kept_encrypted(admin: Client) -> None:
    shop, other = set_up(admin, "https://github.com/Acme/Push-Shop"), set_up(admin, OTHER)
    assert shop.made["name"] == "Acme/Push-Shop" and shop.made["state"] == "waiting"
    assert shop.made["new_page_url"] == "https://github.com/Acme/Push-Shop/settings/hooks/new"
    assert len(shop.made["secret"]) == 64 and shop.made["secret"] != other.made["secret"]
    assert shop.made["address"] != other.made["address"]
    listing = admin[0].get("/api/v1/push-messages").get_data(as_text=True)
    kept = json.dumps(storage().get(push_messages.COLLECTION, SHOP))
    entries = json.dumps(storage().logs(limit=50), default=str)
    for place in (listing, kept, entries):
        assert shop.made["secret"] not in place
    again = admin[0].post("/api/v1/push-messages", json={"repo": SHOP}, headers=admin[1])
    assert again.status_code == 409 and "github" not in again.get_data(as_text=True).lower()


def test_only_people_who_manage_repository_access_see_it(admin: Client, operator: Client) -> None:
    set_up(admin)
    client, headers = operator
    assert client.get("/api/v1/push-messages").status_code == 403
    assert client.post("/api/v1/push-messages", json={"repo": OTHER}, headers=headers).status_code == 403
    assert client.post(f"/api/v1/push-messages/{SHOP}/secret", headers=headers).status_code == 403
    assert client.delete(f"/api/v1/push-messages/{SHOP}", headers=headers).status_code == 403


def test_a_projects_repository_is_for_the_people_who_manage_the_project(
    admin: Client, operator: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(admin)
    from sudoo import roles
    from sudoo.projects import access

    role = roles.permissions
    monkeypatch.setattr(roles, "permissions", lambda name: role(name) | {"github.manage"})
    monkeypatch.setattr(projects, "by_repository", lambda rid: {"id": "push-shop"} if rid == SHOP else None)
    allowed = access.allowed
    monkeypatch.setattr(access, "allowed", lambda user, permission, project=None, *more: (
        False if project == {"id": "push-shop"} else allowed(user, permission, project, *more)))  # fmt: skip
    client, headers = operator
    assert client.get("/api/v1/push-messages").status_code == 200
    assert SHOP not in client.get("/api/v1/push-messages").get_data(as_text=True)
    assert client.post("/api/v1/push-messages", json={"repo": SHOP}, headers=headers).status_code == 403
    assert client.post(f"/api/v1/push-messages/{SHOP}/secret", headers=headers).status_code == 403
    assert client.delete(f"/api/v1/push-messages/{SHOP}", headers=headers).status_code == 403
    assert client.post("/api/v1/push-messages", json={"repo": OTHER}, headers=headers).status_code == 201


def test_a_new_secret_ends_the_old_one_and_removing_ends_the_address(
    admin: Client, asked: list[tuple[str, str]]
) -> None:
    client, headers = admin
    sender = set_up(admin)
    assert sender.send(push()).status_code == 200 and shown(admin)["state"] == "working"
    made = client.post(f"/api/v1/push-messages/{SHOP}/secret", headers=headers).get_json()["data"]
    assert made["address"] == sender.made["address"] and made["secret"] != sender.made["secret"]
    assert shown(admin)["state"] == "waiting"  # proven again with the new secret
    assert sender.send(push()).status_code == 401
    assert sender.send(push(), secret=made["secret"]).status_code == 200
    assert client.delete(f"/api/v1/push-messages/{SHOP}", headers=headers).status_code == 204
    assert sender.send(push(), secret=made["secret"]).status_code == 401
    assert arrivals.get(SHOP) is None and len(asked) == 2
    assert client.delete(f"/api/v1/push-messages/{SHOP}", headers=headers).status_code == 404
    assert client.post(f"/api/v1/push-messages/{SHOP}/secret", headers=headers).status_code == 404


def test_the_page_says_when_the_panels_address_changed(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    set_up(admin)
    assert shown(admin)["address_changed"] is False
    monkeypatch.setattr(exposure, "address", lambda name: "https://new.trycloudflare.com")
    assert shown(admin)["address_changed"] is True
    assert admin[0].get("/api/v1/push-messages").get_json()["meta"]["address_may_change"] is True


# ---------------------------------------------------------------- messages


def test_the_first_message_then_a_push_update_the_instances(admin: Client, asked: list[tuple[str, str]]) -> None:
    sender = set_up(admin)  # nothing restarted, and UPDATE_TRIGGERS does not name it
    assert sender.send({"zen": "x", "repository": {"full_name": SHOP}}, "ping").status_code == 200
    assert shown(admin)["state"] == "ready" and not asked
    assert sender.send(push()).get_json()["instances"] == [NAME]
    assert asked == [(NAME, f"push to {SHOP} main")]
    entry = shown(admin)
    assert entry["state"] == "working" and entry["last_push"]["branch"] == "main" and entry["last_refused"] is None
    assert sender.send(push(), "issues").status_code == 200 and len(asked) == 1  # another event: ignored


def test_a_message_in_a_form_field_is_read_too(admin: Client, asked: list[tuple[str, str]]) -> None:
    body = urlencode({"payload": json.dumps(push())}).encode()
    sent = set_up(admin).send(None, body=body, kind="application/x-www-form-urlencoded")
    assert sent.status_code == 200 and len(asked) == 1


def refused(admin: Client, answer: Any, status: int, reason: str) -> None:
    assert answer.status_code == status
    assert "github" not in answer.get_data(as_text=True).lower()
    assert shown(admin)["last_refused"]["reason"] == reason


def test_a_wrong_or_missing_signature_is_refused(admin: Client, asked: list[tuple[str, str]]) -> None:
    sender = set_up(admin)
    refused(admin, sender.send(push(), secret="x" * 64), 401, "signature")
    assert sender.client.post(sender.path, data=b"{}").status_code == 401
    odd = sender.client.post(sender.path, data=b"{}", headers={"X-Hub-Signature-256": "sha256=\u00e9"})
    assert odd.status_code == 401
    sender.path = f"{push_messages.PATH}{'0' * 32}"  # an address nobody has
    assert sender.send(push()).status_code == 401
    assert not asked and shown(admin)["state"] == "failing"


def test_refused_messages_show_as_failing_until_one_is_accepted(
    admin: Client, asked: list[tuple[str, str]], checks: Checks
) -> None:
    sender = set_up(admin)
    sender.send(push(checks.branches["main"]))
    assert [checks.round(), checks.round()] == [1, 0]
    sender.send(push(), secret="x" * 64)
    entry = shown(admin)
    assert entry["state"] == "failing" and entry["last_push"] and entry["check_minutes"] == settings.poll_minutes
    assert checks.round() == 1  # read as often as the others again
    checks.branches["main"] = commit()
    sender.send(push(checks.branches["main"]))
    entry = shown(admin)
    assert entry["state"] == "working" and entry["last_refused"] is None and entry["check_minutes"] == 60


def test_a_secret_never_triggers_another_repository(admin: Client, asked: list[tuple[str, str]]) -> None:
    shop, other = set_up(admin), set_up(admin, OTHER)
    answer = other.send(push(repo=SHOP))  # signed with the other repository's secret, sent to its address
    assert answer.status_code == 403 and shown(admin, OTHER)["last_refused"]["reason"] == "repository"
    assert shop.send(push(), secret=other.made["secret"]).status_code == 401  # and to the shop's address
    assert shop.send({"ref": "refs/heads/main"}).status_code == 403  # about no repository
    assert not asked and arrivals.get(SHOP) is None and arrivals.get(OTHER) is None


def test_a_replayed_message_does_nothing(admin: Client, asked: list[tuple[str, str]]) -> None:
    sender = set_up(admin)
    message = push()
    assert sender.send(message, delivery="one").status_code == 200
    for delivery in ("one", "two"):  # the delivery's id is not signed: another one does not help
        assert sender.send(message, delivery=delivery).get_json()["duplicate"] is True
    created = {"ref": "new", "ref_type": "branch", "repository": message["repository"]}
    assert "duplicate" not in sender.send(created, "create").get_json()
    assert sender.send(created, "create").get_json()["duplicate"] is True
    assert len(asked) == 1


@pytest.mark.parametrize("written", [int, lambda at: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))])
def test_a_message_older_than_what_is_remembered_is_refused(
    admin: Client, asked: list[tuple[str, str]], written: Callable[[float], Any]
) -> None:
    message = push()
    message["repository"]["pushed_at"] = written(time.time() - 2 * 86400)
    refused(admin, set_up(admin).send(message), 409, "too_old")
    assert not asked


def test_an_oversized_body_is_refused(
    admin: Client, asked: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    sender = set_up(admin)
    assert sender.send(push(commits=["x" * 200_000])).status_code == 200  # more than other requests may have
    refused(admin, sender.send(push(commits=["x" * 1_100_000])), 413, "too_large")
    monkeypatch.setattr(settings, "push_message_max_kb", 16, raising=False)
    assert sender.send(push(commits=["x" * 20_000])).status_code == 413
    assert len(asked) == 1


def test_messages_are_limited_per_minute(
    admin: Client, asked: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    shop, other = set_up(admin), set_up(admin, OTHER)
    monkeypatch.setattr(settings, "push_messages_per_minute", 2, raising=False)
    answers = [shop.send(push(), secret="x" * 64).status_code for _ in range(3)]
    assert answers == [401, 401, 429] and shown(admin)["last_refused"]["reason"] == "too_many"
    assert other.send(push(repo=OTHER)).status_code == 200  # another repository's messages still arrive


class Looks:
    """The looks that are due after a burst; now() runs them."""

    def __init__(self) -> None:
        self.due: list[Callable[[], None]] = []

    def now(self) -> None:
        due, self.due = self.due, []
        for look in due:
            look()


@pytest.fixture
def looks(monkeypatch: pytest.MonkeyPatch) -> Iterator[Looks]:
    found = Looks()
    monkeypatch.setattr(push_messages, "later", lambda seconds, fn: found.due.append(fn))
    monkeypatch.setattr(settings, "push_messages_per_minute", 2, raising=False)
    monkeypatch.setattr(store, "names", lambda: [NAME, "elsewhere"])
    monkeypatch.setattr(store, "addons_dir", lambda name: name)
    monkeypatch.setattr(push_messages, "origin_url",
                        lambda name: f"git@github.com:{SHOP if name == NAME else OTHER}")  # fmt: skip
    monkeypatch.setattr(jobs, "unfinished", lambda name: False)
    monkeypatch.setattr(polling.Polling, "idle_and_new", lambda self, name: True)
    push_messages._looking.clear()
    yield found
    push_messages._looking.clear()


def _signatures(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    checked: list[str] = []
    real = push_messages.RepositoryMessages._signed
    monkeypatch.setattr(push_messages.RepositoryMessages, "_signed",
                        staticmethod(lambda rid, doc, body: (checked.append(rid), real(rid, doc, body))[1]))  # fmt: skip
    return checked


def test_the_last_push_of_a_burst_is_looked_at_once(
    admin: Client, asked: list[tuple[str, str]], looks: Looks, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop, checked = set_up(admin), _signatures(monkeypatch)
    assert [shop.send(push()).status_code for _ in range(12)] == [200, 200, *[429] * 10]
    assert len(looks.due) == 1 and len(checked) == 3  # two accepted, and one refused until the look is made
    del asked[:]
    looks.now()
    assert asked == [(NAME, "new code on GitHub")] and looks.due == []  # and no other repository's instance
    assert shop.send(push()).status_code == 429 and len(looks.due) == 1  # the next one asks for the next look


def test_an_unsigned_burst_asks_for_nothing_and_checks_few_signatures(
    admin: Client, asked: list[tuple[str, str]], looks: Looks, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop, checked = set_up(admin), _signatures(monkeypatch)
    for _ in range(100):
        shop.send(push(), secret="x" * 64)
    assert len(checked) == 2 * settings.push_look_again_ceiling and looks.due == [] and asked == []
    shop.path = push_messages.PATH + "0" * 32
    del checked[:]
    answers = [shop.send(push()).status_code for _ in range(20)]  # an unknown address: never a look
    assert answers == [401, 401, *[429] * 18] and looks.due == [] and len(checked) == 2


def test_the_ceiling_and_the_delay_are_settings_with_a_safe_most(
    admin: Client, asked: list[tuple[str, str]], looks: Looks, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop, checked, delays = set_up(admin), _signatures(monkeypatch), []
    monkeypatch.setattr(push_messages, "later", lambda seconds, fn: delays.append(seconds))
    monkeypatch.setattr(settings, "push_look_again_ceiling", 1, raising=False)  # off
    assert [shop.send(push()).status_code for _ in range(5)] == [200, 200, 429, 429, 429]
    assert len(checked) == 2 and delays == []
    monkeypatch.setattr(settings, "push_look_again_ceiling", 20, raising=False)
    monkeypatch.setattr(settings, "push_look_again_seconds", 90, raising=False)
    monkeypatch.setattr(push_messages, "MOST_EXAMINED", 3)
    for _ in range(10):
        shop.send(push(), secret="x" * 64)
    assert len(checked) == 2 + 3 and delays == []
    getattr(limits.limiter(), "_counts", {}).clear()
    for _ in range(3):
        shop.send(push())
    assert delays == [90]


def test_a_busy_instance_is_looked_at_later(
    admin: Client, asked: list[tuple[str, str]], looks: Looks, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = set_up(admin)
    for _ in range(3):
        shop.send(push())
    del asked[:]
    monkeypatch.setattr(jobs, "unfinished", lambda name: name == NAME)
    looks.now()
    assert asked == [] and len(looks.due) == 1
    monkeypatch.setattr(jobs, "unfinished", lambda name: False)
    looks.now()
    assert asked == [(NAME, "new code on GitHub")] and looks.due == []


def test_a_look_reads_a_repository_that_is_checked_seldom(checks: Checks) -> None:
    told(checks)
    checks.round()
    assert checks.round() == 0
    arrivals.read_next(SHOP)
    assert checks.round() == 1


@pytest.mark.parametrize("body", [b"[1]", b"{", b"\xff", b"payload=1"])
def test_a_message_that_cannot_be_read_is_refused(admin: Client, body: bytes) -> None:
    refused(admin, set_up(admin).send(None, body=body), 400, "unreadable")


def test_nothing_secret_is_logged(
    admin: Client, asked: list[tuple[str, str]], capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    recorded: list[Any] = []
    before = audit.record
    monkeypatch.setattr(audit, "record", lambda *a, **k: recorded.append((a, k)) or before(*a, **k))
    sender = set_up(admin)
    sender.send(push())
    sender.send(push(), secret="wrong" * 8)
    printed = "".join(capfd.readouterr()) + caplog.text + repr(recorded)
    assert sender.made["secret"] not in printed and "sha256=" not in printed


def test_a_deleted_branch_is_handled_once_the_repository_shows_it(
    admin: Client, asked: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    deleted: list[tuple[str, str]] = []
    monkeypatch.setattr(automation, "branch_deleted", lambda repo, branch: deleted.append((repo, branch)) or [])
    heads: list[Any] = [({"main": commit()}, "main", None)]
    monkeypatch.setattr(github, "heads", lambda address: heads[0])
    sender = set_up(admin)
    gone = lambda: push("0" * 40, deleted=True)  # noqa: E731
    refused(admin, sender.send(gone()), 409, "branch_exists")
    assert not deleted
    heads[0] = ({}, None, "The repository cannot be read.")
    assert sender.send(gone()).status_code == 200 and not deleted  # the next check decides
    heads[0] = ({"other": commit()}, "other", None)
    assert sender.send(gone()).status_code == 200
    assert deleted == [(SHOP, "main")] and STATE.get(NAME)["branch_missing"] is True
    event = {"ref": "main", "ref_type": "branch", "repository": {"full_name": SHOP}}
    assert sender.send(event, "delete").status_code == 200 and len(deleted) == 2
    assert not asked
    STATE.remove(NAME)


def test_a_new_branch_is_told_to_its_project(
    admin: Client, asked: list[tuple[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[tuple[str, str]] = []
    monkeypatch.setattr(automation, "branch_created",
                        lambda repo, branch, github_id=None: created.append((repo, branch)))  # fmt: skip
    sender = set_up(admin)
    assert sender.send(push(branch="feature", created=True)).status_code == 200
    assert created == [(SHOP, "feature")]


def test_a_message_cannot_pose_as_the_apps_own_events(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_app, "remove_installation", lambda number: pytest.fail("an installation was removed"))
    removed = {"action": "deleted", "installation": {"id": 1}, "repository": {"full_name": SHOP}}
    assert "Ignored" in set_up(admin).send(removed, "installation").get_json()["message"]


# ---------------------------------------------------------------- reading less often


class Checks:
    """The two checks for new commits, with a stand-in repository, one round after another."""

    def __init__(self) -> None:
        self.branches = {"main": commit()}
        self.error: str | None = None
        self.reads = 0
        self.synced = 0
        self.moment = 100_000.0

    def read(self, address: str) -> readings.Heads:
        self.reads += 1
        return ({} if self.error else dict(self.branches)), "main", self.error

    def round(self, minutes: float = 2) -> int:
        """The next round, `minutes` later; how many times the repository was read."""
        self.moment += minutes * 60
        before = self.reads
        with readings.since(self.moment):
            arrivals.heads(f"git@github.com:{SHOP}")
            arrivals.heads(f"https://github.com/{SHOP}")
            automation.sync_all()
        return self.reads - before


@pytest.fixture
def checks(monkeypatch: pytest.MonkeyPatch) -> Checks:
    found = Checks()
    monkeypatch.setattr(github, "_read_heads", found.read)
    monkeypatch.setattr(readings.time, "monotonic", lambda: found.moment)
    project = {"id": "push-shop", "repository": SHOP, "repository_id": SHOP, "seen": ["main"]}
    monkeypatch.setattr(projects, "all_projects", lambda: [project])
    monkeypatch.setattr(previews, "poll", lambda project: {})
    for name in ("branch_created", "branch_deleted"):
        monkeypatch.setattr(automation, name, lambda *a, **k: None)
    monkeypatch.setattr(settings, "poll_with_pushes_minutes", 60, raising=False)
    return found


def told(checks: Checks, after: str | None = None, via: str = arrivals.REPOSITORY) -> None:
    checks.branches["main"] = after or commit()
    arrivals.note(SHOP, "main", checks.branches["main"], via)


def test_the_default_reads_every_round_as_before(checks: Checks, monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings().poll_with_pushes_minutes == 0
    told(checks)
    for often in (0, 1):  # less than POLL_MINUTES is no reason to read more often either
        monkeypatch.setattr(settings, "poll_with_pushes_minutes", often, raising=False)
        assert [checks.round() for _ in range(3)] == [1, 1, 1]
        assert arrivals.check_minutes(SHOP, arrivals.get(SHOP)) == settings.poll_minutes


def test_a_repository_whose_messages_arrive_is_read_seldom(checks: Checks) -> None:
    assert [checks.round(), checks.round()] == [1, 1]  # not proven yet
    told(checks)
    assert checks.round() == 1  # once more, to know every branch
    assert [checks.round() for _ in range(29)] == [0] * 29
    assert checks.round() == 1  # 60 minutes later
    assert arrivals.check_minutes(SHOP, arrivals.get(SHOP)) == 60
    told(checks)
    assert checks.round() == 0
    with readings.since(checks.moment):
        assert arrivals.heads(f"https://github.com/{SHOP}")[0] == checks.branches  # the commit the message told


def test_a_commit_no_message_announced_ends_it_until_the_next_message(admin: Client, checks: Checks) -> None:
    told(checks)
    checks.round()
    checks.branches["main"] = commit()  # pushed, and no message came
    assert checks.round() == 0
    assert checks.round(60) == 1
    entry = shown(admin)
    assert entry["state"] == "missed" and entry["missed"]["branch"] == "main"
    assert entry["check_minutes"] == settings.poll_minutes
    assert [checks.round(), checks.round()] == [1, 1]
    told(checks)
    assert shown(admin)["state"] == "working"
    assert checks.round() == 0


@pytest.mark.parametrize("change", [lambda b: b.update(new=commit()), lambda b: b.pop("old")])
def test_a_new_or_deleted_branch_no_message_announced_counts_too(
    checks: Checks, change: Callable[[dict[str, str]], Any]
) -> None:
    checks.branches["old"] = commit()
    told(checks)
    checks.round()
    change(checks.branches)
    checks.round(60)
    assert arrivals.working(SHOP, arrivals.get(SHOP)) is False


def test_an_announced_deletion_and_a_late_message_are_no_miss(checks: Checks) -> None:
    checks.branches["old"] = commit()
    told(checks)
    checks.round()
    del checks.branches["old"]
    arrivals.note(SHOP, "old", "", arrivals.REPOSITORY)
    earlier, later = commit(), commit()
    told(checks, later)
    arrivals.note(SHOP, "main", earlier, arrivals.REPOSITORY)  # arrives after the later one
    checks.round(60)
    assert arrivals.working(SHOP, arrivals.get(SHOP)) is True


def test_a_failed_or_empty_reading_changes_nothing(checks: Checks) -> None:
    told(checks)
    checks.round()
    kept = arrivals.get(SHOP)
    checks.error = "The repository cannot be read."
    assert checks.round(60) == 2 and arrivals.get(SHOP) == kept  # a failure counts for one way of writing the address
    checks.error, checks.branches = None, {}
    assert checks.round() == 1 and arrivals.get(SHOP) == kept  # and it is read again in the next round


def test_after_a_start_every_repository_is_read(checks: Checks) -> None:
    told(checks)
    checks.round()
    assert checks.round() == 0
    arrivals._read_at.clear()  # the panel started again
    assert checks.round() == 1


def test_a_repository_the_app_covers_follows_the_same_rule(checks: Checks, monkeypatch: pytest.MonkeyPatch) -> None:
    installed: list[int | None] = [7]
    monkeypatch.setattr(github_app, "installation_for", lambda owner: installed[0])
    trigger = GitHubAppWebhook(Settings())
    trigger.start(lambda name, reason: None)
    monkeypatch.setattr(trigger, "instances_following", lambda repo, branch: [])
    from flask import Flask

    with Flask(__name__).app_context():
        trigger.push(push(checks.branches["main"]))
    assert (arrivals.get(SHOP) or {})["via"] == arrivals.APP
    assert [checks.round(), checks.round()] == [1, 0]
    installed[0] = None  # the app was removed from the account: its messages end
    assert checks.round() == 1


def test_an_update_that_did_not_start_is_tried_again_without_reading(
    checks: Checks, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = checks.branches["main"]
    made: list[str] = []
    make_instance(made, NAME, "development", GIT_BRANCH="main", AUTO_UPDATE="true")
    try:
        monkeypatch.setattr(store, "names", lambda: [NAME])
        monkeypatch.setattr(polling, "origin_url", lambda addons: f"git@github.com:{SHOP}")
        monkeypatch.setattr(polling, "head", lambda addons: old)
        monkeypatch.setattr(polling, "capture", lambda command: checks.branches["main"])  # downloaded already
        told(checks)
        checks.round()
        before, asked = checks.reads, []
        checks.moment += 120
        with readings.since(checks.moment):
            polling.Polling(Settings()).poll_instances(lambda name, reason: asked.append(name))
        assert asked == [NAME] and checks.reads == before
    finally:
        clear(made)
