"""What Ask AI used this month, and the limits that stop it.

Collection "ask_ai_usage": one document per plugin and month ("<plugin>:<YYYY-MM>": questions, input, output, tokens,
held), and "now" (the questions running, and when each person asked in the last hour). Every check and its change are
one atomic write, so questions asked at the same moment, by any process, cannot pass a limit together.

Tokens are held before a request leaves (an estimate) and charged when its answer arrives. A request that ended
without a readable count is charged its estimate, so an error never makes the budget look larger than it is.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from sudoo.config import settings
from sudoo.storage import storage

COLLECTION = "ask_ai_usage"
NOW = "now"
HOUR = 3600
GRACE = 30  # seconds after its deadline until a question that never ended stops counting as running


class Limit(Exception):
    """A limit is reached: "busy", "person", "questions" or "budget"."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def month(at: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if at is None else at, UTC).strftime("%Y-%m")


def key(plugin_id: str) -> str:
    return f"{plugin_id}:{month()}"


def _month(found: dict[str, Any] | None) -> dict[str, Any]:
    """The month's document; what a question that never ended still held is charged."""
    doc = {"questions": 0, "input": 0, "output": 0, "tokens": 0, "held": {}, **(found or {})}
    late = [q for q, hold in doc["held"].items() if hold["until"] + GRACE < time.time()]
    if late:
        doc["tokens"] += sum(doc["held"][q]["tokens"] for q in late)
        doc["held"] = {q: hold for q, hold in doc["held"].items() if q not in late}
    return doc


def of(plugin_id: str) -> dict[str, int]:
    doc = _month(storage().get(COLLECTION, key(plugin_id)))
    return {
        "questions": doc["questions"],
        "questions_limit": settings.ask_ai_questions_per_month,
        "tokens": doc["tokens"],
        "input_tokens": doc["input"],
        "output_tokens": doc["output"],
        "tokens_limit": settings.ask_ai_tokens_per_month,
    }


def spent(plugin_id: str) -> str | None:
    """ "questions" or "budget" when the month has none left."""
    found = of(plugin_id)
    if found["questions"] >= found["questions_limit"]:
        return "questions"
    return "budget" if found["tokens"] >= found["tokens_limit"] else None


def start(plugin_id: str, question: str, user: str, until: float) -> str:
    """Count a new question, or raise Limit; returns the month it is charged to."""
    now = time.time()

    def admit(found: dict[str, Any] | None) -> dict[str, Any]:
        running = {q: end for q, end in ((found or {}).get("running") or {}).items() if end + GRACE > now}
        asked = [a for a in (found or {}).get("asked") or [] if a["at"] > now - HOUR]
        if len(running) >= settings.ask_ai_running:
            raise Limit("busy")
        if sum(a["user"] == user for a in asked) >= settings.ask_ai_per_person_hour:
            raise Limit("person")
        asked.append({"at": now, "user": user, "question": question})
        return {"running": {**running, question: until}, "asked": asked}

    def count(found: dict[str, Any] | None) -> dict[str, Any]:
        doc = _month(found)
        if doc["questions"] >= settings.ask_ai_questions_per_month:
            raise Limit("questions")
        if doc["tokens"] >= settings.ask_ai_tokens_per_month:
            raise Limit("budget")
        return {**doc, "questions": doc["questions"] + 1}

    storage().change(COLLECTION, NOW, admit)
    where = key(plugin_id)
    try:
        storage().change(COLLECTION, where, count)
    except BaseException:
        storage().change(COLLECTION, NOW, lambda found: _without(found, question, forget=True))
        raise
    return where


def _without(found: dict[str, Any] | None, question: str, forget: bool = False) -> dict[str, Any]:
    doc = {"running": {}, "asked": [], **(found or {})}
    doc["running"] = {q: end for q, end in doc["running"].items() if q != question}
    if forget:
        doc["asked"] = [a for a in doc["asked"] if a["question"] != question]
    return doc


def hold(where: str, question: str, tokens: int, until: float) -> None:
    """Set `tokens` aside for a request that is about to leave; Limit("budget") when the month does not have them."""

    def change(found: dict[str, Any] | None) -> dict[str, Any]:
        doc = _month(found)
        if doc["tokens"] + sum(h["tokens"] for h in doc["held"].values()) + tokens > settings.ask_ai_tokens_per_month:
            raise Limit("budget")
        mine = doc["held"].get(question) or {"tokens": 0}
        return {**doc, "held": {**doc["held"], question: {"tokens": mine["tokens"] + tokens, "until": until}}}

    storage().change(COLLECTION, where, change)


def charge(where: str, question: str, held: int, used_input: int, used_output: int) -> None:
    """Replace what was held for a request by what it used."""

    def change(found: dict[str, Any] | None) -> dict[str, Any]:
        doc = _month(found)
        mine = doc["held"].get(question)
        others = {q: h for q, h in doc["held"].items() if q != question}
        if mine and mine["tokens"] > held:
            others[question] = {**mine, "tokens": mine["tokens"] - held}
        return {
            **doc,
            "held": others,
            "input": doc["input"] + used_input,
            "output": doc["output"] + used_output,
            "tokens": doc["tokens"] + used_input + used_output,
        }

    storage().change(COLLECTION, where, change)


def end(question: str) -> None:
    storage().change(COLLECTION, NOW, lambda found: _without(found, question))
