"""Which updates are code only (repos/change_kind.py): the new code can run on the database as it is, without
`odoo -u`, so a seamless update can switch to it while the old code keeps serving."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from sudoo.repos import change_kind

MODEL = """
from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    note_extra = fields.Char("Extra note")

    def action_hello(self):
        return {"hello": 1}
"""


def _module(root: Path, name: str = "shop", files: dict[str, str] | None = None) -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "__manifest__.py").write_text("{'name': 'Shop'}\n")
    for relative, text in (files or {}).items():
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_text(text)
    return folder


def _verdict(old: Path, new: Path, changed: list[str], **options: object) -> change_kind.Verdict:
    return change_kind.classify(old, new, changed, **options)  # type: ignore[arg-type]


# ---------------------------------------------------------------- schema signature


def test_a_method_change_keeps_the_signature() -> None:
    changed = MODEL.replace('return {"hello": 1}', 'return {"hello": 2, "more": True}')
    assert change_kind.schema_signature(MODEL) == change_kind.schema_signature(changed)


def test_a_new_stored_field_changes_the_signature() -> None:
    changed = MODEL.replace("    def action_hello", "    other = fields.Integer()\n\n    def action_hello")
    assert change_kind.schema_signature(MODEL) != change_kind.schema_signature(changed)


@pytest.mark.parametrize(
    "addition",
    [
        '    _name = "shop.thing"\n',
        '    _inherits = {"res.partner": "partner_id"}\n',
        '    _table = "shop_things"\n',
        "    _auto = False\n",
        '    _sql_constraints = [("u", "unique(name)", "Once")]\n',
        '    _name_uniq = models.Constraint("unique(name)", "Once")\n',
        '    _name_index = models.Index("(name)")\n',
        "    def init(self):\n        self.env.cr.execute('create index x on y (z)')\n",
        "    def _auto_init(self):\n        return super()._auto_init()\n",
    ],
)
def test_what_shapes_the_database_changes_the_signature(addition: str) -> None:
    changed = MODEL.replace("    def action_hello", addition + "\n    def action_hello")
    assert change_kind.schema_signature(MODEL) != change_kind.schema_signature(changed)


def test_a_new_model_class_changes_the_signature() -> None:
    added = MODEL + '\n\nclass Thing(models.Model):\n    _name = "shop.thing"\n    name = fields.Char()\n'
    assert change_kind.schema_signature(MODEL) != change_kind.schema_signature(added)


def test_a_helper_without_models_has_an_empty_signature() -> None:
    assert change_kind.schema_signature("def helper(x):\n    return x * 2\n") == ()


def test_python_that_does_not_parse_has_no_signature() -> None:
    assert change_kind.schema_signature("def broken(:\n") is None


# ---------------------------------------------------------------- files


def test_code_only_python_change(tmp_path: Path) -> None:
    _module(tmp_path / "old", files={"models/sale.py": MODEL})
    _module(tmp_path / "new", files={"models/sale.py": MODEL.replace("1}", "3}")})
    found = _verdict(tmp_path / "old", tmp_path / "new", ["shop/models/sale.py"])
    assert found.code_only and found.reasons == ()


@pytest.mark.parametrize(
    "relative",
    [
        "static/src/js/widget.js",
        "static/src/xml/templates.xml",
        "static/description/icon.png",
        "tests/test_shop.py",
        "i18n/fr.po",
        "i18n_extra/fr.po",
        "README.md",
        "doc/index.rst",
        "docs/guide.rst",
    ],
)
def test_files_that_never_need_an_upgrade(tmp_path: Path, relative: str) -> None:
    _module(tmp_path / "old")
    _module(tmp_path / "new", files={relative: "x"})
    assert _verdict(tmp_path / "old", tmp_path / "new", [f"shop/{relative}"]).code_only


@pytest.mark.parametrize(
    "relative",
    [
        "__manifest__.py",
        "views/sale_views.xml",
        "data/cron.xml",
        "security/ir.model.access.csv",
        "security/rules.xml",
        "migrations/18.0.1.1/post-migrate.py",
        "upgrades/18.0.1.1/pre-migrate.py",
        "report/template.xml",
        "data/products.csv",
    ],
)
def test_files_that_need_an_upgrade(tmp_path: Path, relative: str) -> None:
    _module(tmp_path / "old")
    _module(tmp_path / "new", files={relative: "x"})
    found = _verdict(tmp_path / "old", tmp_path / "new", [f"shop/{relative}"])
    assert not found.code_only
    assert found.reasons and "shop" in found.reasons[0]


def test_a_new_stored_field_needs_an_upgrade(tmp_path: Path) -> None:
    _module(tmp_path / "old", files={"models/sale.py": MODEL})
    _module(
        tmp_path / "new", files={"models/sale.py": MODEL.replace("    def", "    more = fields.Float()\n\n    def")}
    )
    found = _verdict(tmp_path / "old", tmp_path / "new", ["shop/models/sale.py"])
    assert not found.code_only
    assert "models/sale.py" in found.reasons[0]


def test_a_new_python_file_with_a_model_needs_an_upgrade(tmp_path: Path) -> None:
    _module(tmp_path / "old")
    _module(tmp_path / "new", files={"models/sale.py": MODEL})
    assert not _verdict(tmp_path / "old", tmp_path / "new", ["shop/models/sale.py"]).code_only


def test_a_new_python_helper_is_code_only(tmp_path: Path) -> None:
    _module(tmp_path / "old")
    _module(tmp_path / "new", files={"tools.py": "def helper():\n    return 1\n"})
    assert _verdict(tmp_path / "old", tmp_path / "new", ["shop/tools.py"]).code_only


def test_a_removed_python_file_with_a_model_needs_an_upgrade(tmp_path: Path) -> None:
    _module(tmp_path / "old", files={"models/sale.py": MODEL})
    _module(tmp_path / "new")
    assert not _verdict(tmp_path / "old", tmp_path / "new", ["shop/models/sale.py"]).code_only


def test_python_that_does_not_parse_needs_an_upgrade(tmp_path: Path) -> None:
    _module(tmp_path / "old", files={"models/sale.py": MODEL})
    _module(tmp_path / "new", files={"models/sale.py": "class Broken(:\n"})
    assert not _verdict(tmp_path / "old", tmp_path / "new", ["shop/models/sale.py"]).code_only


def test_unknown_files_in_a_module_need_an_upgrade_when_safe(tmp_path: Path) -> None:
    _module(tmp_path / "old")
    _module(tmp_path / "new", files={"wizard/thing.json": "{}"})
    assert not _verdict(tmp_path / "old", tmp_path / "new", ["shop/wizard/thing.json"]).code_only


def test_strict_detection_counts_every_python_change(tmp_path: Path) -> None:
    _module(tmp_path / "old", files={"models/sale.py": MODEL})
    _module(tmp_path / "new", files={"models/sale.py": MODEL.replace("1}", "3}")})
    found = _verdict(tmp_path / "old", tmp_path / "new", ["shop/models/sale.py"], detection="strict")
    assert not found.code_only


def test_files_outside_every_module_never_need_an_upgrade(tmp_path: Path) -> None:
    (tmp_path / "old").mkdir()
    (tmp_path / "new").mkdir()
    (tmp_path / "new" / "requirements.txt").write_text("x")
    assert _verdict(tmp_path / "old", tmp_path / "new", ["requirements.txt", ".github/workflows/ci.yml"]).code_only


def test_a_removed_module_needs_an_upgrade(tmp_path: Path) -> None:
    _module(tmp_path / "old", files={"models/sale.py": MODEL})
    (tmp_path / "new").mkdir()
    found = _verdict(tmp_path / "old", tmp_path / "new", ["shop/__manifest__.py", "shop/models/sale.py"])
    assert not found.code_only


def test_without_auto_upgrade_every_update_is_code_only(tmp_path: Path) -> None:
    _module(tmp_path / "old")
    _module(tmp_path / "new", files={"views/v.xml": "<odoo/>"})
    assert _verdict(tmp_path / "old", tmp_path / "new", ["shop/views/v.xml"], upgrade=False).code_only


def test_reasons_are_limited(tmp_path: Path) -> None:
    _module(tmp_path / "old")
    files = {f"views/v{i}.xml": "<odoo/>" for i in range(30)}
    _module(tmp_path / "new", files=files)
    found = _verdict(tmp_path / "old", tmp_path / "new", [f"shop/{name}" for name in files])
    assert len(found.reasons) <= change_kind.MAX_REASONS


# ---------------------------------------------------------------- changed files from git


def _git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()  # fmt: skip


def test_changed_files_between_two_commits(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _module(repo, files={"models/sale.py": MODEL})
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "one")
    before = _git(repo, "rev-parse", "HEAD")
    (repo / "shop" / "static").mkdir()
    (repo / "shop" / "static" / "a.js").write_text("x")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "two")
    after = _git(repo, "rev-parse", "HEAD")
    files, problems = change_kind.changed_files(repo, {".": before}, {".": after})
    assert files == ["shop/static/a.js"] and problems == []


def test_a_submodule_whose_changes_cannot_be_read_is_a_problem(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    files, problems = change_kind.changed_files(
        repo, {".": "a" * 40, "sub": "b" * 40}, {".": "a" * 40, "sub": "c" * 40}
    )
    assert files == []
    assert problems and "sub" in problems[0]


# ---------------------------------------------------------------- which files are read


def test_a_link_in_the_code_is_not_read_and_needs_an_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = tmp_path / "outside.py"
    outside.write_text(MODEL)
    old, new = tmp_path / "old", tmp_path / "new"
    _module(old, files={"models/sale.py": MODEL, "lib/tool.py": "A = 1\n"})
    _module(new, files={"models/sale.py": MODEL})
    (new / "shop/models/sale.py").unlink()
    (new / "shop/models/sale.py").symlink_to(outside)  # the same text, behind a link
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/tool.py").write_text("A = 2\n")
    (new / "shop/lib").symlink_to(tmp_path / "lib")  # a folder that is a link
    parsed: list[str] = []
    real = change_kind.schema_signature
    monkeypatch.setattr(change_kind, "schema_signature", lambda text: parsed.append(text) or real(text))
    for changed in ("shop/models/sale.py", "shop/lib/tool.py"):
        verdict = _verdict(old, new, [changed])
        assert not verdict.code_only and "does not read" in verdict.reasons[0]
    assert not parsed


def test_a_very_large_python_file_is_not_read(tmp_path: Path) -> None:
    from sudoo.config import live

    old, new = tmp_path / "old", tmp_path / "new"
    _module(old, files={"models/data.py": "A = 1\n"})
    _module(new, files={"models/data.py": "A = 1\n" + "# filler\n" * 10_000})
    assert _verdict(old, new, ["shop/models/data.py"]).code_only
    live.change({"code_check_max_file_kb": 64})
    try:
        assert not _verdict(old, new, ["shop/models/data.py"]).code_only
        assert _verdict(old, new, ["shop/static/data.py"]).code_only  # static files never count
    finally:
        live.change({"code_check_max_file_kb": None})
