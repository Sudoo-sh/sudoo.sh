"""Ask AI: who may ask, what the plugin is given, where its requests go, and where everything stops (ask_ai/)."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from flask import Flask
from flask.testing import FlaskClient

from conftest import _signed_in
from instance_helpers import clear
from plugin_helpers import change_record, full_instance, plugin
from sudoo import accounts, api_tokens, plugin_settings, plugin_transport, projects
from sudoo.ask_ai import evidence, files, run, service, usage
from sudoo.config import live
from sudoo.core import audit
from sudoo.instances import store
from sudoo.notifications import guard
from sudoo.projects import access
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]
PLUGIN = "com.example.helper"
KEY = "key-0123456789-never-shown"
OUTBOUND = [
    {"name": "model", "host": "api.example.com", "paths": ["/v1/messages"], "secret": "api_key", "header": "x-api-key",
     "purpose": "Sends the failure to the model"}
]  # fmt: skip
SETTINGS = [{"key": "api_key", "type": "secret", "label": "Provider key", "required": True}]
SOURCE = """
import json
import time
from sudoo_plugin_sdk import SudooPlugin
from sudoo_plugin_sdk.plugins import (
    FailureAnswer, FailureHelperError, FileReference, HttpRequest, LineReference, RunStopped, TokenUsage
)

SEEN = []

def request(tokens=100, path="/v1/messages", headers=None, method="POST"):
    return HttpRequest(method, path, headers or {}, json.dumps({"max_tokens": tokens}).encode())

class Plugin(SudooPlugin):
    name = "helper"
    label = "Helper"

    def explain(self, failure, run):
        SEEN.append((failure, run, self.context.settings.get("api_key")))
        asked = run.question
        if asked == "boom":
            raise RuntimeError("private-detail")
        if asked == "auth":
            raise FailureHelperError("provider_auth", "private-detail")
        if asked == "charged":
            run.transport("model")(request())
            raise FailureHelperError("provider_refused", usage=TokenUsage(90, 30))
        if asked == "wrong":
            return {"summary": "x"}
        if asked == "wait":
            while True:
                time.sleep(0.02)
                run.check()
        if asked == "loop":
            while True:
                run.transport("model")(request())
        if asked == "caught":
            try:
                while True:
                    run.transport("model")(request())
            except RunStopped:
                return FailureAnswer("stopped", "As far as I got")
        if asked == "large":
            run.transport("model")(request(tokens=10**7))
        if asked == "files":
            while True:
                run.files.list()
        run.progress("thinking")
        answer = run.transport("model")(request())
        return FailureAnswer(
            "found", "The view \\u202emoved " + "x" * 700, cause="c", fix="f", confidence="high",
            files=(FileReference("sale/views.xml", 3, "here"), FileReference("nowhere.py", 1), FileReference(".env")),
            lines=(LineReference(1, "this"), LineReference(99)),
            usage=TokenUsage(500, 5),
        )
