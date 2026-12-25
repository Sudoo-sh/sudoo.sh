"""Ask AI: who may ask, one question from its start to its answer, and what is kept.

A question is a document in the collection "ask_ai": what it is about, who asked, its status and, at the end, the
answer or the reason there is none. It runs on a thread of its own in the process that took it; the web app polls the
document. A plugin that never returns cannot hold anything: at the deadline the question reads as stopped, its place is
free again, and nothing the plugin was given works any more.

    status    running, done (with an answer), stopped (a limit; perhaps with what was found so far), failed
    reason    of stopped: time, tokens, requests, files, budget, off, cancelled; of failed: the plugin's error code
              (provider_auth...), "plugin" or "interrupted"

The question's text and the answer are kept ASK_AI_KEEP_DAYS, for the people who may ask about the same failure. The
evidence, the files and what was sent are not kept.
"""

from __future__ import annotations

import contextlib
import logging
import re
import secrets
import threading
import time
from collections.abc import Mapping
from functools import cache
from typing import Any

from sudoo_plugin_sdk import ServiceError
from sudoo_plugin_sdk.plugins import FailureAnswer, FailureHelperError, RunStopped, TokenUsage

from sudoo import accounts, plugin_callers, plugin_guard, plugin_manager, plugin_settings, plugins, projects
from sudoo.config import settings
from sudoo.core import audit
from sudoo.projects import access
from sudoo.repos import mirror
from sudoo.repos.modules import BranchMissing
from sudoo.storage import storage

from . import evidence, usage
from .files import Files, hidden, mask
from .run import Run, limits_now

log = logging.getLogger("sudoo.ask_ai")

COLLECTION = "ask_ai"
QUESTION_MAX = 1000
RIGHTS = {"developers": "instances.update", "maintainers": "projects.manage", "admins": "projects.access"}
ERRORS = (
    "provider_auth",
    "provider_busy",
    "provider_unavailable",
    "provider_timeout",
    "provider_refused",
    "bad_answer",
)
STOPS = ("time", "tokens", "requests", "files", "budget", "off", "cancelled")
TEXTS = {"summary": 600, "cause": 6000, "fix": 6000, "patch": 20_000}
REFERENCES, NOTE_MAX = 20, 300
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


class Refused(Exception):
    """The question cannot be asked: a code the web app has a sentence for."""

    def __init__(self, code: str, status: int = 409) -> None:
        super().__init__(code)
        self.code, self.status = code, status


# ---------------------------------------------------------------- who and what


@cache
def _load(entry: str) -> Any:
    return plugin_guard.load_safely(
        plugins.FAILURE_HELPER_GROUP, entry, settings, passthrough=(ServiceError, RunStopped, FailureHelperError)
    )


plugin_guard.on_reset(plugins.FAILURE_HELPER_GROUP, _load.cache_clear)


def helper(project_id: str) -> tuple[str, Any]:
    """(plugin id, the plugin) that answers for this project; Refused when there is none."""
    if not settings.ask_ai_enabled:
        raise Refused("off")
    found = [
        (plugin_id, entry)
        for plugin_id, entry in plugin_manager.providers(plugins.FAILURE_HELPER_GROUP)
        if not plugin_guard.disabled(plugins.FAILURE_HELPER_GROUP, entry)
        and "instances.read" in plugin_callers.permissions_of(plugin_id)
    ]
    if not found:
        raise Refused("no_plugin")
    here = [(plugin_id, entry) for plugin_id, entry in found if plugin_settings.on_for(plugin_id, project_id)]
    if not here:
        raise Refused("project_off")
    for plugin_id, entry in here:
        rec = plugin_manager.record(plugin_id)
        if rec is not None and plugin_settings.ready(rec) and (made := _load(entry)) is not None:
            return plugin_id, made
    raise Refused("not_ready")


def may_ask(user: Mapping[str, Any], project: Mapping[str, Any], branch: str, instance: str | None = None) -> bool:
    """A signed-in person who may read the branch's logs and has the level ASK_AI_WHO names there; about an `instance`,
    one who may read its logs too (its stage can differ from its branch's). API tokens and plugins may not: a question
    spends the panel's money and sends its code out."""
    if user.get("token_id") or access.CEILING in user or accounts.get(str(user["name"])) is None:
        return False
    if instance is not None:
        owner, _branch = access.scope_of_instance(instance)
        if (
            owner is None
            or owner["id"] != project["id"]
            or not access.allowed_instance(user, "instances.logs", instance)
        ):
            return False
    wanted = ("instances.logs", RIGHTS[settings.ask_ai_who])
    return all(access.allowed(user, right, project, branch) for right in wanted)


def sent_to(plugin_id: str) -> list[str]:
    rec = plugin_manager.record(plugin_id)
    return [found["host"] for found in plugin_settings.destinations(rec)] if rec else []


