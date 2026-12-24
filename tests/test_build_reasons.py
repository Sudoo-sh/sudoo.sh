"""What people read when code could not be built (core/build_reasons.py): what was missing, that nothing was changed,
and what to do; in the web app the same sentences in English and Arabic."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from sudoo.core import build_reasons
from sudoo.core.jobs import CommandFailed, JobError, TimedOut
from sudoo.web.v1.resources import failure_resource, failure_without_log

MISSING = build_reasons.reason("package_missing", app="shop (develop)", package="fancy 9.9")


def test_a_known_reason_says_what_was_missing_what_is_in_use_and_what_to_do() -> None:
    found = build_reasons.explained(JobError("x", info=build_reasons.info(MISSING)), "version")
    assert found.hint == (
        "The app shop (develop) needs the package fancy 9.9, which does not exist. The instance was not changed: it "
        "still has the version from before. Correct the list of packages in the app, or ask its developer to. Then try "
        "again."
    )
    assert found.info == {"key": "build", "kept": "version", "reasons": [MISSING]}
    assert "No instance was created." in str(
        build_reasons.explained(JobError("x", info=build_reasons.info(MISSING)), "nothing").hint
    )


def test_several_reasons_are_all_named_and_the_same_advice_once() -> None:
    other = build_reasons.reason("package_missing", app="hr (main)", package="gone")
    hint = str(build_reasons.explained(JobError("x", info=build_reasons.info(MISSING, other)), "version").hint)
    assert "fancy 9.9" in hint and "hr (main)" in hint and hint.count("ask its developer") == 1


@pytest.mark.parametrize("error", [CommandFailed("command failed: docker buildx bake ..."), TimedOut("git took long")])
def test_a_failure_nobody_recognised_shows_no_command(error: JobError) -> None:
    found = build_reasons.explained(error, "version")
    assert str(found) == str(error)  # the log keeps it
    assert "docker" not in str(found.hint) and "git " not in str(found.hint)
    assert "still has the version from before" in str(found.hint) and "\n" not in str(found.hint)


def test_nothing_is_said_about_an_app_of_another_project() -> None:
    url = "https://git.example.com/secret/shop"
    raw = build_reasons.info(MISSING | {build_reasons.URLS: url}, build_reasons.reason("disk"))
    own = build_reasons.explained(JobError("x", info=raw), "version", lambda one: False)
    assert "shop (develop)" in str(own.hint) and url not in f"{own.hint}{own.info}" and "apart" not in (own.info or {})
    other = build_reasons.explained(JobError("x", info=raw), "version", lambda one: one == url)
    said = f"{other.hint}{other.info}"
    assert not any(word in said for word in ("shop", "fancy", "secret", "git.example.com"))
    assert "belongs to another project" in said and "disk has no room" in said and (other.info or {})["apart"]


def test_a_refusal_without_a_code_keeps_its_own_words() -> None:
    found = build_reasons.explained(JobError("an instance can have 9 apps", hint="Choose fewer."), "nothing")
    assert found.hint == "An instance can have 9 apps. No instance was created. Choose fewer."
    assert found.info is None


def test_what_the_api_answers_and_to_whom() -> None:
    info = {"kept": "version", "reasons": [{**MISSING, "secret": "x"}, {"code": "invented"}]}
    failure = {"reason": "r", "details": ["a line of the log"], "lines": ["b"], "build": info}
    shown = failure_resource(failure)
    assert shown is not None and shown["build"] == {"kept": "version", "reasons": [MISSING]}
    # what was missing is told to everyone who sees the failure; the log is not
    hidden = failure_without_log(shown)
    assert hidden["build"] == shown["build"] and (hidden["details"], hidden["lines"]) == ([], [])
    assert "build" not in (failure_resource({"reason": "r"}) or {})
    assert "build" not in (failure_resource({"reason": "r", "build": {"reasons": [{"code": "invented"}]}}) or {})


def test_the_web_app_has_the_same_sentences_in_both_languages() -> None:
    source = (Path(__file__).resolve().parents[1] / "web/src/i18n/build-reasons.ts").read_text(encoding="utf-8")
    english, arabic = source.split("const ar: typeof en")
    for code, texts in build_reasons.TEXT.items():
        assert f"{code}: {{" in english and f"{code}: {{" in arabic, code
        block = arabic.split(f"{code}: {{")[1].split("},")[0]
        for text in texts:
            assert f'"{text}"' in english, (code, text)
            assert set(re.findall(r"\{\w+\}", text)) <= set(re.findall(r"\{\w+\}", block)), code
    for text in (*build_reasons.KEPT.values(), build_reasons.AGAIN):
        assert f'"{text}"' in english, text


def test_no_sentence_names_a_tool() -> None:
    source = (Path(__file__).resolve().parents[1] / "web/src/i18n/build-reasons.ts").read_text(encoding="utf-8")
    words = " ".join(re.findall(r'"([^"]*)"', source))
    words += " ".join(text for texts in build_reasons.TEXT.values() for text in texts)
    assert not re.search(r"\b(docker|github|git|bench|uv|pip|yarn|npm|image|container)\b", words, re.I)
