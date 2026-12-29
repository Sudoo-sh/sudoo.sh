"""The Arabic of failure reasons and status texts (core/reasons_ar.py): the same as the web app's
(tests/server_reasons_ar.json, written by web/src/lib/server-reasons.test.ts), and complete for what the panel says."""

from __future__ import annotations

import ast
import json
import re
import uuid
from pathlib import Path
from typing import Any

import pytest
from tests.server_texts import SOURCE, clean, let_go, reader

from sudoo import mail, projects
from sudoo.core import build_reasons, failure, failure_rules, hints
from sudoo.core.jobs import Job
from sudoo.core.reasons_ar import _words, in_arabic
from sudoo.projects import push_failed

SAMPLE: dict[str, str] = json.loads((Path(__file__).parent / "server_reasons_ar.json").read_text())


@pytest.mark.parametrize("english", SAMPLE)
def test_the_mails_say_the_same_as_the_web_app(english: str) -> None:
    assert in_arabic(english) == SAMPLE[english]


# ------------------------------------------------------------------ nothing the panel says is left out


source = pytest.fixture(scope="module", autouse=True, name="source")(let_go)
VALUE = "7"  # fits every place in a sentence: a name, a number, a step


_OWN = "\n".join(_words()[0].values())  # an example or a command inside the Arabic itself


def _left(english: str) -> str:
    """What of a text stays English when it is shown in Arabic, "" when nothing does."""
    text = re.sub(r"\{\w*\}", VALUE, english)
    shown = in_arabic(text)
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
