"""The Arabic of what the panel says in English about a failure (core/failure.py), for the Arabic e-mails. The web app
translates the same sentences in the browser (web/src/lib/server-reasons.ts explains how a sentence is written there);
reasons_ar.json is written from the web app's own words by web/src/lib/server-reasons.test.ts, and
tests/server_reasons_ar.json holds the Arabic of a sample both are tested against, so they cannot drift apart."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from sudoo.instances.job_titles_ar import ar_count, ltr
from sudoo.instances.job_titles_ar import translate as title

_FILE = Path(__file__).with_name("reasons_ar.json")
_HOLE = re.compile(r"\{(n|step)?\}")
_PLACE = re.compile(r"\{(\d)(?:#(\w+))?\}")
_SENTENCE_END = re.compile(r"(?<=[.!?:]) +")

Pattern = tuple[re.Pattern[str], list[str], str]


@lru_cache(maxsize=1)
def _words() -> tuple[dict[str, str], dict[str, dict[str, str]], list[Pattern]]:
    """(the sentences, the counted words, the sentences with values: the most precise first)."""
    found = json.loads(_FILE.read_text(encoding="utf-8"))
    texts: dict[str, str] = found["texts"]
    patterns = []
    for english, arabic in texts.items():
        if "{" not in english:
            continue
        kinds = [match[1] or "" for match in _HOLE.finditer(english)]
        fixed = re.split(r"\{(?:n|step)?\}", english)
        holes = [r"([0-9][0-9.,]*)" if kind == "n" else "(.+?)" for kind in kinds] + [""]
        source = "".join(re.escape(part) + hole for part, hole in zip(fixed, holes, strict=True))
        patterns.append((len("".join(fixed)), (re.compile(source), kinds, arabic)))
    patterns.sort(key=lambda one: -one[0])
    return texts, found["units"], [pattern for _, pattern in patterns]


def _value(text: str, kind: str) -> str:
    if kind == "n":
        return text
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