def state(user: Mapping[str, Any], target: evidence.Target) -> dict[str, Any]:
    """Whether this person can ask about `target` now, else why not (`reason`), and the latest question about it."""
    reason, plugin_id, label = None, None, None
    if not may_ask(user, target.project, target.branch, target.instance):
        return {"available": False, "reason": "role", "helper": None, "sent_to": [], "latest": None}
    try:
        plugin_id, made = helper(str(target.project["id"]))
        label = str(getattr(made, "label", "") or plugin_id)[:60]
        reason = "not_failed" if target.evidence is None else usage.spent(plugin_id)
    except Refused as refused:
        reason = refused.code
    return {
        "available": reason is None,
        "reason": reason,
        "helper": label,
        "sent_to": sent_to(plugin_id) if plugin_id else [],
        "latest": latest(target),
    }


# ---------------------------------------------------------------- the questions kept


def _about(target: evidence.Target) -> tuple[str, str, str]:
    return str(target.project["id"]), target.kind, target.id


def latest(target: evidence.Target) -> dict[str, Any] | None:
    found = [d for d in storage().all(COLLECTION).values() if (d["project"], d["kind"], d["target"]) == _about(target)]
    return shown(max(found, key=lambda d: float(d["started_at"]))) if found else None


def get(question_id: str) -> dict[str, Any] | None:
    found = storage().get(COLLECTION, question_id) if re.fullmatch(r"[0-9a-f]{24}", question_id) else None
    return dict(found) if found else None


def shown(doc: Mapping[str, Any]) -> dict[str, Any]:
    """A question as the API shows it. One whose deadline passed without an end reads as stopped."""
    found = {key: doc.get(key) for key in (
        "id", "project", "branch", "kind", "target", "user", "question", "language", "status", "reason", "step",
        "started_at", "finished_at", "answer", "usage",
    )}  # fmt: skip
    if found["status"] == "running" and time.time() > float(doc["until"]) + usage.GRACE:
        found |= {"status": "stopped", "reason": "time", "finished_at": doc["until"]}
    return found


def _update(question_id: str, **values: Any) -> None:
    def change(found: dict[str, Any] | None) -> dict[str, Any] | None:
        if found is None or found["status"] != "running":
            return found  # it ended meanwhile: the end stands
        return {**found, **values}

    storage().change(COLLECTION, question_id, change)


def cancel(question_id: str) -> None:
    _update(question_id, cancelled=True)


def prune() -> None:
    """Remove the questions older than ASK_AI_KEEP_DAYS, and last year's counters."""
    oldest = time.time() - settings.ask_ai_keep_days * 86400
    for question_id, doc in storage().all(COLLECTION).items():
        if float(doc["started_at"]) < oldest:
            storage().delete(COLLECTION, question_id)
    kept_from = usage.month(time.time() - 400 * 86400)
    for name in storage().all(usage.COLLECTION):
        if name != usage.NOW and name.rsplit(":", 1)[-1] < kept_from:
            storage().delete(usage.COLLECTION, name)


# ---------------------------------------------------------------- asking


def ask(user: Mapping[str, Any], ip: str | None, target: evidence.Target, question: str, language: str) -> str:
    """Start a question; returns its id. Refused with a code when it cannot be asked now."""
    if not may_ask(user, target.project, target.branch, target.instance):
        raise Refused("role", 403)
    plugin_id, made = helper(str(target.project["id"]))
    if target.evidence is None:
        raise Refused("not_failed")
    question_id = secrets.token_hex(12)
    limits = limits_now()
    until = time.time() + limits.seconds
    try:
        month = usage.start(plugin_id, question_id, str(user["name"]), until)
    except usage.Limit as limit:
        raise Refused(limit.reason, 429 if limit.reason in ("busy", "person") else 409) from None
    project_id, kind, about = _about(target)
    storage().put(
        COLLECTION,
        question_id,
        {
            "id": question_id,
            "plugin": plugin_id,
            "project": project_id,
            "branch": target.branch,
            "kind": kind,
            "target": about,
            "user": str(user["name"]),
            "question": question,
            "language": language,
            "status": "running",
            "step": "reading",
            "started_at": time.time(),
            "until": until,
        },
    )
    audit.record(str(user["name"]), ip, "asked AI", target=about, detail=f"{kind} in {project_id} [{plugin_id}]")
    threading.Thread(
        target=_answer,
        args=(plugin_id, made, dict(user), ip, target, question_id, question, language, limits, month),
        name=f"ask-ai-{question_id}",
        daemon=True,
    ).start()
    return question_id


def _stopped(question_id: str, plugin_id: str, user: Mapping[str, Any], target: evidence.Target) -> str | None:
    """Why a running question must end now: somebody cancelled it, or it would no longer be allowed to start."""
    doc = storage().get(COLLECTION, question_id)
    if doc is None or doc.get("cancelled"):
        return "cancelled"
    account = accounts.get(str(user["name"]))
    project = projects.get(str(target.project["id"]))
    if not settings.ask_ai_enabled or account is None or accounts.is_disabled(account) or project is None:
        return "off"
    rec = plugin_manager.record(plugin_id)
    if rec is None or not plugin_manager.allowed(rec)[0] or not plugin_settings.on_for(plugin_id, str(project["id"])):
        return "off"
    current = {**user, "role": account.get("role") or user.get("role")}
    return None if may_ask(current, project, target.branch, target.instance) else "off"


