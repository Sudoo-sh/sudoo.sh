"""The Arabic of what the panel says in English about a failure (core/failure.py), for the Arabic e-mails. The web app
translates the same sentences in the browser (web/src/lib/server-reasons.ts explains how a sentence is written there);
reasons_ar.json is written from the web app's own words by web/src/lib/server-reasons.test.ts, and
tests/server_reasons_ar.json holds the Arabic of a sample both are tested against, so they cannot drift apart."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from sudoo.instances.job_titles_ar import ar_count, ltr
from sudoo.instances.job_titles_ar import translate as title

_FILE = Path(__file__).with_name("reasons_ar.json")
_HOLE = re.compile(r"\{(n|step|stage|plugin|month|raw)?\}")
_PLACE = re.compile(r"\{(\d)(?:#(\w+))?\}")
_SENTENCE_END = re.compile(r"(?<=[.!?:]) +")

Pattern = tuple[re.Pattern[str], list[str], str]


def _patterns(texts: dict[str, str], words: dict[str, dict[str, str]]) -> list[Pattern]:
    """The sentences with values, the most precise first."""
    patterns = []
    for english, arabic in texts.items():
        if "{" not in english:
            continue
        kinds = [match[1] or "" for match in _HOLE.finditer(english)]
        fixed = re.split(r"\{(?:n|step|stage|plugin|month|raw)?\}", english)
        hole = {"n": r"([0-9][0-9.,]*)"} | {kind: f"({'|'.join(known)})" for kind, known in words.items()}
        holes = [hole.get(kind, "(.+?)") for kind in kinds] + [""]
        source = "".join(re.escape(part) + hole for part, hole in zip(fixed, holes, strict=True))
        patterns.append((len("".join(fixed)), (re.compile(source), kinds, arabic)))
    patterns.sort(key=lambda one: -one[0])
    return [pattern for _, pattern in patterns]


@lru_cache(maxsize=1)
def _file() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = json.loads(_FILE.read_text(encoding="utf-8"))
    return found


@lru_cache(maxsize=1)
def _words() -> tuple[dict[str, str], dict[str, dict[str, str]], list[Pattern]]:
    """(the sentences, the counted words, the sentences with values: the most precise first)."""
    found = _file()
    return found["texts"], found["units"], _patterns(found["texts"], found["words"])


@lru_cache(maxsize=1)
def _notices() -> tuple[dict[str, str], list[Pattern]]:
    """The titles of alerts and notifications and the facts under them, apart: "{} is down" also fits a line of a log."""
    found = _file()
    return found["notices"], _patterns(found["notices"], found["words"])


def _value(text: str, kind: str) -> str:
    if kind == "n":
        return text
    if kind == "raw":
        return ltr(text)
    if kind in _file()["words"]:
        return str(_file()["words"][kind][text])
    if kind == "step":
        return ltr(text) if (shown := title(text)) == text else shown
    shown, some, whole = _sentences(text)
    if whole:
        return shown.removesuffix(".")
    return shown if some else ltr(text) if re.search(r"[A-Za-z]|^[0-9#]", text) else text


def _fill(arabic: str, values: tuple[str, ...], kinds: list[str]) -> str:
    def put(place: re.Match[str]) -> str:
        at = int(place[1]) - 1
        if not place[2]:
            return _value(values[at], kinds[at])
        return ar_count(values[at].replace(",", ""), _words()[1][place[2]])

    return _PLACE.sub(put, arabic)


def _fixed(text: str) -> str | None:
    texts = _words()[0]
    small, big = text[:1].lower() + text[1:], text[:1].upper() + text[1:]
    # the panel also ends a short message with a full stop, or begins it with a capital, to make it a sentence
    for form in (text, small, big, f"{text}."):
        if form in texts:
            return texts[form]
    if text.endswith("."):
        for form in (text, small, big):
            if form[:-1] in texts:
                return f"{texts[form[:-1]]}."
    return None


def _with_values(text: str) -> str | None:
    patterns, small = _words()[2], text[:1].lower() + text[1:]
    for end in ("", ".") if text.endswith(".") else ("",):
        for pattern, kinds, arabic in patterns:
            for form in (text, small):
                if found := pattern.fullmatch(form.removesuffix(end) if end else form):
                    return _fill(arabic, found.groups(), kinds) + end
    return None


def _sentences(text: str) -> tuple[str, bool, bool]:
    """(the text, whether some of it, whether all of it has Arabic)."""
    parts = _SENTENCE_END.split(text.strip())
    said: list[str] = []
    kept: list[str] = []  # neighbours without Arabic: one piece of the panel's text
    some, whole, start = False, True, 0
    while start < len(parts):
        ends = range(start + 1, len(parts) + 1)
        # the longest fixed text first, as an entry can be several sentences; then the shortest with values
        for end, read in [*((end, _fixed) for end in reversed(ends)), *((end, _with_values) for end in ends)]:
            if (found := read(" ".join(parts[start:end]))) is not None:
                said += [ltr(" ".join(kept)), found] if kept else [found]
                kept, some, start = [], True, end
                break
        else:
            kept.append(parts[start])
            whole, start = False, start + 1
    if kept:
        said.append(ltr(" ".join(kept)))
    return " ".join(said), some, whole


def in_arabic(text: str) -> str:
    """A reason in Arabic, sentence by sentence; what has none, such as a line of a log, stays as it is."""
    shown, some, _ = _sentences(text) if text else ("", False, False)
    return shown if some else text


def counted(count: int, unit: str) -> str:
    """A number with its counted word ("minute", "hour", "alert", ...)."""
    return ar_count(str(count), _words()[1][unit])


def notice_in_arabic(text: str) -> str:
    """The title of an alert or a notification, or a fact under it, in Arabic; what has none stays as it is."""
    texts, patterns = _notices()
    if text in texts:
        return texts[text]
    for pattern, kinds, arabic in patterns:
        if found := pattern.fullmatch(text):
            return _fill(arabic, found.groups(), kinds)
    return in_arabic(text)
