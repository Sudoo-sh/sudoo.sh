"""Sentences the server writes in English and a page shows as they are have Arabic in web/src/i18n/server-text.ts: why a
shell cannot be opened (webshell/policy.py: plan) and what a maintenance did (maintenance.py). A sentence that is added or
reworded here and not there fails, and so does one that is there and no longer written here."""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = (ROOT / "web/src/i18n/server-text.ts").read_text()
EXACT = set(re.findall(r'^  "([^"]+)":', WEB.split("const EXACT", 1)[1].split("\n};", 1)[0], re.M))
# shown only as the answer to a try to open one, never on the page: root shells and what is checked after the page
NOT_ON_THE_PAGE = {
    "Only the Odoo terminal can run as root.", "Root shells are switched off on this panel.",
    "This instance has no shell as root.", "Only super admins open root shells.",
    "This is not a part of the instance the panel started.",
    "The instance is not running: start it, then open the shell.",
    "This part of the instance was changed to reach the server itself (privileged, host processes or network, or the "
    "engine's control socket): no shell is opened in it. Restore its configuration first.",
}  # fmt: skip


def _texts(path: str) -> set[str]:
    """Every plain text of a server file that is a sentence (docstrings left out)."""
    tree = ast.parse((ROOT / "src/sudoo" / path).read_text())
    return {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)}


def _refusals() -> set[str]:
    tree = ast.parse((ROOT / "src/sudoo/webshell/policy.py").read_text())
    calls = [
        node for node in ast.walk(tree) if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Refused"
    ]
    return {call.args[2].value for call in calls if isinstance(call.args[2], ast.Constant)}


def test_a_refusal_with_a_name_in_it_is_known_to_the_page() -> None:
    """Texts with a name in them have a pattern there (web/src/lib/server-text.test.ts reads them), or never reach it."""
    tree = ast.parse((ROOT / "src/sudoo/webshell/policy.py").read_text())
    calls = [
        node for node in ast.walk(tree) if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Refused"
    ]
    named = {call.args[1].value for call in calls if isinstance(call.args[2], ast.JoinedStr)}
    # the page leaves "permission" out, and asks for the confirmation itself
    assert named == {"permission", "production-psql", "confirm-production"}
    assert "Your role does not open (?:psql|the database) in production instances" in WEB


def _maintenance() -> set[str]:
    """The details given to _finish, and the names of the steps."""
    found: set[str] = set()
    for node in ast.walk(ast.parse((ROOT / "src/sudoo/maintenance.py").read_text())):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_finish":
            found |= {node.args[2].value} if isinstance(node.args[2], ast.Constant) else set()
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", "") == "_step"
            and isinstance(node.args[1], ast.Dict)
        ):
            pairs = zip(node.args[1].keys, node.args[1].values, strict=True)
            found |= {v.value for k, v in pairs
                      if isinstance(k, ast.Constant) and k.value == "name" and isinstance(v, ast.Constant)}  # fmt: skip
        if isinstance(node, ast.FunctionDef) and node.name == "hold":
            found |= {r.value.value for r in ast.walk(node)
                      if isinstance(r, ast.Return) and isinstance(r.value, ast.Constant) and r.value.value}  # fmt: skip
    return found


def test_every_sentence_has_its_arabic() -> None:
    assert _refusals() - NOT_ON_THE_PAGE - EXACT == set()
    assert _maintenance() - EXACT == set()


def test_no_arabic_is_kept_for_a_sentence_the_server_no_longer_writes() -> None:
    written = _texts("webshell/policy.py") | _texts("maintenance.py")
    assert {text for text in EXACT if text not in written and text.removesuffix(".") not in written} == set()