def _answer(
    plugin_id: str, made: Any, user: dict[str, Any], ip: str | None, target: evidence.Target, question_id: str,
    question: str, language: str, limits: Any, month: str,
) -> None:  # fmt: skip
    """The question's thread."""
    end: dict[str, Any] = {"status": "failed", "reason": "interrupted"}
    run: Run | None = None

    def note(ok: bool, detail: str) -> None:
        audit.record(str(user["name"]), ip, "plugin request", ok=ok, detail=f"{detail} [{plugin_id}]")

    try:
        copy, sha = None, ""
        if "code.read" in plugin_callers.permissions_of(plugin_id):
            with contextlib.suppress(mirror.GitError, BranchMissing):  # it answers from the log alone
                copy, sha = evidence.repository(target)
        source = Files(copy, sha) if copy else None
        shown_evidence = evidence.complete(target, copy, sha)
        with plugin_callers.issue(plugin_id, user, via="session", ip=ip) as caller:
            run = Run(
                plugin_id=plugin_id,
                question_id=question_id,
                month=month,
                caller=caller,
                question=question,
                language=language,
                limits=limits,
                files=source,
                stopped=lambda: _stopped(question_id, plugin_id, user, target),
                step=lambda step: _update(question_id, step=step),
                log=note,
            )
            run.check()
            end = _finished(made.explain(shown_evidence, run), run, source, len(shown_evidence.lines))
    except RunStopped as stop:
        end = {"status": "stopped", "reason": stop.reason if stop.reason in STOPS else "off"}
    except FailureHelperError as error:
        if run is not None and isinstance(error.usage, TokenUsage):  # a failed question is charged too
            with contextlib.suppress(TypeError, ValueError, OverflowError):
                run.report(int(error.usage.input_tokens), int(error.usage.output_tokens))
        end = {"status": "failed", "reason": error.code if error.code in ERRORS else "plugin"}
        log.warning("ask ai: %s could not answer: %s", plugin_id, end["reason"])
    except ServiceError as error:
        end = {"status": "failed", "reason": "not_ready" if error.status == 409 else "plugin"}
        log.warning("ask ai: %s was refused something it needs: %s", plugin_id, error.detail)
    except Exception as error:  # noqa: BLE001 - counted by plugin_guard; the person gets a sentence, no details
        end = {"status": "failed", "reason": "plugin"}
        log.warning("ask ai: %s failed: %s", plugin_id, type(error).__name__)
    finally:
        used = {"input_tokens": 0, "output_tokens": 0}
        if run is not None:
            run.close()
            counted = run.used()
            used = {"input_tokens": counted.input_tokens, "output_tokens": counted.output_tokens}
        usage.end(question_id)
        _update(question_id, **end, finished_at=time.time(), usage=used)
        spent = f"{used['input_tokens']} tokens in, {used['output_tokens']} out"
        what = f"{end['status']}{' (' + str(end['reason']) + ')' if end.get('reason') else ''}"
        audit.record(str(user["name"]), ip, "AI answer", target=target.id, ok=end["status"] != "failed",
                     detail=f"{what}, {spent} [{plugin_id}]")  # fmt: skip


# ---------------------------------------------------------------- the answer


def _text(value: Any, limit: int) -> str:
    """Plain text of at most `limit` characters: no control characters, no marks that turn text around, and what looks
    like a key hidden, should the model repeat one."""
    return mask(_CONTROL.sub("", str(value or "").replace("\r\n", "\n"))).strip()[:limit]


def _finished(answer: Any, run: Run, source: Files | None, lines: int) -> dict[str, Any]:
    if not isinstance(answer, FailureAnswer) or answer.outcome not in ("found", "not_found", "stopped"):
        raise FailureHelperError("bad_answer")
    run.report(int(answer.usage.input_tokens), int(answer.usage.output_tokens))
    texts = {name: _text(getattr(answer, name), limit) for name, limit in TEXTS.items()}
    if not texts["summary"]:
        raise FailureHelperError("bad_answer")
    known: set[str] = set()
    if source is not None and answer.files:
        with contextlib.suppress(ServiceError):
            known = set(source.paths())
    found = {
        **texts,
        "outcome": answer.outcome,
        "confidence": answer.confidence if answer.confidence in ("low", "medium", "high") else "",
        "files": [
            {"path": ref.path, "line": ref.line if isinstance(ref.line, int) and ref.line > 0 else None,
             "note": _text(ref.note, NOTE_MAX)}
            for ref in answer.files if ref.path in known and not hidden(ref.path)
        ][:REFERENCES],
        "lines": [
            {"number": ref.number, "note": _text(ref.note, NOTE_MAX)}
            for ref in answer.lines if isinstance(ref.number, int) and 1 <= ref.number <= lines
        ][:REFERENCES],
    }  # fmt: skip
    return {"status": "stopped" if answer.outcome == "stopped" else "done", "reason": None, "answer": found}
