"""AI support, step 2: the AI proxy (ai_support/proxy.py), the sandbox control (ai_support/sandbox.py) and the
ticket.finished webhook (ai_support/webhook.py). A fake transport stands in for the provider and a fake runner for
Docker: no network, no container, no real key."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sudoo.ai_support import proxy, sandbox, tickets, webhook
from sudoo.config import Settings, live, settings
from sudoo.notifications import guard
from sudoo.storage import storage

KEY = "k-not-real-0123456789"
ON = {
    "ai_support_enabled": True,
    "ai_support_model": "a-model",
    "ai_support_api_key": KEY,
    "ai_support_monthly_tokens": 1_000_000,
    "ai_support_sandbox_image": "registry.example/ai-support-sandbox:1",
}


def _empty() -> None:
    for key in list(storage().all(tickets.COLLECTION)):
        storage().delete(tickets.COLLECTION, key)


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    _empty()
    live.change(dict.fromkeys(live.overrides()))
    live.change(ON)
    yield
    live.change(dict.fromkeys(live.overrides()))
    _empty()


def _ticket(ticket_id: str = "T1abcdef", **over: Any) -> dict[str, Any]:
    now = time.time()
    doc: dict[str, Any] = {
        "id": ticket_id, "project": "p1", "branch": "main", "title": "Orders fail", "text": "Error 500.",
        "language": "en", "source": "web", "by": "ada", "owner": "ada", "token_id": None,
        "external_reference": "ODOO-7", "external_group": None, "content_hash": "x", "created_at": now,
        "status": "running", "reason": "", "started_at": now, "estimate": {},
        "usage": {"input_tokens": 0, "output_tokens": 0, "tool_calls": 0}, "report": None,
        "finished_at": None, "timeline": [],
    }  # fmt: skip
    doc.update(over)
    storage().put(tickets.COLLECTION, str(doc["id"]), doc)
    return doc


class Provider:
    """A fake provider: records what it was sent and replays one answer."""

    def __init__(self, answer: Any = None, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any], dict[str, str], float]] = []
        self.answer = (
            answer
            if answer is not None
            else {
                "content": [{"type": "text", "text": "The cause is in sale.py line 40."}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 1200, "output_tokens": 80},
            }
        )
        self.error = error

    def __call__(self, url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> bytes:
        self.calls.append((url, payload, headers, timeout))
        if self.error is not None:
            raise self.error
        return json.dumps(self.answer).encode()


MESSAGES = [{"role": "user", "content": "Why does the order fail?"}]


# --- the proxy --------------------------------------------------------------------------------------------------
def test_a_call_adds_the_key_forces_the_model_cuts_max_tokens_and_counts_the_tokens() -> None:
    _ticket()
    fake = Provider()
    answer = proxy.call("T1abcdef", {"messages": MESSAGES, "max_tokens": 10**9, "system": "Investigate."}, fake)
    url, payload, headers, _ = fake.calls[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == KEY
    assert headers["anthropic-version"] == "2026-10-21"
    assert payload["model"] == "a-model"
    assert payload["max_tokens"] == settings.ai_support_ticket_output_tokens
    assert KEY not in json.dumps(payload)
    assert answer["stop_reason"] == "end_turn" and KEY not in json.dumps(answer)
    usage = tickets.get("T1abcdef")["usage"]  # type: ignore[index]
    assert (usage["input_tokens"], usage["output_tokens"]) == (1200, 80)
    proxy.call("T1abcdef", {"messages": MESSAGES, "max_tokens": 50}, fake)
    assert fake.calls[1][1]["max_tokens"] == 50
    assert tickets.get("T1abcdef")["usage"]["input_tokens"] == 2400  # type: ignore[index]


def test_max_tokens_never_goes_over_what_the_ticket_may_still_spend() -> None:
    cap = settings.ai_support_ticket_output_tokens
    _ticket(usage={"input_tokens": 0, "output_tokens": cap - 7, "tool_calls": 0})
    fake = Provider()
    proxy.call("T1abcdef", {"messages": MESSAGES, "max_tokens": 4000}, fake)
    assert fake.calls[0][1]["max_tokens"] == 7


@pytest.mark.parametrize(
    "request_",
    [
        {"messages": MESSAGES, "model": "another-model"},
        {"messages": MESSAGES, "stream": True},
        {"messages": MESSAGES, "metadata": {"user_id": "x"}},
        {"messages": MESSAGES, "headers": {"x-api-key": "mine"}},
        {"messages": []},
        {"system": "no messages"},
        {"messages": MESSAGES, "max_tokens": 0},
        {"messages": MESSAGES, "max_tokens": True},
    ],
)
def test_the_proxy_passes_on_only_what_it_allows(request_: dict[str, Any]) -> None:
    _ticket()
    fake = Provider()
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T1abcdef", request_, fake)
    assert error.value.status == 400 and not fake.calls


@pytest.mark.parametrize(
    ("usage", "ago", "reason"),
    [
        ({"input_tokens": 0, "output_tokens": 0, "tool_calls": 60}, 0, "tool_calls"),
        ({"input_tokens": 10**9, "output_tokens": 0, "tool_calls": 0}, 0, "input_tokens"),
        ({"input_tokens": 0, "output_tokens": 10**9, "tool_calls": 0}, 0, "output_tokens"),
        ({"input_tokens": 0, "output_tokens": 0, "tool_calls": 0}, 3600, "time"),
    ],
)
def test_a_cap_stops_the_ticket_with_its_reason_and_no_call_is_made(
    usage: dict[str, int], ago: int, reason: str
) -> None:
    _ticket(usage=usage, started_at=time.time() - ago)
    fake = Provider()
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T1abcdef", {"messages": MESSAGES}, fake)
    assert error.value.status == 429 and error.value.limit == reason and not fake.calls
    stopped = tickets.get("T1abcdef")
    assert stopped is not None and stopped["status"] == "stopped" and stopped["reason"] == reason
    assert "Stopped at a limit" in stopped["report"]["summary"]


def test_the_monthly_cap_stops_a_running_ticket() -> None:
    live.change({"ai_support_monthly_tokens": 1000})
    _ticket(usage={"input_tokens": 900, "output_tokens": 200, "tool_calls": 0})
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T1abcdef", {"messages": MESSAGES}, Provider())
    assert error.value.limit == "monthly_cap"


def test_partial_findings_are_kept_when_the_loop_stops_at_a_limit() -> None:
    _ticket()
    proxy.stop_at_limit("T1abcdef", "tool_calls", "Checked sale.py and the log; the cause is probably line 40.")
    found = tickets.get("T1abcdef")
    assert found is not None and "probably line 40" in found["report"]["details"]


def test_the_proxy_refuses_when_off_missing_or_not_running() -> None:
    fake = Provider()
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("nope1234", {"messages": MESSAGES}, fake)
    assert error.value.status == 404
    _ticket(status="queued")
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T1abcdef", {"messages": MESSAGES}, fake)
    assert error.value.status == 409
    _ticket(ticket_id="T2abcdef")
    live.change({"ai_support_api_key": ""})
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T2abcdef", {"messages": MESSAGES}, fake)
    assert error.value.status == 409 and not fake.calls
    live.change({"ai_support_enabled": False})
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T2abcdef", {"messages": MESSAGES}, fake)
    assert error.value.status == 404


@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError(f"bad header {KEY}"),
        guard.DeliveryError(f"answered HTTP 500 {KEY}", True, 500),
        guard.Refused(f"refused {KEY}"),
    ],
)
def test_an_error_never_carries_the_key_the_address_or_the_answer(failure: Exception) -> None:
    _ticket()
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T1abcdef", {"messages": MESSAGES}, Provider(error=failure))
    text = str(error.value)
    assert KEY not in text and "anthropic" not in text and error.value.status == 502


def test_an_answer_that_cannot_be_read_is_an_error_and_counts_nothing() -> None:
    for answer in ("not json", ["a list"], {"usage": {"input_tokens": "many"}}):
        _ticket()
        fake = Provider(answer=answer)
        with pytest.raises(proxy.ProxyError) as error:
            proxy.call("T1abcdef", {"messages": MESSAGES}, fake)
        assert error.value.status == 502
        assert tickets.get("T1abcdef")["usage"]["input_tokens"] == 0  # type: ignore[index]


def test_the_real_transport_only_reaches_a_destination_that_is_listed() -> None:
    _ticket()
    live.change({"ai_support_allowed_destinations": ""})
    with pytest.raises(proxy.ProxyError) as error:
        proxy.call("T1abcdef", {"messages": MESSAGES})
    assert "not allowed" in str(error.value)
    live.change({"ai_support_allowed_destinations": "other.example:443"})
    with pytest.raises(proxy.ProxyError):
        proxy.call("T1abcdef", {"messages": MESSAGES})


def test_start_runs_once_and_usage_never_goes_down() -> None:
    _ticket(status="queued", started_at=None)
    assert tickets.start("T1abcdef")["status"] == "running"
    with pytest.raises(tickets.TicketError):
        tickets.start("T1abcdef")
    tickets.add_usage("T1abcdef", input_tokens=5, output_tokens=-9, tool_calls=2)
    usage = tickets.get("T1abcdef")["usage"]  # type: ignore[index]
    assert (usage["input_tokens"], usage["output_tokens"], usage["tool_calls"]) == (5, 0, 2)


# --- the sandbox ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["ls"], ["ls", "/code"]),
        (["ls", "-l", "sale"], ["ls", "-l", "/code/sale"]),
        (["cat", "models/sale.py"], ["cat", "/code/models/sale.py"]),
        (
            ["head", "-n", "20", "/odoo-src/odoo/addons/sale/models/sale_order.py"],
            ["head", "-n", "20", "/odoo-src/odoo/addons/sale/models/sale_order.py"],
        ),
        (["grep", "-rn", "def action_confirm"], None),
        (["grep", "-r", "-n", "action_confirm", "/odoo-src"], ["grep", "-r", "-n", "action_confirm", "/odoo-src"]),
        (["find", "-name", "*.py", "-type", "f"], ["find", "/code", "-name", "*.py", "-type", "f"]),
        (["tail", "-n", "100", "/logs/odoo.log"], ["tail", "-n", "100", "/logs/odoo.log"]),
    ],
)
def test_allowed_commands_become_checked_argument_lists(argv: list[str], expected: list[str] | None) -> None:
    if expected is None:
        with pytest.raises(sandbox.SandboxRefused):  # -rn is not a listed option, and "-r" "-n" are
            sandbox.check_command(argv)
    else:
        assert sandbox.check_command(argv) == expected


def test_git_commands_are_read_only_and_cannot_start_a_program() -> None:
    got = sandbox.check_command(["git", "log", "--oneline", "-n", "5"])
    assert (
        got[:2] == ["git", "--no-pager"]
        and "core.fsmonitor=false" in got
        and got[-4:] == ["log", "--oneline", "-n", "5"]
    )
    assert sandbox.check_command(["git", "blame", "--", "models/sale.py"])[-1] == "/code/models/sale.py"
    for bad in (
        ["git", "commit", "-m", "x"],
        ["git", "push"],
        ["git", "config", "core.pager", "sh"],
        ["git", "log", "--output=/tmp/x"],
        ["git", "diff", "--no-index", "/etc/passwd", "/code/a"],
        ["git", "-c", "core.pager=sh", "log"],
        ["git", "show", "--", "../../etc/passwd"],
        ["git", "grep", "-f", "/etc/passwd"],
    ):
        with pytest.raises(sandbox.SandboxRefused):
            sandbox.check_command(bad)


@pytest.mark.parametrize(
    "argv",
    [
        [],
        "ls",
        ["sh", "-c", "id"],
        ["bash"],
        ["python3", "-c", "print(1)"],
        ["curl", "http://example.com"],
        ["rm", "-rf", "/code"],
        ["cat", "/etc/passwd"],
        ["cat", "../etc/passwd"],
        ["cat", "/code/../etc/passwd"],
        ["cat", "/codeevil/x"],
        ["cat"],
        ["head", "-n", "x", "/code/a"],
        ["ls", "-la"],
        ["ls", "--color=always"],
        ["find", "/code", "-exec", "rm", "{}", ";"],
        ["find", "/code", "-delete"],
        ["find", "/code", "-fprint", "/tmp/x"],
        ["find", "/code", "-type", "l"],
        ["find", "/etc"],
        ["grep"],
        ["grep", "-f", "/etc/passwd", "x", "/code"],
        ["grep", "-R", "x", "/code"],
        ["grep", "x"],
        ["cat", "/code/a\x00b"],
        ["cat", "--", "/code/a"],
        ["ls"] + ["/code"] * 30,
        ["grep", "x" * 600, "/code"],
    ],
)
def test_anything_else_is_refused_with_a_reason(argv: Any) -> None:
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.check_command(argv)


def _mounts(tmp_path: Path) -> sandbox.Mounts:
    for name in ("code", "src", "logs"):
        (tmp_path / name).mkdir(exist_ok=True)
    return sandbox.Mounts(str(tmp_path / "code"), str(tmp_path / "src"), str(tmp_path / "logs"), str(tmp_path))


def test_the_container_arguments_are_exactly_these(tmp_path: Path) -> None:
    mounts = _mounts(tmp_path)
    got = sandbox.start_args("T1abcdef", mounts, seconds=960)
    assert got == [
        "docker", "run", "--detach", "--rm", "--init",
        "--name", "ai-support-T1abcdef",
        "--network", "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        "--memory", "1024m", "--memory-swap", "1024m",
        "--cpus", "1.0",
        "--pids-limit", "128",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m",
        "--mount", f"type=bind,source={mounts.code},target=/code,readonly",
        "--mount", f"type=bind,source={mounts.source},target=/odoo-src,readonly",
        "--mount", f"type=bind,source={mounts.logs},target=/logs,readonly",
        "--workdir", "/code",
        "--label", "sudoo.ai-support=1",
        "registry.example/ai-support-sandbox:1", "sleep", "960",
    ]  # fmt: skip
    for never in ("--privileged", "--env", "--env-file", "-e", "--volume", "-v", "--pid", "--ipc", "--device"):
        assert never not in got
    assert "docker.sock" not in " ".join(got) and "host" not in got
    assert sandbox.exec_args("T1abcdef", ["ls"]) == [
        "docker", "exec", "--user", "65534:65534", "--workdir", "/code", "ai-support-T1abcdef", "ls", "/code",
    ]  # fmt: skip
    assert sandbox.stop_args("T1abcdef") == ["docker", "rm", "--force", "ai-support-T1abcdef"]


def test_the_limits_come_from_the_settings_and_a_missing_image_or_odd_mount_refuses(tmp_path: Path) -> None:
    mounts = _mounts(tmp_path)
    live.change({"ai_support_sandbox_memory_mb": 512, "ai_support_sandbox_cpus": 0.5, "ai_support_sandbox_pids": 64})
    got = sandbox.start_args("T1abcdef", mounts)
    assert got[got.index("--memory") + 1] == "512m" and got[got.index("--cpus") + 1] == "0.5"
    assert got[got.index("--pids-limit") + 1] == "64"
    live.change({"ai_support_sandbox_image": ""})
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.start_args("T1abcdef", mounts)
    live.change({"ai_support_sandbox_image": "-v /:/host"})
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.start_args("T1abcdef", mounts)
    live.change(ON)
    outside = sandbox.Mounts("/etc", mounts.source, mounts.logs, mounts.base)
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.start_args("T1abcdef", outside)
    comma = sandbox.Mounts(mounts.code + ",target=/x", mounts.source, mounts.logs, mounts.base)
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.start_args("T1abcdef", comma)
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.container_name("../x")


def test_a_command_result_is_cut_scrubbed_and_a_refusal_is_a_result_not_an_error() -> None:
    live.change({"ai_support_command_output_bytes": 1024})
    seen: list[list[str]] = []

    def runner(args: list[str], timeout: float) -> tuple[int, bytes]:
        seen.append(args)
        return 0, b"db_password = hunter2hunter2\n" + b"line\n" * 1000

    done = sandbox.run_command("T1abcdef", ["cat", "models/a.py"], runner)
    assert done.cut and len(done.output) <= 1024 and "hunter2hunter2" not in done.output and done.hidden >= 1
    refused = sandbox.run_command("T1abcdef", ["sh", "-c", "id"], runner)
    assert refused.refused and refused.exit_code == 126 and len(seen) == 1


def test_the_sandbox_context_starts_then_stops_the_container(tmp_path: Path) -> None:
    calls: list[list[str]] = []

    def runner(args: list[str], timeout: float) -> tuple[int, bytes]:
        calls.append(args)
        return 0, b"ok"

    with sandbox.DockerSandbox("T1abcdef", _mounts(tmp_path), runner) as box:
        assert box.run(["ls"]).output == "ok"
    assert [c[1] for c in calls] == ["run", "exec", "rm"]

    def failing(args: list[str], timeout: float) -> tuple[int, bytes]:
        return 125, b"no"

    with pytest.raises(sandbox.SandboxRefused), sandbox.DockerSandbox("T1abcdef", _mounts(tmp_path), failing):
        pass


@pytest.mark.parametrize(
    "query",
    [
        "SELECT id, name FROM res_partner WHERE active",
        "select count(*) from sale_order where state = 'sale';",
        "WITH s AS (SELECT id FROM sale_order) SELECT * FROM s",
        "SELECT comment FROM res_partner WHERE name = 'delete me'",
    ],
)
def test_a_read_only_query_passes(query: str) -> None:
    assert sandbox.check_sql(query)


@pytest.mark.parametrize(
    "query",
    [
        "",
        "DELETE FROM res_partner",
        "SELECT 1; DROP TABLE res_partner",
        "WITH x AS (DELETE FROM res_partner RETURNING id) SELECT * FROM x",
        "WITH x AS (UPDATE res_users SET password = 'a' RETURNING id) SELECT * FROM x",
        "SELECT * INTO backup FROM res_users",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT set_config('default_transaction_read_only', 'off', false)",
        "SELECT pg_sleep(100)",
        "SELECT * FROM dblink('x', 'y') AS t(a int)",
        "COPY res_users TO '/tmp/x'",
        "SELECT 1 -- comment",
        "SELECT /* x */ 1",
        "SELECT * FROM res_users FOR UPDATE",
        "x" * 5000,
    ],
)
def test_anything_that_writes_or_reaches_out_is_refused(query: str) -> None:
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.check_sql(query)


def test_the_psql_arguments_are_read_only_with_a_timeout_and_a_row_cap() -> None:
    got = sandbox.sql_args("copy_db-1", "SELECT id FROM res_partner;", rows=5000)
    assert got[:2] == ["psql", "--no-psqlrc"] and "SET default_transaction_read_only = on" in got
    assert "SET statement_timeout = '10s'" in got
    assert got[-1] == "SELECT * FROM (SELECT id FROM res_partner) AS q LIMIT 1000"
    with pytest.raises(sandbox.SandboxRefused):
        sandbox.sql_args("db; drop", "SELECT 1")


# --- the webhook ------------------------------------------------------------------------------------------------
URL = "https://receiver.example/hooks/sudoo"
SECRET = "whsec-not-real"


class Receiver:
    def __init__(self, *outcomes: Any) -> None:
        self.outcomes = list(outcomes) or [200]
        self.sent: list[tuple[str, bytes, dict[str, str]]] = []

    def __call__(self, url: str, data: bytes, headers: dict[str, str], timeout: float) -> int:
        self.sent.append((url, data, headers))
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return int(outcome)


def _finished(**over: Any) -> dict[str, Any]:
    live.change({"ai_support_webhook_url": URL, "ai_support_webhook_secret": SECRET})
    _ticket()
    tickets.finish("T1abcdef", "found", "", "The cause is in sale.py line 40.", "SECRET DETAILS of the report")
    found = tickets.get("T1abcdef")
    assert found is not None
    return found


def test_nothing_is_queued_without_a_webhook() -> None:
    _ticket()
    tickets.finish("T1abcdef", "not_found", "", "We could not find it.", "")
    assert not tickets.get("T1abcdef").get("webhook")  # type: ignore[union-attr]
    assert webhook.tick(Receiver()) == []


def test_a_finished_ticket_sends_a_signed_message_without_the_report() -> None:
    found = _finished()
    assert found["webhook"]["state"] == "pending"
    receiver = Receiver(200)
    assert webhook.tick(receiver) == ["T1abcdef"]
    url, data, headers = receiver.sent[0]
    assert url == URL and headers["X-Sudoo-Event"] == "ticket.finished"
    expected = "sha256=" + hmac.new(SECRET.encode(), data, hashlib.sha256).hexdigest()
    assert headers["X-Sudoo-Signature"] == expected
    message = json.loads(data)
    assert message["event"] == "ticket.finished" and message["outcome"] == "found" and message["attempt"] == 1
    assert message["ticket"] == "T1abcdef" and message["external_reference"] == "ODOO-7"
    assert message["summary"] == "The cause is in sale.py line 40." and "sent_at" in message
    assert "SECRET DETAILS" not in data.decode() and SECRET not in data.decode() and len(data) <= webhook.MAX_BODY
    done = tickets.get("T1abcdef")
    assert done is not None and done["webhook"]["state"] == "sent"
    assert any(e["kind"] == "webhook" and "sent" in e["text"] for e in done["timeline"])
    assert webhook.tick(receiver) == []  # sent once


def test_a_cancelled_ticket_announces_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tickets, "can_see", lambda user, ticket: True)  # who may cancel is tested in test_ai_support
    monkeypatch.setattr(tickets, "asked_by", lambda user, ticket: True)
    live.change({"ai_support_webhook_url": URL, "ai_support_webhook_secret": SECRET})
    _ticket()
    tickets.cancel("T1abcdef", {"name": "ada", "role": "admin", "token_id": None})
    assert tickets.get("T1abcdef")["webhook"]["state"] == "pending"  # type: ignore[index]
    receiver = Receiver(200)
    webhook.tick(receiver)
    assert json.loads(receiver.sent[0][1])["outcome"] == "stopped"
    assert json.loads(receiver.sent[0][1])["reason"] == "cancelled"


def test_a_failed_send_is_tried_again_later_with_a_growing_wait_and_every_attempt_is_on_the_timeline() -> None:
    _finished()
    now = time.time()
    receiver = Receiver(guard.DeliveryError("answered HTTP 503", True, 503), guard.DeliveryError("x", True), 200)
    assert webhook.tick(receiver, now=now) == ["T1abcdef"]
    hook = tickets.get("T1abcdef")["webhook"]  # type: ignore[index]
    assert hook["state"] == "pending" and hook["attempts"] == 1 and abs(hook["next"] - (now + 60)) < 1
    assert webhook.tick(receiver, now=now + 30) == []  # not due yet
    assert webhook.tick(receiver, now=now + 61) == ["T1abcdef"]
    assert abs(tickets.get("T1abcdef")["webhook"]["next"] - (now + 61 + 300)) < 1  # type: ignore[index]
    assert webhook.tick(receiver, now=now + 400) == ["T1abcdef"]
    done = tickets.get("T1abcdef")
    assert done is not None and done["webhook"]["state"] == "sent"
    assert json.loads(receiver.sent[-1][1])["attempt"] == 3
    assert sum(1 for e in done["timeline"] if e["kind"] == "webhook") == 3


def test_a_refused_address_is_not_tried_again_and_a_day_is_the_limit() -> None:
    _finished()
    receiver = Receiver(guard.Refused("The address leads to a private network."))
    webhook.tick(receiver)
    assert tickets.get("T1abcdef")["webhook"]["state"] == "failed"  # type: ignore[index]
    _empty()
    _finished()
    now = time.time()
    always = Receiver(guard.DeliveryError("answered HTTP 500", True, 500))
    for step in range(12):
        webhook.tick(always, now=now + step * 50000)
    final = tickets.get("T1abcdef")
    assert final is not None and final["webhook"]["state"] == "failed" and final["webhook"]["attempts"] < 8


def test_a_client_error_from_the_receiver_is_not_retried() -> None:
    _finished()
    webhook.tick(Receiver(guard.DeliveryError("answered HTTP 400", False, 400)))
    assert tickets.get("T1abcdef")["webhook"]["state"] == "failed"  # type: ignore[index]


def test_the_webhook_address_and_key_are_secret_settings() -> None:
    from sudoo import config

    assert "ai_support_webhook_url" in config.SECRET and "ai_support_webhook_secret" in config.SECRET
    assert "ai_support_api_key" in config.SECRET


def test_the_api_version_is_one_setting_the_proxy_sends(monkeypatch: pytest.MonkeyPatch) -> None:
    _ticket()
    monkeypatch.setattr(settings, "ai_support_api_version", "2027-01-15")
    fake = Provider()
    proxy.call("T1abcdef", {"messages": MESSAGES}, fake)
    assert fake.calls[0][2]["anthropic-version"] == "2027-01-15"
    assert "2023-06-01" not in Path(proxy.__file__).read_text()
    assert "temperature" not in proxy.ALLOWED_FIELDS
    for bad in ("latest", "2026-10", "2026-10-21; x"):
        with pytest.raises(ValidationError):
            Settings(ai_support_api_version=bad)