"""
TREE = {
    "sale/views.xml": "<odoo>\n  <record/>\n  <xpath expr='//x'/>\n</odoo>\n",
    "sale/api.py": 'URL = "https://u:hunter22@host/x"\napi_key = "abcdef-123456"\nname = "Ali"\n',
    "sale/data.bin": "a\0b",
    ".env": "SECRET=1",
    "conf/odoo.conf": "admin_passwd = x",
    "conf/server.pem": "x",
    ".git/config": "x",
    "sale/credentials.json": "{}",
}
SHA, GOOD = "a" * 40, "b" * 40


@pytest.fixture
def viewer(app: Flask, passwords: dict[str, str]) -> Iterator[Client]:
    if accounts.get("viewer9") is None:
        accounts.create("viewer9", "viewer", "willow-harbor-compass-31")
    yield from _signed_in(app, "viewer9", "willow-harbor-compass-31")


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[tuple[guard.Target, dict[str, str], bytes]]:
    """What left the panel; every request is answered with 40 + 10 tokens. No real connection is made."""
    found: list[tuple[guard.Target, dict[str, str], bytes]] = []

    def fetch(target: guard.Target, method: str, body: bytes, headers: dict[str, str], timeout: float,
              max_answer: int, strict_size: bool = False, wanted: tuple[str, ...] = ()) -> tuple[int, bytes, dict[str, str]]:  # fmt: skip
        found.append((target, headers, body))
        return 200, json.dumps({"usage": {"input_tokens": 40, "output_tokens": 10}}).encode(), {"x-secret": "1"}

    monkeypatch.setattr(guard, "fetch", fetch)
    monkeypatch.setattr(
        "sudoo.explain.destination.socket.getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))]
    )
    return found


@pytest.fixture
def shop(
    app: Flask, passwords: dict[str, str], monkeypatch: pytest.MonkeyPatch, sent: list[Any]
) -> Iterator[dict[str, str]]:
    made: list[str] = []
    one = projects.create(repository="Acme/Shop", odoo_version="18.0", edition="community", origin="linked", user="t")
    two = projects.create(repository="Acme/Bank", odoo_version="18.0", edition="community", origin="linked", user="t")
    for name, project in (("shop-dev", one), ("bank-dev", two)):
        full_instance(made, name, "development", PROJECT=project["id"], GIT_BRANCH="dev")
        failure = {
            "step": "Updating modules",
            "reason": "A view is broken",
            "kind": "other",
            "lines": ["ParseError in sale/views.xml", "password=hunter2", "from ali@example.com"],
        }
        entries = [
            {"id": "good1", "status": "success", "commit": {"full_sha": GOOD, "subject": "Before"}},
            {"id": "bad1", "status": "failed", "commit": {"full_sha": SHA, "subject": "Move", "author": "Ali Person"},
             "failure": failure},
            {"id": "ok1", "status": "success", "commit": {"full_sha": GOOD, "subject": "After"}},
        ]  # fmt: skip
        base = {"type": "build", "project": project["id"], "branch": "dev", "instance": name, "at": 1, "job": "none"}
        storage().put(
            "build_history",
            f"{project['id']}:dev",
            {"project": project["id"], "branch": "dev", "entries": [{**base, **entry} for entry in entries]},
        )
    checks = [
        {"id": "ruff", "name": "Ruff", "status": "warning", "summary": "2 problems", "output": "a.py:1 E1\na.py:2 E2"},
        {"id": "pylint", "name": "Pylint", "status": "pass", "summary": "", "output": ""},
    ]
    storage().put("build_checks", "ok1", {"build": "ok1", "project": one["id"], "status": "done", "results": checks})
    monkeypatch.setattr(evidence, "repository", lambda target: (Path("/nowhere"), target.sha or SHA))
    monkeypatch.setattr("sudoo.repos.mirror.files_at", lambda copy, sha: list(TREE))
    monkeypatch.setattr("sudoo.repos.mirror._object_ids", lambda copy, sha, paths: {p: p for p in paths if p in TREE})
    monkeypatch.setattr("sudoo.repos.mirror.prefetch", lambda copy, oids: None)
    monkeypatch.setattr("sudoo.repos.mirror.contents", lambda copy, oids: {oid: TREE[oid] for oid in oids})
    monkeypatch.setattr("sudoo.repos.mirror.changed_files", lambda copy, a, b: ["sale/views.xml", ".env"])
    live.change({"ask_ai_enabled": True})
    with plugin(
        monkeypatch,
        PLUGIN,
        group="sudoo.failure_helpers",
        kind="failure_helper",
        source=SOURCE,
        permissions=["instances.read", "code.read", "network.outbound"],
        outbound=OUTBOUND,
        settings=SETTINGS,
    ) as rec:
        service._load.cache_clear()
        plugin_settings.save(rec, {"api_key": KEY}, "admin1", None)
        plugin_settings.approve(
            rec, "model", plugin_settings.fingerprint(plugin_settings.destinations(rec)[0]), True, "admin1", None
        )
        plugin_settings.set_projects(PLUGIN, False, [one["id"]], "admin1", None)
        yield {"one": one["id"], "two": two["id"]}
        _settle()
    service._load.cache_clear()
    clear(made)
    for project in (one, two):
        storage().delete("build_history", f"{project['id']}:dev")
        projects.remove(project["id"])
    storage().delete("build_checks", "ok1")
    for collection in (service.COLLECTION, usage.COLLECTION):
        for key in storage().all(collection):
            storage().delete(collection, key)
    live.change(dict.fromkeys(live.overrides()))


def _settle() -> None:
    until = time.monotonic() + 10
    while time.monotonic() < until and (storage().get(usage.COLLECTION, usage.NOW) or {}).get("running"):
        time.sleep(0.02)


def _path(shop: dict[str, str], kind: str = "build", target: str = "bad1", project: str = "one") -> str:
    return f"/api/v1/projects/{shop[project]}/ask-ai/{kind}/{target}"


def _ask(who: Client, path: str, question: str = "", **body: Any) -> Any:
    client, headers = who
    return client.post(path, json={"question": question, "language": "en", **body}, headers=headers)


def _end(who: Client, answer: Any) -> dict[str, Any]:
    assert answer.status_code == 202, answer.get_json()
    question = answer.get_json()["data"]["id"]
    until = time.monotonic() + 15
    while time.monotonic() < until:
        found = who[0].get(f"/api/v1/ask-ai/questions/{question}").get_json()["data"]
        if found["status"] != "running":
            return dict(found)
        time.sleep(0.02)
    raise AssertionError("the question never ended")


def _seen() -> tuple[Any, Any, Any]:
    import com_example_helper  # type: ignore[import-not-found]

    return com_example_helper.SEEN[-1]  # type: ignore[no-any-return]


# ---------------------------------------------------------------- an answer


def test_a_person_gets_an_answer_with_only_references_that_exist(admin: Client, shop: dict[str, str]) -> None:
    found = _end(admin, _ask(admin, _path(shop)))
    assert found["status"] == "done" and found["reason"] is None
    answer = found["answer"]
    assert answer["summary"].startswith("The view moved") and len(answer["summary"]) == 600
    assert answer["files"] == [{"path": "sale/views.xml", "line": 3, "note": "here"}]
    assert answer["lines"] == [{"number": 1, "note": "this"}]
    assert found["usage"] == {"input_tokens": 500, "output_tokens": 10}  # the higher of the two counts, each
    assert usage.of(PLUGIN)["tokens"] == 510 and usage.of(PLUGIN)["questions"] == 1
    state = admin[0].get(_path(shop)).get_json()["data"]
    assert state["available"] is True and state["latest"]["id"] == found["id"]
    assert state["sent_to"] == ["api.example.com"] and state["helper"] == "Helper"


def test_the_evidence_has_no_secret_and_no_name(admin: Client, shop: dict[str, str]) -> None:
    _end(admin, _ask(admin, _path(shop)))
    failure, _run, key = _seen()
    assert failure.kind == "build" and failure.step == "Updating modules" and failure.commit.sha == SHA
    assert failure.changed_files == ("sale/views.xml",)
    assert key is None
    for hidden in ("hunter2", "ali@example.com", "Ali Person", KEY):
        assert hidden not in repr(failure)


def test_a_check_and_an_instance(admin: Client, shop: dict[str, str]) -> None:
    from sudoo.core.state import STATE

    assert _end(admin, _ask(admin, _path(shop, "check", "ok1.ruff")))["status"] == "done"
    assert _seen()[0].kind == "check" and [line.text for line in _seen()[0].lines] == ["a.py:1 E1", "a.py:2 E2"]
    assert _ask(admin, _path(shop, "check", "ok1.pylint")).get_json()["code"] == "not_failed"
    assert _ask(admin, _path(shop, "instance", "shop-dev")).get_json()["code"] == "not_failed"
    STATE.update("shop-dev", update_failed={"message": "The update failed", "job": "none", "at": 1})
    try:
        assert _end(admin, _ask(admin, _path(shop, "instance", "shop-dev")))["status"] == "done"
    finally:
        STATE.update("shop-dev", update_failed=None)
    assert _seen()[0].kind == "instance" and _seen()[0].reason == "The update failed"


# ---------------------------------------------------------------- who may ask


def test_a_viewer_is_refused_and_sees_no_answer(admin: Client, viewer: Client, shop: dict[str, str]) -> None:
    question = _end(admin, _ask(admin, _path(shop)))["id"]
    refused = _ask(viewer, _path(shop))
    assert refused.status_code == 403 and refused.get_json()["code"] == "role"
    state = viewer[0].get(_path(shop)).get_json()["data"]
    assert state == {"available": False, "reason": "role", "helper": None, "sent_to": [], "latest": None}
    assert viewer[0].get(f"/api/v1/ask-ai/questions/{question}").status_code == 404
    assert viewer[0].post(f"/api/v1/ask-ai/questions/{question}/cancel", headers=viewer[1]).status_code == 404


def test_the_lowest_level_is_a_setting(shop: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    project = projects.get(shop["one"])
    assert project is not None
    monkeypatch.setattr(accounts, "get", lambda name: {"name": name})
    maker = {"name": "someone", "role": "developer"}
    assert service.may_ask(maker, project, "dev")
    live.change({"ask_ai_who": "admins"})
    assert not service.may_ask(maker, project, "dev")


@pytest.fixture
def developer(app: Flask, shop: dict[str, str]) -> Iterator[Client]:
    """A Developer of the project, whose instance shop-dev failed. Its branch is recorded as development."""
    from sudoo.core.state import STATE

    if accounts.get("developer9") is None:
        accounts.create("developer9", "member", "willow-harbor-compass-32")
    grants = [{"type": "user", "id": "developer9", "level": "developer"}]
    projects.change(shop["one"], lambda p: {**p, "access": {**p["access"], "model": "project_roles", "grants": grants}})
    projects.record_branch(shop["one"], "dev", stage="development")
    access.forget_restrictions()
    STATE.update("shop-dev", update_failed={"message": "The update failed", "job": "none", "at": 1})
    yield from _signed_in(app, "developer9", "willow-harbor-compass-32")
    STATE.update("shop-dev", update_failed=None)
    access.forget_restrictions()


def test_an_instance_is_asked_about_by_who_reads_its_logs(developer: Client, shop: dict[str, str]) -> None:
    client, path = developer[0], _path(shop, "instance", "shop-dev")
    question = f"/api/v1/ask-ai/questions/{_end(developer, _ask(developer, path))['id']}"
    store.update_env("shop-dev", STAGE="production")  # its own stage, not its branch's
    assert client.get("/api/v1/instances/shop-dev").status_code == 200
    assert client.get("/api/v1/instances/shop-dev/logs").status_code == 403
    refused = _ask(developer, path)
    assert refused.status_code == 403 and refused.get_json()["code"] == "role"
    state = client.get(path).get_json()["data"]
    assert state["reason"] == "role" and state["latest"] is None
    assert client.get(question).status_code == 404
    assert client.post(f"{question}/cancel", headers=developer[1]).status_code == 404
    store.update_env("shop-dev", STAGE="development")
    assert client.get(question).status_code == 200


def test_a_question_ends_when_the_instances_logs_are_no_longer_theirs(
    admin: Client, developer: Client, shop: dict[str, str]
) -> None:
    asked = _ask(developer, _path(shop, "instance", "shop-dev"), "wait").get_json()["data"]["id"]
    store.update_env("shop-dev", STAGE="production")
    _settle()
    found = admin[0].get(f"/api/v1/ask-ai/questions/{asked}").get_json()["data"]
    assert (found["status"], found["reason"]) == ("stopped", "off")


def test_an_answer_about_an_instance_goes_with_it(admin: Client, shop: dict[str, str]) -> None:
    project = projects.get(shop["one"])
    assert project is not None
    user = {"name": "admin1", "role": "admin"}
    assert service.may_ask(user, project, "dev", "shop-dev")
    for other in ("gone", "bank-dev"):  # deleted, or another project's by now
        assert not service.may_ask(user, project, "dev", other)


def test_an_api_token_cannot_ask(shop: dict[str, str]) -> None:
    project = projects.get(shop["one"])
    assert project is not None
    assert not service.may_ask({"name": "admin1", "role": "admin", "token_id": "x"}, project, "dev")
    assert not service.may_ask({"name": "admin1", "role": "admin", "plugin_ceiling": frozenset()}, project, "dev")
    assert api_tokens.all_tokens() is not None


def test_another_projects_build_is_not_found(admin: Client, shop: dict[str, str]) -> None:
    storage().change("build_history", f"{shop['two']}:dev", lambda d: d and {**d, "entries": [
        {**e, "id": "other" + e["id"]} for e in d["entries"]]})  # fmt: skip
    assert _ask(admin, _path(shop, target="otherbad1")).status_code == 404
    assert _ask(admin, _path(shop, "instance", "bank-dev")).status_code == 404
    assert _ask(admin, _path(shop, "check", "ok1.nothing")).status_code == 404
    assert _ask(admin, _path(shop, "server", "x")).status_code == 404


def test_off_not_installed_not_on_and_not_ready(admin: Client, shop: dict[str, str]) -> None:
    def code() -> str:
        assert admin[0].get(_path(shop)).get_json()["data"]["available"] is False
        return str(_ask(admin, _path(shop)).get_json()["code"])

    live.change({"ask_ai_enabled": False})
    assert code() == "off"
    live.change({"ask_ai_enabled": True})
    assert _ask(admin, _path(shop, target="bad1", project="two")).get_json()["code"] == "project_off"
    change_record(PLUGIN, enabled=False)
    assert code() == "no_plugin"
    change_record(PLUGIN, enabled=True, permissions=["code.read", "network.outbound"])
    assert code() == "no_plugin"  # without instances.read
    change_record(PLUGIN, permissions=["instances.read", "network.outbound"])
    storage().delete(f"plugin-setting-secrets:{PLUGIN}", "api_key")
    assert code() == "not_ready"


# ---------------------------------------------------------------- limits


def test_the_months_budget_stops_cleanly(admin: Client, shop: dict[str, str], sent: list[Any]) -> None:
    live.change({"ask_ai_tokens_per_month": 260})
    found = _end(admin, _ask(admin, _path(shop), "loop"))
    assert (found["status"], found["reason"]) == ("stopped", "budget")
    assert 0 < usage.of(PLUGIN)["tokens"] <= 260 and len(sent) == usage.of(PLUGIN)["tokens"] // 50
    live.change({"ask_ai_tokens_per_month": usage.of(PLUGIN)["tokens"]})
    assert _ask(admin, _path(shop)).get_json()["code"] == "budget"
    assert admin[0].get(_path(shop)).get_json()["data"]["reason"] == "budget"


def test_each_limit_of_a_question(admin: Client, shop: dict[str, str], sent: list[Any]) -> None:
    live.change({"ask_ai_requests": 2, "ask_ai_file_calls": 3, "ask_ai_tokens_per_question": 1000})
    assert _end(admin, _ask(admin, _path(shop), "loop"))["reason"] == "requests"
    assert len(sent) == 2
    assert _end(admin, _ask(admin, _path(shop), "files"))["reason"] == "files"
    assert _end(admin, _ask(admin, _path(shop), "large"))["reason"] == "tokens"
    assert len(sent) == 2  # refused before it left
    stopped = _end(admin, _ask(admin, _path(shop), "caught"))
    assert stopped["status"] == "stopped" and stopped["answer"]["summary"] == "As far as I got"


def test_questions_a_month_an_hour_and_at_once(admin: Client, shop: dict[str, str]) -> None:
    live.change({"ask_ai_running": 1})
    waiting = _ask(admin, _path(shop), "wait")
    busy = _ask(admin, _path(shop))
    assert busy.status_code == 429 and busy.get_json()["code"] == "busy"
    question = waiting.get_json()["data"]["id"]
    assert admin[0].post(f"/api/v1/ask-ai/questions/{question}/cancel", headers=admin[1]).status_code == 200
    assert _end(admin, waiting)["reason"] == "cancelled"
    _settle()
    live.change({"ask_ai_per_person_hour": 1})
    assert _ask(admin, _path(shop)).get_json()["code"] == "person"
    live.change({"ask_ai_per_person_hour": 10, "ask_ai_questions_per_month": 1})
    assert _ask(admin, _path(shop)).get_json()["code"] == "questions"
    assert usage.of(PLUGIN)["questions"] == 1


def test_turning_it_off_ends_a_running_question(admin: Client, shop: dict[str, str]) -> None:
    waiting = _ask(admin, _path(shop), "wait")
    plugin_settings.set_projects(PLUGIN, False, [], "admin1", None)
    assert _end(admin, waiting)["reason"] == "off"


def test_a_question_past_its_deadline_reads_as_stopped_and_is_charged(shop: dict[str, str]) -> None:
    past = time.time() - 1000
    doc = {"status": "running", "until": past}
    assert service.shown(doc)["reason"] == "time"
    where = usage.key(PLUGIN)
    usage.hold(where, "lost", 70, past)
    assert usage.of(PLUGIN)["tokens"] == 70


# ---------------------------------------------------------------- failures


def test_a_failing_plugin_shows_no_detail(admin: Client, shop: dict[str, str]) -> None:
    for asked, reason in (("boom", "plugin"), ("auth", "provider_auth"), ("wrong", "bad_answer")):
        found = _end(admin, _ask(admin, _path(shop), asked))
        assert (found["status"], found["reason"]) == ("failed", reason)
        assert "private-detail" not in json.dumps(found)


def test_a_failed_question_is_charged_what_it_used(admin: Client, shop: dict[str, str], sent: list[Any]) -> None:
    found = _end(admin, _ask(admin, _path(shop), "charged"))
    assert (found["status"], found["reason"]) == ("failed", "provider_refused")
    assert found["usage"] == {"input_tokens": 90, "output_tokens": 30}  # the plugin's count, not added to the panel's


def test_the_audit_log_has_no_body_and_no_key(admin: Client, shop: dict[str, str]) -> None:
    _end(admin, _ask(admin, _path(shop), "why is private-question failing"))
    _settle()
    time.sleep(0.05)
    entries = audit.latest(12)
    assert {"asked AI", "plugin request", "AI answer"} <= {entry["event"] for entry in entries}
    assert all(word not in json.dumps(entries) for word in (KEY, "private-question", "max_tokens", "ParseError"))


# ---------------------------------------------------------------- the files


def test_secret_files_do_not_exist_and_paths_stay_inside(shop: dict[str, str]) -> None:
    found = files.Files(Path("/nowhere"), SHA)
    assert found.paths() == ["sale/views.xml", "sale/api.py", "sale/data.bin"]
    assert [entry.path for entry in found.list()] == ["sale"]
    for path in (".env", "conf/odoo.conf", "conf/server.pem", ".git/config", "sale/credentials.json", "nothing"):
        with pytest.raises(files.ServiceError) as refused:
            found.read(path)
        assert refused.value.status == 404
    for path in ("../x", "/etc/passwd", "sale/../../x", "a\\b", "a\0b"):
        with pytest.raises(files.ServiceError) as refused:
            found.read(path)
        assert refused.value.status in (400, 403)
    assert not found.search("SECRET") and not found.search("admin_passwd")


def test_secrets_inside_other_files_are_hidden(shop: dict[str, str]) -> None:
    found = files.Files(Path("/nowhere"), SHA)
    text = found.read("sale/api.py")
    assert text.total == 3 and "hunter22" not in str(text) and "abcdef-123456" not in str(text)
    assert text.lines[2] == 'name = "Ali"'
    assert not found.search("hunter22") and found.search("NAME")[0].line == 3
    assert found.read("sale/views.xml", 2, 1).lines == ("  <record/>",)
    pem = "a\n-----BEGIN {0}-----\nabc\n-----END {0}-----\nb".format("PRIVATE" + " KEY")
    assert files.mask(pem).split("\n")[4] == "b" and "abc" not in files.mask(pem)
    with pytest.raises(files.ServiceError):
        found.read("sale/data.bin")


PLAIN = "correct-horse-7"


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("deploy/values.yaml", f"db:\n  user: odoo\n  password: {PLAIN}\n  port: 5432\n"),
        ("deploy/values.yml", f"db: {{user: odoo, password: {PLAIN}}}\nport: 5432\n"),
        ("docker-compose.yml", f"environment:\n  - DB_PASSWORD={PLAIN}\n  - PORT=5432\n"),
        ("k8s/app.yaml", f"env:\n  - name: DB_PASSWORD\n    value: {PLAIN}\n  - name: PORT\n    value: 5432\n"),
        ("k8s/app.yaml", f"api_key: |\n  {PLAIN}\n  {PLAIN}\nport: 5432\n"),
        ("conf/server.ini", f"[options]\nadmin_passwd = {PLAIN}  ; comment\nport = 5432\n"),
        ("conf/server.cfg", f"smtp_password:{PLAIN}\nport = 5432\n"),
        ("conf/server.conf.example", f'db_password = "a\'{PLAIN}"\nport = 5432\n'),
        ("conf/app.properties", f"spring.datasource.password={PLAIN}\nport=5432\n"),
        ("conf/prod.env.sample", f"API_TOKEN={PLAIN} and more\nPORT=5432\n"),
        ("conf/env.example", f"export API_TOKEN=${{TOKEN:-{PLAIN}}}\nPORT=5432\n"),
        ("run.sh", f"PGPASSWORD={PLAIN} psql -p 5432\n"),
        ("Dockerfile", f"ENV PORT=5432 SECRET_KEY={PLAIN}\n"),
        ("README.md", f"    DB_PASSWORD = {PLAIN}\n    PORT = 5432\n"),
    ],
)
def test_unquoted_passwords_in_configuration_files_are_hidden(path: str, text: str) -> None:
    shown = files.mask(text, path)
    assert PLAIN not in shown and "<hidden>" in shown and "5432" in shown
    assert shown.count("\n") == text.count("\n")


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("sale/api.py", "password = get_password()\ntoken = self.env.token\npassword: str = kept\n"),
        ("sale/api.py", "password = fields.Char(string=label, groups=admins)\nsend(password=password, token=token)\n"),
        ("sale/api.js", "const token = await login(user);\nconst it = { password: form.password };\n"),
        ("sale/view.xml", "<field name='password' password='1'/>\n"),
        (".github/workflows/ci.yml", "token: ${{ secrets.DEPLOY }}\npassword: ${DB_PASSWORD}\nsecret: $SECRET\n"),
        ("k8s/app.yaml", "valueFrom:\n  secretKeyRef:\n    name: db\npassword:\ntoken: null\nbypass: enabled\n"),
        ("k8s/app.yaml", "image: registry.example.com/token-service:1.2.3\nmodel: tokenizer: standard\n"),
        ("run.sh", 'password=$(cat "$file")\ntoken=$1\nif [ "$token" = $other ]; then\n'),
        (
            "README.md",
            "Password: choose a long one that you can remember.\n    password = get_password()\n    connect(user, password=password)\n",
        ),
    ],
)
def test_ordinary_code_and_references_stay_readable(path: str, text: str) -> None:
    assert files.mask(text, path) == text


def test_a_configuration_file_is_read_with_its_passwords_hidden(
    shop: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(TREE, "deploy/values.yaml", f"user: odoo\npassword: {PLAIN}\n")
    found = files.Files(Path("/nowhere"), SHA)
    assert found.read("deploy/values.yaml").lines == ("user: odoo", "password: <hidden>")
    assert not found.search(PLAIN)


class _Expression:
    """Stands for a compiled expression: takes `seconds` a line, or passes the limit of a line."""

    def __init__(self, seconds: float | None) -> None:
        self.seconds, self.lines = seconds, 0

    def search(self, line: str, timeout: float, concurrent: bool) -> None:
        assert timeout == 0.02 and concurrent  # other threads go on while it runs
        self.lines += 1
        if self.seconds is None:
            raise TimeoutError
        time.sleep(self.seconds)


def _search_with(monkeypatch: pytest.MonkeyPatch, expression: _Expression) -> str:
    monkeypatch.setattr("sudoo.instances.logs.compile_pattern", lambda text: expression)
    with pytest.raises(files.ServiceError) as refused:
        files.Files(Path("/nowhere"), SHA).search("any", regex=True)
    assert refused.value.status == 400
    return str(refused.value.detail)


@pytest.mark.parametrize("pattern", ["(", "x" * 201, r"\d{40}"])
def test_an_expression_that_is_not_accepted_is_refused_before_any_file_is_read(
    shop: dict[str, str], monkeypatch: pytest.MonkeyPatch, pattern: str
) -> None:
    monkeypatch.setattr("sudoo.instances.logs.PATTERN_REPEATS", 20)
    monkeypatch.setattr("sudoo.repos.mirror.contents", lambda copy, oids: pytest.fail("read"))
    with pytest.raises(files.ServiceError) as refused:
        files.Files(Path("/nowhere"), SHA).search(pattern, regex=True)
    assert refused.value.status == 400


def test_an_expression_over_the_limit_of_a_line_ends_the_search(
    shop: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    expression = _Expression(None)
    assert "too long" in _search_with(monkeypatch, expression) and expression.lines == 1


def test_a_whole_search_has_a_time_limit(shop: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(TREE, "sale/many.py", "line\n" * 1000)
    monkeypatch.setattr("sudoo.instances.logs.PATTERN_REQUEST_SECONDS", 0.1)
    expression = _Expression(0.01)
    assert "too long" in _search_with(monkeypatch, expression) and expression.lines < 50


def test_a_file_whose_secrets_cannot_be_hidden_in_time_is_not_shown(
    shop: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(TREE, "sale/slow.py", "kept = 1\n")
    hide = files.mask

    def mask(text: str, path: str = "") -> str:
        if text == TREE["sale/slow.py"]:
            raise TimeoutError
        return hide(text, path)

    monkeypatch.setattr("sudoo.ask_ai.files.mask", mask)
    found = files.Files(Path("/nowhere"), SHA)
    with pytest.raises(files.ServiceError):
        found.read("sale/slow.py")
    assert not found.search("kept = 1") and found.search("NAME")


def test_hiding_the_secrets_of_many_files_has_a_time_limit(
    shop: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sudoo.ask_ai.files.MASK_SEARCH_SECONDS", -1)
    with pytest.raises(files.ServiceError) as refused:
        files.Files(Path("/nowhere"), SHA).search("NAME")
    assert refused.value.status == 400 and "one folder" in str(refused.value.detail)


def test_files_need_the_permission(admin: Client, shop: dict[str, str]) -> None:
    change_record(PLUGIN, permissions=["instances.read", "network.outbound"])
    found = _end(admin, _ask(admin, _path(shop), "files"))
    assert (found["status"], found["reason"]) == ("failed", "plugin")
    assert _seen()[0].changed_files == ()


# ---------------------------------------------------------------- the transport


def _send(**changes: Any) -> Any:
    request = run.HttpRequest("POST", "/v1/messages", {"Accept": "application/json"}, b"{}")
    return plugin_transport.send(PLUGIN, "model", replace(request, **changes), 5)


def test_the_panel_adds_the_key_and_connects_to_the_checked_address(shop: dict[str, str], sent: list[Any]) -> None:
    answer = _send()
    target, headers, _body = sent[-1]
    assert (target.host, target.address, target.path) == ("api.example.com", "93.184.216.34", "/v1/messages")
    assert headers["x-api-key"] == KEY and KEY not in repr(answer) and answer.headers == {}


def test_undeclared_and_unapproved_requests_are_refused(shop: dict[str, str], sent: list[Any]) -> None:
    refused: list[dict[str, Any]] = [
        {"path": "/v1/files"},
        {"path": "/v1/messages?x=1"},
        {"path": "https://evil.example/v1/messages"},
        {"method": "DELETE"},
        {"headers": {"X-Api-Key": "mine"}},
        {"headers": {"Host": "evil.example"}},
        {"headers": {"Authorization": "x"}},
        {"headers": {"a": "b\r\nHost: evil.example"}},
        {"body": b"x" * (513 * 1024)},
    ]
    for changes in refused:
        with pytest.raises(plugin_transport.ServiceError) as error:
            _send(**changes)
        assert error.value.status == 403, changes
    with pytest.raises(plugin_transport.ServiceError):
        plugin_transport.send(PLUGIN, "other", run.HttpRequest("GET", "/"), 5)
    storage().change("plugin_settings", PLUGIN, lambda d: d and {**d, "hosts": {}})
    with pytest.raises(plugin_transport.ServiceError, match="approved"):
        _send()
    assert sent == []


@pytest.mark.parametrize(
    "address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.1", "100.64.0.1", "::1", "fd00::1", "0.0.0.0"]
)
def test_private_addresses_are_refused(
    shop: dict[str, str], sent: list[Any], monkeypatch: pytest.MonkeyPatch, address: str
) -> None:
    public = (2, 1, 6, "", ("93.184.216.34", 443))
    monkeypatch.setattr(
        "sudoo.explain.destination.socket.getaddrinfo", lambda *a, **k: [public, (2, 1, 6, "", (address, 443))]
    )
    with pytest.raises(plugin_transport.ServiceError) as error:
        _send()
    assert error.value.status == 403 and address not in str(error.value) and sent == []


def test_redirects_timeouts_and_large_answers(shop: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guard, "fetch", lambda *a, **k: (302, b"", {"location": "https://evil.example/"}))
    with pytest.raises(OSError, match="redirect") as redirected:
        _send()
    assert "evil" not in str(redirected.value)

    def fails(message: str) -> Any:
        def fetch(*args: Any, **values: Any) -> Any:
            raise guard.DeliveryError(message)

        return fetch

    monkeypatch.setattr(guard, "fetch", fails("no complete answer within 5 seconds"))
    with pytest.raises(TimeoutError):
        _send()
    monkeypatch.setattr(guard, "fetch", fails("the answer was too large"))
    with pytest.raises(OSError, match="too large"):
        _send()


def test_nothing_works_after_the_answer(admin: Client, shop: dict[str, str], sent: list[Any]) -> None:
    _end(admin, _ask(admin, _path(shop)))
    _settle()
    kept, before = _seen()[1], len(sent)
    for use in (kept.check, kept.files.list, lambda: kept.transport("model")(run.HttpRequest("GET", "/v1/messages"))):
        with pytest.raises(plugin_transport.ServiceError):
            use()
    assert len(sent) == before


def test_tokens_as_providers_count_them() -> None:
    assert run.tokens_in(b'{"usage": {"input_tokens": 5, "cache_read_input_tokens": 7, "output_tokens": 2}}') == (12, 2)
    assert run.tokens_in(b'{"usage": {"prompt_tokens": 5, "completion_tokens": 2}}') == (5, 2)
    several = {"input_tokens": 5, "output_tokens": 2, "iterations": [
        {"input_tokens": 50, "cache_read_input_tokens": 1, "output_tokens": 20}, {"input_tokens": 5, "output_tokens": 2}, 7,
    ]}  # fmt: skip
    assert run.tokens_in(json.dumps({"usage": several}).encode()) == (56, 22)
    assert run.tokens_in(json.dumps({"usage": {**several, "input_tokens": 56, "output_tokens": 22}}).encode()) == (
        56,
        22,
    )
    assert run.tokens_in(b"not json") is None and run.tokens_in(b'{"usage": {"input_tokens": -5}}') is None
    assert run.estimate(b'{"max_tokens": 100}') == 104


def test_the_usage_is_for_administrators(admin: Client, viewer: Client, shop: dict[str, str]) -> None:
    _end(admin, _ask(admin, _path(shop)))
    shown = admin[0].get("/api/v1/ask-ai/usage").get_json()["data"][0]
    assert shown["plugin"] == PLUGIN and shown["tokens"] == 510 and shown["tokens_limit"] == 1_000_000
    assert viewer[0].get("/api/v1/ask-ai/usage").status_code == 403


def test_old_questions_are_removed(admin: Client, shop: dict[str, str]) -> None:
    question = _end(admin, _ask(admin, _path(shop)))["id"]
    service.prune()
    assert service.get(question) is not None
    storage().change(service.COLLECTION, question, lambda d: d and {**d, "started_at": 1})
    service.prune()
    assert service.get(question) is None
