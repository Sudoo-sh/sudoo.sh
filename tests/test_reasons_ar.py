"""The Arabic of failure reasons and status texts (core/reasons_ar.py): the same as the web app's
(tests/server_reasons_ar.json, written by web/src/lib/server-reasons.test.ts), and complete for what the panel says."""

from __future__ import annotations

import ast
import json
import re
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from tests.server_texts import SOURCE, clean, let_go, reader

from sudoo import mail, projects
from sudoo.alerts import watch
from sudoo.core import build_reasons, failure, failure_rules, hints
from sudoo.core.jobs import Job
from sudoo.core.reasons_ar import _notices, _words, in_arabic, notice_in_arabic
from sudoo.instances import capacity as capacity_module
from sudoo.projects import push_failed

SAMPLE: dict[str, str] = json.loads((Path(__file__).parent / "server_reasons_ar.json").read_text())


@pytest.mark.parametrize("english", SAMPLE)
def test_the_mails_say_the_same_as_the_web_app(english: str) -> None:
    assert notice_in_arabic(english) == SAMPLE[english]


# ------------------------------------------------------------------ nothing the panel says is left out


source = pytest.fixture(scope="module", autouse=True, name="source")(let_go)
VALUE = "7"  # fits every place in a sentence: a name, a number, a step


_OWN = "\n".join([*_words()[0].values(), *_notices()[0].values()])  # an example or a command inside the Arabic itself


def _left(english: str, translate: Callable[[str], str] = in_arabic) -> str:
    """What of a text stays English when it is shown in Arabic, "" when nothing does."""
    text = re.sub(r"\{\w*\}", VALUE, english)
    shown = translate(text)
    if shown == text:
        return "" if not text.strip(f" .:{VALUE}") else text
    kept = [
        piece
        for piece in re.findall("\u2066(.+?)\u2069", shown)
        if " " in piece and piece in text and piece not in _OWN
    ]
    return " ".join(piece for piece in kept if set(re.findall(r"\w+", piece)) != {VALUE})


def test_every_hint_and_rule_has_arabic() -> None:
    said = [hint for _, hint in hints._HINTS] + [hints._APP_NOT_FOUND, hints.GENERAL_HINT]
    said += [part for rule in failure_rules.RULES for part in (f"{rule.title}. {rule.explanation}", rule.fix)]
    said += [part for reason in build_reasons.TEXT.values() for part in reason]
    said += [*build_reasons.KEPT.values(), build_reasons.AGAIN]
    said += [failure.summary(step) for step in ("Downloading the code", "Restarting Odoo", None)]
    assert not [text for text in said if _left(text)]


def test_every_reason_a_job_gives_has_arabic() -> None:
    """The hint of a JobError (its message when it has none) and what a step writes as its own explanation."""
    read, found = reader(), {}
    for module, tree in read.trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = ast.unparse(node.func).split(".")[-1]
            given = [keyword.value for keyword in node.keywords if keyword.arg == "hint"]
            if called in ("JobError", "NotDownloaded", "GitTimedOut"):
                given = given or node.args[:1]
            elif called == "panel_hint":
                given = node.args[:1]
            else:
                continue
            for value in given:
                for text in read.texts(value, module):
                    # (): a cause that is only missing when the sentence is not said
                    if "()" not in text and (left := _left(clean(text))):
                        found[left] = f"{read.files[module]}:{node.lineno}"
    assert not found, f"add their Arabic to web/src/lib/server-reasons.json: {json.dumps(found, indent=1)}"


def test_every_status_text_has_arabic() -> None:
    """What status/checks.py says about a checked part: every text it can put in a result."""
    said = [
        "Switched off", "No answer within {n} seconds", "The gateway could not be reached", "HTTP {n}",
        "HTTP {n} while a job is running", "Slow answer: {n} ms", "The server's measurements stopped",
        "Disk almost full: {n}% free", "Memory high: {n}% used", "Measured", "No backup due yet", "No backup yet",
        "No off-site copy yet", "No answer within {n} seconds (a job is running)",
        *(f"{what} {age} ago" for what in ("Latest backup", "Latest off-site copy")
          for age in ("{n} min", "{n} h", "{n} days")),
        "Latest backup {n} h ago: the daily backup is late",
        # while a new instance installs its modules
        "HTTP {n} while modules are installed ({n} of {n})",
        "No answer within {n} seconds while modules are installed ({n} of {n})",
    ]  # fmt: skip
    assert not [text for text in said if _left(text.replace("{n}", "12"))]
    source = (SOURCE / "status" / "checks.py").read_text()
    known = " ".join(said)
    written = {
        part.strip(" :()%.")
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Return | ast.Assign | ast.IfExp)
        for one in ast.walk(node)
        if isinstance(one, ast.Constant) and isinstance(one.value, str)
        for part in [one.value]
        if re.match(r"^[A-Z][a-z]+( |$)", part)
    }
    assert written and not [part for part in written if part not in known], written


def _returned(module: str, name: str) -> set[str]:
    """Every text a function returns (each part of a pair)."""
    read, found = reader(), set[str]()
    for node in ast.walk(read.functions[module][name]):
        if isinstance(node, ast.Return) and node.value is not None:
            for part in node.value.elts if isinstance(node.value, ast.Tuple) else [node.value]:
                found |= read.texts(part, module)
    return found


def _called(module: str, *names: str) -> Iterable[ast.Call]:
    for node in ast.walk(reader().trees[module]):
        if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] in names:
            yield node


