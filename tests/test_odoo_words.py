"""How much of the generic code still speaks of Odoo (docs/FRAMEWORKS.md, section 12).

Every module of src/sudoo/ is generic except the packages of the frameworks (frameworks/<id>/) and the modules the Odoo
framework's manifest names (`code`). tests/odoo_words.json records how often each generic module uses one of Odoo's words. The numbers only
go down:

    more than recorded    the test fails. Put what is Odoo's behind the framework, or into one of its modules; in a
                          sentence, say "the application" or "the instance". When a generic module really has to
                          mention Odoo, raise its number in the file by hand, so that a reviewer sees it.
    fewer than recorded   the test fails until the lower number is recorded, so nobody uses the room up again:

        UPDATE_ODOO_WORDS=1 uv run pytest tests/test_odoo_words.py

    which lowers numbers and removes modules, and never raises or adds one.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from sudoo import frameworks

SOURCE = Path(__file__).resolve().parent.parent / "src"
RECORD = Path(__file__).with_name("odoo_words.json")
WORDS = re.compile(
    r"odoo|filestore|web_enterprise|__manifest__"
    r"|\b(?:ir|res)_(?:attachment|config_parameter|cron|mail_server|model_data|module_module|users|partner|company)\b",
    re.IGNORECASE,
)


PACKAGES = tuple(f"sudoo.frameworks.{path.parent.name}" for path in SOURCE.glob("sudoo/frameworks/*/*.py"))


def _generic(module: str) -> bool:
    own = (*PACKAGES, *frameworks.named("odoo").manifest.code)
    return not any(module == name or module.startswith(f"{name}.") for name in own)


def counted() -> dict[str, int]:
    """{generic module's path: how many of Odoo's words it has}, without those that have none."""
    found = {}
    for path in sorted((SOURCE / "sudoo").rglob("*.py")):
        relative = path.relative_to(SOURCE)
        module = ".".join(relative.with_suffix("").parts).removesuffix(".__init__")
        count = len(WORDS.findall(path.read_text(encoding="utf-8"))) if _generic(module) else 0
        if count:
            found[relative.as_posix()] = count
    return found


def lowered(recorded: dict[str, int], now: dict[str, int]) -> dict[str, int]:
    """The record after an update: each number at most what it was, modules without words gone."""
    return {path: min(allowed, now[path]) for path, allowed in sorted(recorded.items()) if path in now}


def test_the_generic_code_does_not_speak_more_of_odoo() -> None:
    recorded, now = json.loads(RECORD.read_text()), counted()
    if os.environ.get("UPDATE_ODOO_WORDS"):
        recorded = lowered(recorded, now)
        RECORD.write_text(json.dumps(recorded, indent=2) + "\n")
    more = [f"{path}: {count}, recorded {recorded.get(path, 0)}"
            for path, count in now.items() if count > recorded.get(path, 0)]  # fmt: skip
    assert not more, "Odoo's words were added to generic code (see this test's description):\n" + "\n".join(more)
    fewer = [f"{path}: {now.get(path, 0)}, recorded {allowed}"
             for path, allowed in recorded.items() if now.get(path, 0) < allowed]  # fmt: skip
    assert not fewer, "Fewer of Odoo's words, well done: record it with UPDATE_ODOO_WORDS=1\n" + "\n".join(fewer)


def test_an_update_never_raises_a_number() -> None:
    assert lowered({"a.py": 5, "b.py": 3, "gone.py": 2}, {"a.py": 4, "b.py": 9, "new.py": 1}) == {"a.py": 4, "b.py": 3}


def test_the_packages_of_frameworks_are_not_generic() -> None:
    assert "sudoo.frameworks.odoo" in PACKAGES and not _generic("sudoo.frameworks.odoo")
    assert _generic("sudoo.frameworks") and _generic("sudoo.frameworks.base") and not _generic("sudoo.instances.odoo")


def test_the_words() -> None:
    assert len(WORDS.findall("Odoo runs odoo_port with the filestore and res_users")) == 4
    assert WORDS.findall("Sudoo.sh, sudoo_plugin_sdk, their_cron and address_users") == []
