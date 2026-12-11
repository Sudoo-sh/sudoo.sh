"""Layered settings (layered.py): every combination of values and locks on three levels, with and without a strictness
order, and the rule that a lock lets a lower level choose only a value at least as strict."""

from __future__ import annotations

import itertools

import pytest

from sudoo import layered

ORDER = ("off", "any_second_factor", "passkey_only")
CHOICES = (None, *ORDER)


def _rank(value: str) -> int:
    return ORDER.index(value)


def _expected(server: str, project: str | None, branch: str | None, server_lock: bool, project_lock: bool) -> str:
    """The rule written out plainly: walk down, keep a lower value unless it is weaker than a lock above it."""
    value, floor = server, server if server_lock else None
    if project is not None and (floor is None or _rank(project) >= _rank(floor)):
        value = project
    if project_lock and (floor is None or _rank(value) > _rank(floor)):
        floor = value
    if branch is not None and (floor is None or _rank(branch) >= _rank(floor)):
        value = branch
    return value


@pytest.mark.parametrize(
    "server,project,branch,server_lock,project_lock",
    list(itertools.product(ORDER, CHOICES, CHOICES, (False, True), (False, True))),
)
def test_every_combination(
    server: str, project: str | None, branch: str | None, server_lock: bool, project_lock: bool
) -> None:
    found = layered.resolve(
        [("server", server), ("project", project), ("branch", branch)],
        {"server": server_lock, "project": project_lock},
        ORDER,
    )
    assert found.value == _expected(server, project, branch, server_lock, project_lock)
    # the source is the lowest level whose own value applies
    if branch is not None and found.value == branch and "branch" not in found.ignored:
        assert found.source == "branch"
    elif project is not None and "project" not in found.ignored and found.source != "branch":
        assert found.source == "project"
    # what applies is never weaker than a lock above it
    if server_lock:
        assert _rank(found.value) >= _rank(server)
    # an ignored value was weaker than the lock above it
    if "branch" in found.ignored:
        assert branch is not None and (server_lock or project_lock)
        assert not layered.permitted(branch, found.floor, ORDER)


def test_without_locks_the_lowest_value_wins_and_the_higher_is_its_default() -> None:
    levels = [("server", "passkey_only"), ("project", "off"), ("branch", None)]
    found = layered.resolve(levels, {}, ORDER)
    assert (found.value, found.source, found.floor, found.locked_by) == ("off", "project", None, None)
    found = layered.resolve([("server", "passkey_only"), ("project", None), ("branch", None)], {}, ORDER)
    assert (found.value, found.source) == ("passkey_only", "server")
    found = layered.resolve([("server", "off"), ("project", None), ("branch", "")], {}, ORDER)  # "" inherits too
    assert (found.value, found.source) == ("off", "server")


def test_a_server_lock_allows_stricter_values_only() -> None:
    locks = {"server": True}
    stricter = layered.resolve([("server", "any_second_factor"), ("project", "passkey_only")], locks, ORDER)
    assert (stricter.value, stricter.source, stricter.locked_by) == ("passkey_only", "project", "server")
    weaker = layered.resolve([("server", "any_second_factor"), ("project", "off")], locks, ORDER)
    assert (weaker.value, weaker.source, weaker.ignored) == ("any_second_factor", "server", ("project",))
    assert weaker.floor == "any_second_factor" and weaker.locked_by == "server"


def test_a_project_lock_binds_its_branches_to_its_value() -> None:
    levels = [("server", "off"), ("project", "any_second_factor"), ("branch", "off")]
    found = layered.resolve(levels, {"project": True}, ORDER)
    assert (found.value, found.source, found.locked_by, found.floor) == (
        "any_second_factor",
        "project",
        "project",
        "any_second_factor",
    )
    assert found.ignored == ("branch",)
    # a project that inherits and locks binds the branches to what it inherits
    found = layered.resolve([("server", "any_second_factor"), ("project", None), ("branch", "off")], {"project": True},
                            ORDER)  # fmt: skip
    assert (found.value, found.locked_by) == ("any_second_factor", "project")


def test_the_higher_lock_keeps_the_requirement_when_both_ask_the_same() -> None:
    found = layered.resolve([("server", "any_second_factor"), ("project", None)], {"server": True, "project": True},
                            ORDER)  # fmt: skip
    assert found.locked_by == "server"
    found = layered.resolve(
        [("server", "any_second_factor"), ("project", "passkey_only")], {"server": True, "project": True}, ORDER
    )
    assert (found.locked_by, found.floor) == ("project", "passkey_only")


def test_permitted() -> None:
    assert layered.permitted("off", None, ORDER)
    assert layered.permitted("passkey_only", "any_second_factor", ORDER)
    assert layered.permitted("any_second_factor", "any_second_factor", ORDER)
    assert not layered.permitted("off", "any_second_factor", ORDER)
    assert not layered.permitted("unknown", "off", ORDER)
    # without an order a lock allows only its own value
    assert layered.permitted("admin", "admin", None) and not layered.permitted("odoo", "admin", None)


def test_values_without_an_order() -> None:
    found = layered.resolve([("server", "admin"), ("project", "odoo@example.com"), ("branch", None)])
    assert (found.value, found.source) == ("odoo@example.com", "project")
    locked = layered.resolve([("server", "admin"), ("project", "odoo")], {"server": True})
    assert (locked.value, locked.ignored) == ("admin", ("project",))


def test_the_highest_level_needs_a_value() -> None:
    with pytest.raises(ValueError):
        layered.resolve([("server", None)])
    with pytest.raises(ValueError):
        layered.resolve([])
