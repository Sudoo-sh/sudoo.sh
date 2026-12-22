"""clean() (core/failure.py) shortens the paths of a log line as before, and looks at each path once, however long it
is: a long line of slashes costs no more per character than a short one."""

from __future__ import annotations

import random
import re

import pytest

from sudoo.core import failure

# what each path rule replaces, written as one plain search (tried again at every slash)
PLAIN = [
    (re.compile(r"(?:/[^\s'\":]*?/instances/[A-Za-z0-9_-]+/addons/|/mnt/extra-addons/|/mnt/repository/)"), ""),
    (re.compile(r"/usr/lib/python3[^\s'\":]*/(?:site|dist)-packages/(?=odoo/)"), ""),
    (re.compile(r"/[^\s'\":]*?/enterprise[^/\s'\":]*/"), "enterprise/"),
]
PIECES = ["/", "/", "a", " ", "'", ":", "/opt", "/srv/x", "/instances/", "/instances/shop", "/addons/", "/addons",
          "/mnt/extra-addons/", "/mnt", "/repository/", "/usr/lib/python3", "/dist-packages/", "/site-packages/",
          "odoo/", "/odoo/", "/enterprise", "-19.0", "sale/models.py"]  # fmt: skip


@pytest.mark.parametrize(
    ("line", "shown"),
    [
        ('File "/srv/sudoo/instances/shop/addons/sale_x/models/a.py", line 3', 'File "sale_x/models/a.py", line 3'),
        ("/mnt/extra-addons/sale_x/a.py and /mnt/repository/b.py", "sale_x/a.py and b.py"),
        ("/usr/lib/python3/dist-packages/odoo/tools/convert.py", "odoo/tools/convert.py"),
        ("/srv/sudoo/enterprise-19.0/account/views.xml", "enterprise/account/views.xml"),
        ("cannot open /etc/odoo/odoo.conf", "cannot open <server path>"),
    ],
)
def test_paths_are_shortened(line: str, shown: str) -> None:
    assert failure.clean(line) == shown


def test_the_rules_replace_what_a_plain_search_replaces() -> None:
    pick = random.Random(7)
    for _ in range(20_000):
        line = expected = "".join(pick.choices(PIECES, k=pick.randint(1, 14)))
        for pattern, put in PLAIN:
            expected = pattern.sub(put, expected)
        assert failure.shorten_paths(line) == expected, line


@pytest.mark.parametrize("piece", ["/", "a/", "/usr/lib/python3", "/instances/", "/enterprise-"])
def test_a_long_path_is_tried_once_by_each_rule(piece: str, monkeypatch: pytest.MonkeyPatch) -> None:
    tries: list[int] = []

    class Counted:
        def __init__(self, pattern: re.Pattern[str]) -> None:
            self.pattern = pattern

        def match(self, text: str, start: int) -> re.Match[str] | None:
            tries.append(start)
            return self.pattern.match(text, start)

    counted = [(first, Counted(pattern), put) for first, pattern, put in failure._PATHS]
    monkeypatch.setattr(failure, "_PATHS", counted)
    line = piece * (20_000 // len(piece))
    assert failure.shorten_paths(line) == line
    assert len(tries) <= len(counted)
    assert len(failure.clean(line)) <= failure.MAX_LINE
