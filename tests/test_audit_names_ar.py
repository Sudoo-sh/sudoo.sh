"""The names of the actions in the audit log are English in the server; the panel shows its own Arabic for each one
(web/src/lib/audit-names.ts). This test reads the server's source for every name given to audit.record, through the
functions that pass it on, and compares them with the list the web tests check (web/src/i18n/audit-actions.json; a value
in a name is {}). A name added in the server and not in the list fails here; one that the server no longer writes fails
too. The web test (web/src/lib/audit-names.test.ts) then fails for any name in the list that has no Arabic. To refresh
the list: `uv run python -m tests.test_audit_names_ar`."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from tests.server_texts import SOURCE, given_to, let_go

from sudoo.upgrades.rehearsal import VERDICT_TEXT
from sudoo.web.signin import FIRST_FACTOR_EVENTS
from sudoo.web.v1.instances import ACTIONS

source = pytest.fixture(scope="module", autouse=True, name="source")(let_go)
LIST = Path(__file__).resolve().parent.parent / "web" / "src" / "i18n" / "audit-actions.json"

# Names with a value that is one of a few words and not a name: each of them, with a text its file must still hold.
EXPANDED = {
    "order {}": ("sales/orders.py", ['"approved" if action == "approve" else "returned"'], ["approved", "returned"]),
    "demo {}": (
        "sales/demos.py",
        ['action = "rescheduled" if found.get("status") == "scheduled" else "scheduled"', "demo {status}"],
        ["scheduled", "rescheduled", "done", "cancelled"],
    ),
    "suggestion {}": (
        "sales/suggestions.py",
        ['STATUSES = ("new", "planned", "done", "declined")'],
        ["new", "planned", "done", "declined"],
    ),
    "project move {}": (
        "projects/move.py",
        ['"needs_attention" if stuck else "rolled_back"'],
        ["needs attention", "rolled back"],
    ),
    "project {} changed": ("projects/images.py", ['KINDS = ("icon", "banner")'], ["icon", "banner"]),
    "project {} removed": ("projects/images.py", ['KINDS = ("icon", "banner")'], ["icon", "banner"]),
    "upgrade rehearsal {}": ("upgrades/rehearsal.py", ["VERDICT_TEXT = {"], sorted(VERDICT_TEXT)),
    "odoo.sh move: {}": (
        "web/v1/odoosh_move.py",
        ['action == "skip"', 'action == "recheck"', 'action == "pull"', 'action == "check"'],
        ["skip", "recheck", "pull", "check", "import", "stage"],
    ),
    "branch deleted on GitHub: {}": (
        "projects/automation.py",
        ['action == "archive"', 'action == "delete"', 'action = "keep"'],
        ["archive", "delete", "keep"],
    ),
    # web/v1/instances.py ACTIONS: what is done to an instance, by its name in the API or by its title
    "refused: {} on {}": ("web/v1/instances.py", ['f"{action} on {name}"'], [f"{slug}" for slug in sorted(ACTIONS)]),
    "{} of {} refused (running instances)": ("web/v1/instances.py", ["ACTIONS = {"], sorted(ACTIONS)),
    "{} on {} refused (panel not linked)": ("web/v1/instances.py", ["ACTIONS = {"], sorted(ACTIONS)),
    "{} refused (deploy window closed)": ("web/v1/instances.py", ["ACTIONS = {"], sorted(ACTIONS)),
    "{} (waiting for room on the server)": (
        "web/v1/instances.py",
        ["ACTIONS = {"],
        sorted({title for title, *_ in ACTIONS.values()}),
    ),
}
# A name that is only a value: written by hand, with where it comes from. Another one that turns up fails below.
BY_HAND = {
    "{}": ("web/signin.py", "FIRST_FACTOR_EVENTS.get(first,", sorted(FIRST_FACTOR_EVENTS.values())),
    "{} (must first: {})": ("web/signin.py", "(must first: {", ["signed in (must first: {})"]),
    # web/security.py: a call that was refused, named by its address or by what it does
    "refused: {}": ("web/security.py", 'f"refused: {what}"', ["refused: /api/v1/{}"]),
}


def only_values(name: str) -> bool:
    """Whether a name says nothing itself: "{}", "refused: {}", "{} ({})"."""
    return "{}" in name and not re.search(r"[A-Za-z]", name.removeprefix("refused: "))


def collect() -> list[str]:
    found = set(given_to("sudoo.core.audit", "record", "entry_for", parameter="event"))
    for name, (_, _, words) in EXPANDED.items():
        assert name in found, f"{name!r} is no longer written: take it out of EXPANDED"
        found.remove(name)
        found.update(name.replace("{}", word, 1) for word in words)
    for name, (_, _, names) in BY_HAND.items():
        assert name in found, f"{name!r} is no longer written: take it out of BY_HAND"
        found.remove(name)
        found.update(names)
    bare = sorted(name for name in found if only_values(name))
    assert not bare, f"an action's name the source does not say: list what it can be in BY_HAND: {bare}"
    # "refused ()", "backup  for": a part that is only missing in a sentence that is not written
    return sorted(name for name in found if "()" not in name and not name.endswith((" of )", " for")))


def test_the_words_listed_by_hand_are_still_in_the_source() -> None:
    for name, (file, texts, _) in EXPANDED.items():
        for text in texts:
            assert text in (SOURCE / file).read_text(), f"{name!r}: {file} no longer holds {text}"
    for name, (file, text, _) in BY_HAND.items():
        assert text in (SOURCE / file).read_text(), f"{name!r}: {file} no longer holds {text}"


def test_every_action_the_server_writes_is_in_the_list_with_an_arabic_check() -> None:
    found, listed = set(collect()), set(json.loads(LIST.read_text()))
    missing, extra = sorted(found - listed), sorted(listed - found)
    assert not missing, (
        "actions the server writes that web/src/i18n/audit-actions.json lacks (refresh the list, and give them Arabic in "
        f"web/src/lib/audit-names.json): {missing}"
    )
    assert not extra, f"actions in web/src/i18n/audit-actions.json that the server no longer writes: {extra}"


if __name__ == "__main__":
    LIST.write_text(json.dumps(collect(), ensure_ascii=False, indent=2) + "\n")
    print(f"wrote {LIST}")
