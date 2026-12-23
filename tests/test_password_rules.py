"""The web app ticks the password rules while a person types; it must not tick what the server refuses.

web/src/lib/password-rules.json holds the limits and lists the page uses, password-rules.examples.json passwords with
the rule each one breaks. The page's own test checks the same examples (web/src/lib/password.test.ts), so when a test
here fails because a rule changed, change the files with it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from sudoo import accounts

LIB = Path(__file__).parents[1] / "web" / "src" / "lib"
RULES: dict[str, Any] = json.loads((LIB / "password-rules.json").read_text(encoding="utf-8"))
EXAMPLES: list[dict[str, Any]] = json.loads((LIB / "password-rules.examples.json").read_text(encoding="utf-8"))
WORDS = {  # the part of the server's sentence that tells which rule it is
    "at least 12 characters": "length",
    "at most 128 characters": "length",
    "control characters": "control",
    "your name, user name": "personal",
    "common word": "common",
    "sequence such as": "sequence",
    "four times in a row": "repeat",
    "different characters": "different",
}


def broken(password: str, username: str = "bob", email: str = "", names: tuple[str, ...] = ()) -> str | None:
    sentence = accounts.password_problem(password, username, email, names)
    return sentence and next(rule for words, rule in WORDS.items() if words in sentence)


def test_the_page_has_the_limits_and_lists_of_the_server() -> None:
    limits = (accounts.MIN_PASSWORD_LENGTH, accounts.MAX_PASSWORD_LENGTH)
    assert (RULES["min_length"], RULES["max_length"]) == limits
    assert set(RULES["common_words"]) == accounts.COMMON_PASSWORDS
    assert RULES["sequences"] == list(accounts.SEQUENCES)


def test_the_other_numbers_are_the_servers() -> None:
    different, least = "aeiouyáéíóúý", RULES["min_different"]
    assert broken((different[:least] * 3)[:15]) is None
    assert broken((different[: least - 1] * 3)[:15]) == "different"
    run, part, known = RULES["max_repeat"], RULES["sequence_length"], RULES["personal_min_length"]
    assert broken("green river " + "z" * run) is None
    assert broken("green river " + "z" * (run + 1)) == "repeat"
    assert broken("green river " + "0123456789"[: part - 1]) is None
    assert broken("green river " + "0123456789"[:part]) == "sequence"
    assert broken("green river stone", names=("riverside"[: known - 1],)) is None
    assert broken("green river stone", names=("riverside"[:known],)) == "personal"


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: ascii(e["password"])[:40])
def test_each_example_is_answered_as_the_file_says(example: dict[str, Any]) -> None:
    names = tuple(example["names"])
    assert broken(example["password"], example["username"], example["email"], names) == example["problem"]


def test_every_rule_has_an_example() -> None:
    assert {e["problem"] for e in EXAMPLES} == {None, *WORDS.values()}


@pytest.mark.parametrize(
    ("email", "username"),
    [("jane.doe@example.com", "jane.doe"), ("Jane+Shop@example.com", "janeshop"), ("9lives@example.com", "user-9lives"),
     ("_jo@example.com", "jox"), ("+@example.com", "user"), ("a" * 40 + "@example.com", "a" * 28)],
)  # fmt: skip
def test_user_names_the_page_expects(email: str, username: str) -> None:
    """The same pairs as in web/src/lib/password.test.ts: the page knows the user name before the account exists."""
    assert accounts.username_for(email) == username
