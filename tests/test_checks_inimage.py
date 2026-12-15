"""The checks that run inside the checks image without any tool (checks/inimage.py): Odoo module checks and debug
leftovers. Each against a small repository written in a temporary folder: a passing case and a failing one."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sudoo.checks import inimage

GOOD_MANIFEST = """{
    "name": "Sale custom",
    "version": "19.0.1.0.0",
    "license": "LGPL-3",
    "depends": ["sale", "stock_custom"],
    "data": ["views/sale.xml", "security/ir.model.access.csv"],
    "demo": ["demo/demo.xml"],
}
"""
GOOD_PO = """# Translation
msgid ""
msgstr ""
"Content-Type: text/plain; charset=UTF-8\\n"

#. module: sale_custom
msgid "Order"
msgstr "Commande"

msgctxt "menu"
msgid "One"
msgid_plural "Many"
msgstr[0] "Un"
msgstr[1] "Plusieurs"
"""


def _module(root: Path, name: str, manifest: str, files: dict[str, str] | None = None) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "__manifest__.py").write_text(manifest)
    (folder / "__init__.py").write_text("")
    for path, text in (files or {}).items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text)
    return folder


def _good(root: Path) -> None:
    _module(
        root,
        "sale_custom",
        GOOD_MANIFEST,
        {
            "views/sale.xml": "<odoo><record id='a' model='ir.ui.view'/></odoo>",
            "security/ir.model.access.csv": "id,name\n",
            "demo/demo.xml": "<odoo/>",
            "i18n/fr.po": GOOD_PO,
            "i18n/sale_custom.pot": GOOD_PO,
            "models/sale.py": "from odoo import models\n\n\nclass Sale(models.Model):\n    _inherit = 'sale.order'\n",
        },
    )
    _module(
        root,
        "stock_custom",
        GOOD_MANIFEST.replace('"sale", "stock_custom"', '"stock"').replace('"data"', '"x"').replace('"demo"', '"y"'),
    )


def test_a_clean_repository_has_no_module_findings(tmp_path: Path) -> None:
    _good(tmp_path)
    assert inimage.module_findings(tmp_path, "19.0", {"sale", "stock", "base"}) == []
    assert inimage.module_findings(tmp_path, "19.0", None) == []  # no list of Odoo's modules: depends not checked


def test_each_module_problem_is_reported(tmp_path: Path) -> None:
    _module(
        tmp_path,
        "bad_one",
        '{"name": "Bad", "version": "18.0.1.0.0", "depends": ["sale", "nowhere"], "data": ["views/missing.xml"],'
        ' "demo": ["../outside.xml"]}',
        {
            "views/broken.xml": "<odoo><record></odoo>",
            "i18n/fr.po": 'msgid "a"\nmsgstr "b\n',
            "i18n/de.po": "garbage\n",
        },
    )
    _module(tmp_path, "not_python", "{'name': open('x')}")
    _module(tmp_path, "not_a_dict", "['name']")
    _module(tmp_path, "no_version", '{"name": "N", "license": "OPL-1"}')
    found = inimage.module_findings(tmp_path, "19.0", {"sale", "base"})
    text = "\n".join(found)
    assert "bad_one/__manifest__.py: the version 18.0.1.0.0 does not start with 19.0." in found
    assert "bad_one/__manifest__.py: no license is set." in found
    assert "bad_one/__manifest__.py: the data file views/missing.xml does not exist." in found
    assert "bad_one/__manifest__.py: the demo file ../outside.xml is outside the module." in found
    assert "bad_one/__manifest__.py: the dependency nowhere is neither in the repository nor in Odoo." in found
    assert "bad_one/views/broken.xml: the XML is not well-formed" in text
    assert "bad_one/i18n/fr.po:2: a quoted text is not closed." in found
    assert "bad_one/i18n/de.po:1: this line is not part of a translation file." in found
    assert "not_python/__manifest__.py: the manifest is not a Python dictionary of plain values." in found
    assert "not_a_dict/__manifest__.py: the manifest is not a Python dictionary of plain values." in found
    assert "no_version/__manifest__.py: no version is set." in found
    assert not any(line.startswith("no_version") and "license" in line for line in found)


def test_version_matches_the_series_with_its_dot(tmp_path: Path) -> None:
    _module(tmp_path, "m", '{"name": "M", "license": "LGPL-3", "version": "19.01.0"}')
    assert inimage.module_findings(tmp_path, "19.0", None) == ["m/__manifest__.py: the version 19.01.0 does not "
                                                               "start with 19.0."]  # fmt: skip
    (tmp_path / "m" / "__manifest__.py").write_text('{"name": "M", "license": "LGPL-3", "version": "19.0"}')
    assert inimage.module_findings(tmp_path, "19.0", None) == []  # the series alone is fine


def test_modules_are_found_in_subfolders_and_old_manifests_but_not_in_hidden_folders(tmp_path: Path) -> None:
    _module(tmp_path / "addons", "deep", '{"name": "D", "version": "1.0"}')
    _module(tmp_path / ".git", "hidden", '{"name": "D", "version": "1.0"}')
    old = tmp_path / "older"
    old.mkdir()
    (old / "__openerp__.py").write_text('{"name": "O", "version": "1.0", "license": "AGPL-3"}')
    found = inimage.module_findings(tmp_path, "19.0", None)
    assert any(line.startswith("addons/deep/__manifest__.py") for line in found)
    assert any(line.startswith("older/__openerp__.py") for line in found)
    assert not any("hidden" in line for line in found)


def test_po_files_with_odd_lines(tmp_path: Path) -> None:
    assert inimage.po_problems(GOOD_PO) == []
    assert inimage.po_problems('msgid "a"\n"continued"\nmsgstr "b"\n') == []
    assert inimage.po_problems('msgid "a"\nmsgstr "b" extra\n') == ["2: a quoted text is not closed."]
    assert inimage.po_problems('msgid "a \\q"\nmsgstr ""\n') == []  # an unknown escape is Odoo's problem, not ours
    assert inimage.po_problems('"orphan"\n') == ["1: a quoted text follows no msgid or msgstr."]
    assert inimage.po_problems('msgid "a"\n') == ["1: the msgid has no msgstr."]


def test_debug_leftovers(tmp_path: Path) -> None:
    _good(tmp_path)
    assert inimage.debug_findings(tmp_path) == []
    models = tmp_path / "sale_custom" / "models"
    (models / "bad.py").write_text(
        "import pdb\nimport logging\n\n\ndef f():\n    pdb.set_trace()\n    breakpoint()\n    print('x')\n"
        "    import ipdb; ipdb.set_trace()\n"
    )
    (tmp_path / "sale_custom" / "scripts").mkdir()
    (tmp_path / "sale_custom" / "scripts" / "tool.py").write_text("print('fine outside models')\n")
    (models / "broken.py").write_text("def (:\n")
    found = inimage.debug_findings(tmp_path)
    assert found == [
        "sale_custom/models/bad.py:1: import pdb (a debugger).",
        "sale_custom/models/bad.py:6: pdb.set_trace() (a debugger).",
        "sale_custom/models/bad.py:7: breakpoint() (a debugger).",
        "sale_custom/models/bad.py:8: print() in a model (use the logger).",
        "sale_custom/models/bad.py:9: import ipdb (a debugger).",
        "sale_custom/models/bad.py:9: ipdb.set_trace() (a debugger).",
    ]


def test_the_command_line_prints_findings_and_exits_one(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _good(tmp_path)
    known = tmp_path.parent / f"{tmp_path.name}-modules.txt"
    known.write_text("sale\nstock\n")
    assert inimage.main(["module", "--code", str(tmp_path), "--series", "19.0", "--known", str(known)]) == 0
    assert "No problem found" in capsys.readouterr().out
    (tmp_path / "sale_custom" / "views" / "sale.xml").write_text("<odoo>")
    assert inimage.main(["module", "--code", str(tmp_path), "--series", "19.0"]) == 1
    out = capsys.readouterr().out
    assert "sale_custom/views/sale.xml" in out and out.strip().endswith("1 problem found.")
    assert inimage.main(["debug", "--code", str(tmp_path)]) == 0
    assert inimage.main(["module", "--code", str(tmp_path), "--series", "19.0", "--known", "/nonexistent"]) == 1
    with pytest.raises(SystemExit):
        inimage.main(["unknown"])


def test_secrets_are_listed_by_file_line_and_kind_never_by_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    scanned: list[list[str]] = []
    options: list[dict[str, object]] = []
    report: dict[str, object] = {
        "results": {
            "models/x.py": [{"type": "AWS Access Key", "line_number": 3, "hashed_secret": "ab12cd"}],
            "data/key.xml": [{"type": "Private Key", "line_number": 1}],
        }
    }

    def run(args: list[str], **kwargs: object) -> object:
        scanned.append(args)
        options.append(kwargs)
        return type("Done", (), {"returncode": 0, "stdout": json.dumps(report), "stderr": ""})()

    monkeypatch.setattr(inimage.subprocess, "run", run)
    assert inimage.exposure_findings(tmp_path) == [
        "data/key.xml:1: Private Key (a secret committed to the repository).",
        "models/x.py:3: AWS Access Key (a secret committed to the repository).",
    ]
    assert scanned[0] == ["detect-secrets", "scan", "--all-files", "."]
    assert options[0] == {"cwd": tmp_path, "capture_output": True, "text": True, "check": False}
    assert inimage.main(["secrets", "--code", str(tmp_path)]) == 1
    assert "ab12cd" not in capsys.readouterr().out
    report["results"] = {}
    assert inimage.main(["secrets", "--code", str(tmp_path)]) == 0

    def broken(args: list[str], **kwargs: object) -> object:
        return type("Done", (), {"returncode": 2, "stdout": "", "stderr": "boom\n"})()

    monkeypatch.setattr(inimage.subprocess, "run", broken)
    assert inimage.exposure_findings(tmp_path) == ["The secret scanner could not run: boom"]
