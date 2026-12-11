"""Layered settings: one value set on several levels (the server, a project, a branch), the lower level winning unless
a higher level locked it. Any setting with this shape uses resolve(); docs/ARCHITECTURE.md describes the pattern.

    levels   from the highest to the lowest, each (name, value): ("server", "any_second_factor"), ("project", None),
             ("branch", "passkey_only"). None or "" means "inherit": the level above decides. The first level
             (the server) always has a value.
    locks    the levels that locked their value for the levels below them: {"server": True}. A lock with an
             `order` lets a lower level choose a value only when it is at least as strict as the locked one (a
             stricter value is allowed, a weaker one is not); without an `order` a lower level cannot change it at all.
    order    the possible values from the weakest to the strictest: ("off", "any_second_factor", "passkey_only").
             None for a value that has no strictness (a user name).

The answer (Resolved) says what applies, which level it comes from, and the bound a level below the last one would
meet (`floor`: the weakest value it may choose; `locked_by`: the level whose lock sets it). A lower value that a lock
does not allow is never applied: it is listed in `ignored`, and permitted() refuses it when it is written. Without any
lock the higher level's value is simply the lower level's default."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

Levels = Sequence[tuple[str, str | None]]


@dataclass(frozen=True, slots=True)
class Resolved:
    """What applies (`value`) and where it comes from (`source`, a level name). `floor` and `locked_by`: the bound the
    next level down would meet (None: free). `ignored`: levels whose own value a lock above them did not allow."""

    value: str
    source: str
    floor: str | None = None
    locked_by: str | None = None
    ignored: tuple[str, ...] = field(default_factory=tuple)


def _set(value: str | None) -> bool:
    return value is not None and value != ""


def permitted(value: str, floor: str | None, order: Sequence[str] | None) -> bool:
    """Whether a level bounded by `floor` may choose `value`: any value without a bound; with a strictness order, a
    value at least as strict as the floor; without one, only the locked value itself."""
    if floor is None:
        return True
    if order is None:
        return value == floor
    if value not in order or floor not in order:
        return False
    return order.index(value) >= order.index(floor)


def resolve(levels: Levels, locks: Mapping[str, bool] | None = None, order: Sequence[str] | None = None) -> Resolved:
    """The value that applies after walking `levels` from the highest to the lowest (see the module's text)."""
    if not levels or not _set(levels[0][1]):
        raise ValueError("The highest level needs a value.")
    locks = locks or {}
    value, source = str(levels[0][1]), levels[0][0]
    floor: str | None = None
    locked_by: str | None = None
    ignored: list[str] = []
    for index, (name, own) in enumerate(levels):
        if index and _set(own):
            if permitted(str(own), floor, order):
                value, source = str(own), name
            else:
                ignored.append(name)
        # a lock binds the levels below to the value that applies here (the level's own, or what it inherits); when a
        # higher lock already asks for the same value, that higher level stays the one that requires it
        if locks.get(name) and (floor is None or (value != floor and permitted(value, floor, order))):
            floor, locked_by = value, name
    return Resolved(value, source, floor, locked_by, tuple(ignored))
