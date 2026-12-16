"""Characters a typed name must not carry: control and format characters (Unicode categories Cc and Cf) and the line
and paragraph separators. They are invisible, or they turn the text around (U+202E RIGHT-TO-LEFT OVERRIDE, the
direction marks and isolates, U+061C ARABIC LETTER MARK), so a name could read differently from what it is. Arabic
letters, accents and every other visible character stay allowed. The web app's lib/naming.ts does the same."""

from __future__ import annotations

import unicodedata

HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})


def is_hidden(character: str) -> bool:
    return unicodedata.category(character) in HIDDEN_CATEGORIES


def has_hidden(text: str) -> bool:
    """Whether `text` contains a character that is invisible or changes the direction of the text."""
    return any(is_hidden(character) for character in text)


def without_hidden(text: str) -> str:
    """`text` without those characters (names that come from elsewhere than a checked field)."""
    return "".join(character for character in text if not is_hidden(character))
