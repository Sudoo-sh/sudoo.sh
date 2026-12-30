"""The description of a colour plugin (assets/colours.json in its package, docs/PLUGINS.md section 11).

It is data: a name, at most one colour, and for each theme four numbers from 0 to 1. It never holds CSS, and none of
its text reaches the page's styles: the web app works out every colour itself from these numbers and the accent
(web/src/lib/colours.ts), and keeps text readable whatever they are. `parse` is strict: a field the format does not
know, a number out of its range, a colour that is not #rrggbb or a repeated key is refused, and the message says which.
"""

from __future__ import annotations

import json
from typing import Any

from sudoo.visual_effects.format import (
    EffectRefused,
    _both,
    _colour,
    _constant,
    _format,
    _number,
    _object,
    _one_of,
    _pairs,
    _text,
)

FORMAT = 1
MAX_BYTES = 4 * 1024
PLACES = ("start", "center", "end")
PARTS = ("tint", "glow", "button", "glass")

ColoursRefused = EffectRefused  # the same refusal: the description is not acceptable, and the text says why


def _theme(where: str, value: Any) -> dict[str, Any]:
    return _object(where, value, dict.fromkeys(PARTS, _number(0, 1)), {})


def parse(data: bytes) -> dict[str, Any]:
    """The checked description in `data`; ColoursRefused when any part of it is not right."""
    if len(data) > MAX_BYTES:
        raise ColoursRefused(f"The description is larger than {MAX_BYTES // 1024} KB.")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    except EffectRefused:
        raise
    except (ValueError, RecursionError):
        raise ColoursRefused("The description is not valid JSON.") from None
    return check(value)


def check(value: Any) -> dict[str, Any]:
    """The checked description in a value already read from JSON."""
    if isinstance(value, dict) and "format" in value:
        _format("format", value["format"])  # first: a newer format is said to be newer, not full of mistakes
    return _object(
        "colours",
        value,
        {"format": _format, "name": _both(_text(60), ("en", "ar")), "dark": _theme, "light": _theme},
        {"description": _both(_text(200), ("en", "ar")), "accent": _colour, "place": _one_of(*PLACES)},
    )