def test_every_alert_and_notification_has_arabic() -> None:
    """The titles, texts and facts of alerts and of the notifications to a project's channels."""
    read, said = reader(), set[str]()
    places = {"Alert": ["type", "title", "text", "instance", "path", "hint", "details"], "_alert": ["", "title", "text"],
              "emit": [], "notification": [], "_mail_super_admins": ["title", "title", "text"],
              "_notify_once": ["", "", "title", "text"]}  # fmt: skip
    for module in read.trees:
        for call in _called(module, *places):
            called = ast.unparse(call.func).split(".")[-1]
            names = places[called]
            if module == "sudoo.premium.loader":
                names = ["title", "text"]
            given = [value for name, value in zip(names, call.args, strict=False) if name in ("title", "text", "hint")]
            given += [k.value for k in call.keywords if k.arg in ("title", "text", "hint")]
            details = next((k.value for k in call.keywords if k.arg == "details"), None)
            given += [one for one in ast.walk(details) if isinstance(one, ast.JoinedStr)] if details else []
            for value in given:
                said |= read.texts(value, module)
    for module, name in (("sudoo.alerts.watch", "_stuck"), ("sudoo.instances.domain_worker", "probe")):
        said |= _returned(module, name)
    said |= {*watch._CAUSES.values(), "Failed at: Restarting Odoo", "Last line: 7", "Project: 7", "Branch: 7", "Instance: 7",
             "Commit: 7", "Cause: 7"}  # fmt: skip
    said |= {f"7 is now {stage}" for stage in ("staging", "development")}
    said |= {f"7 moved from staging to {stage}{by}." for stage in ("production", "development") for by in ("", " by 7")}
    # {} for a stage: said with the real ones above
    known = {"{} is now {}", "{} moved from {} to {}.", "{} moved from {} to {} by {}."}
    texts = {re.sub(r"\{\} (?=In the code|It will most)", "It waits for its database. ", clean(text)) for text in said}
    texts = {text.replace("expires on {}", "expires on 02 December 2026") for text in texts} - known
    left = sorted(filter(None, (_left(text, notice_in_arabic) for text in texts)))
    assert len(texts) > 90 and not left, left


def test_every_refusal_about_room_or_the_marketplace_has_arabic() -> None:
    read = reader()
    capacity = "sudoo.instances.capacity"
    said = {
        text
        for node in ast.walk(read.functions["sudoo.plugin_manager"]["_hub_message"])
        if isinstance(node, ast.Dict)
        for value in node.values
        for text in read.texts(value, "sudoo.plugin_manager")
    }
    said |= {text for name in ("describe_refusal", "refusal") for text in _returned(capacity, name)
             if "{}" not in text or "GB" in text}  # fmt: skip
    for count in (1, 3):  # the counted ones, as they are really said
        said.add(capacity_module.warning_text(count, count))
        for own in (True, False):
            admit = SimpleNamespace(user="omar", own_voice=own)
            said |= {capacity_module.describe_refusal(SimpleNamespace(kind=kind, limit=count, count=count), admit)
                     for kind in ("stale", "total", "own")}  # fmt: skip
    said |= {f"Memory is at 91% of this server (the warning starts at 85%). {capacity_words}"
             for capacity_words in ("Instances may slow down: pause the ones nobody uses, or give the server more memory.",)}  # fmt: skip
    said |= {f"{n} running; this server runs about 4 comfortably. Every instance may be slower until some of them pause."
             for n in ("1 instance is", "5 instances are")}  # fmt: skip
    left = sorted(filter(None, map(_left, said)))
    assert len(said) > 25 and not left, left


def test_every_problem_of_the_panel_itself_has_arabic() -> None:
    """The administrators' banner (GET /health): the title of every problem reported; its detail is the error itself."""
    read, said = reader(), set[str]()
    for module in read.trees:
        for call in _called(module, "report"):
            if len(call.args) > 2:
                said |= read.texts(call.args[2], module) - {"{}"}
    texts = {clean(text).replace("The {} plugin", "The storage plugin").replace("built-in {} plugin", "built-in storage plugin")
             for text in said}  # fmt: skip
    left = sorted(text for text in texts if in_arabic(text.replace("{}", VALUE)) == text.replace("{}", VALUE))
    assert len(texts) > 10 and not left, left


# ------------------------------------------------------------------ the Arabic e-mail about a failed push


def test_the_arabic_mail_says_the_reason_and_the_cause_in_arabic(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}
    pid = str(projects.create(repository=f"Acme/Reason{uuid.uuid4().hex[:6]}", odoo_version="18.0", edition="community",
                              origin="created", user="ada")["id"])  # fmt: skip
    monkeypatch.setattr(push_failed, "_language", lambda email: "ar")
    monkeypatch.setattr(mail, "send", lambda to, key, **values: sent.update(values, key=key))
    line = "fatal: Remote branch feature-a not found in upstream origin"
    job = Job(f"{pid}-dev", "Automatic update", "update", "system")
    job.details = {"build": "push", "pusher": {"name": "Huda", "email": "huda@example.com"}}
    failed = failure.describe("Downloading the code", hints.friendly_hint(line), line)
    commit = {"sha": "9e1f2aa", "full_sha": "9e1f2aa" + uuid.uuid4().hex[:33], "subject": "Fix"}
    try:
        assert push_failed.notify(job, pid, "feature-a", commit, failed)["emailed"]
    finally:
        projects.remove(pid)
    assert sent["key"] == "push_failed_ar"
    assert sent["reason"].startswith("لم يُعثر على الفرع. لا يوجد في مستودع الشيفرة فرع بهذا الاسم.")
    assert sent["what_to_do"].startswith("لم يُعثر على الفرع. تحقق من اسم الفرع.")
    assert not re.search(r"[A-Za-z]{3}", sent["reason"] + sent["what_to_do"])
    assert line in str(sent["details"])  # the line of the log itself is quoted as it is
