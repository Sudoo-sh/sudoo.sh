"""Fixes the panel can offer for a failed build (projects/build_fixes.py): which failures get a ready change, what the
change is, and which get none (the cause is not certain, the file is not there, the fix is already in)."""

from __future__ import annotations

import pytest

from sudoo.projects import build_fixes
from sudoo.projects.build_fixes import MemorySource

MANIFEST = """{
    'name': 'Shop',
    'version': '18.0.1.0.0',
    'depends': ['base', 'stock'],
    'data': [
        'security/ir.model.access.csv',
        'views/menu.xml',
        'views/gone.xml',
    ],
}
"""


def shop(**more: str) -> MemorySource:
    return MemorySource({"shop/__manifest__.py": MANIFEST, **more})


def test_a_missing_module_in_depends_is_added_to_the_manifest() -> None:
    lines = [
        "odoo.tools.convert.ParseError: while parsing shop/views/menu.xml:12, somewhere inside",
        "ValueError: External ID not found in the system: sale.view_order_form",
    ]
    found = build_fixes.suggest(lines, shop(), "18.0")
    assert found is not None and found["id"] == "missing_dependency"
    (change,) = found["files"]
    assert change["path"] == "shop/__manifest__.py"
    assert "'depends': ['base', 'stock', 'sale']," in change["after"]
    assert "+    'depends': ['base', 'stock', 'sale']," in change["diff"]
    assert found["captured"] == {"module": "shop", "dependency": "sale"}


def test_a_dependency_already_listed_or_the_module_itself_gets_no_fix() -> None:
    listed = ["while parsing shop/views/menu.xml:3", "External ID not found in the system: stock.view_picking_form"]
    assert build_fixes.suggest(listed, shop(), "18.0") is None
    itself = ["while parsing shop/views/menu.xml:3", "External ID not found in the system: shop.view_x"]
    assert build_fixes.suggest(itself, shop(), "18.0") is None


def test_the_module_is_the_folder_that_holds_a_manifest() -> None:
    source = MemorySource({"addons/shop/__manifest__.py": MANIFEST})
    lines = ["while parsing addons/shop/views/menu.xml:3", "External ID not found in the system: sale.action_x"]
    found = build_fixes.suggest(lines, source, "18.0")
    assert found is not None and found["files"][0]["path"] == "addons/shop/__manifest__.py"
    assert build_fixes.suggest(lines, MemorySource({}), "18.0") is None  # no manifest: no fix


def test_a_depends_written_on_several_lines_keeps_its_layout() -> None:
    manifest = "{\n    'name': 'Shop',\n    'depends': [\n        'base',\n        'stock',\n    ],\n}\n"
    lines = ["while parsing shop/views/menu.xml:3", "External ID not found in the system: sale.action_x"]
    found = build_fixes.suggest(lines, MemorySource({"shop/__manifest__.py": manifest}), "18.0")
    assert found is not None
    assert found["files"][0]["after"] == (
        "{\n    'name': 'Shop',\n    'depends': [\n        'base',\n        'stock',\n        'sale',\n    ],\n}\n"
    )


def test_a_manifest_without_depends_gets_no_fix() -> None:
    lines = ["while parsing shop/views/menu.xml:3", "External ID not found in the system: sale.action_x"]
    assert build_fixes.suggest(lines, MemorySource({"shop/__manifest__.py": "{'name': 'Shop'}\n"}), "18.0") is None


def test_a_version_of_another_series_gets_this_series() -> None:
    manifest = MANIFEST.replace("18.0.1.0.0", "17.0.1.0.3")
    lines = ["ValueError: Invalid version '17.0.1.0.3'. Modules should have a version in format `x.y`, `x.y.z`"]
    found = build_fixes.suggest(lines, MemorySource({"shop/__manifest__.py": manifest}), "18.0")
    assert found is not None and found["id"] == "version_prefix"
    assert "'version': '18.0.1.0.3'," in found["files"][0]["after"]
    assert found["captured"] == {"module": "shop", "version": "17.0.1.0.3", "series": "18.0"}


def test_a_version_of_this_series_or_unknown_gets_no_fix() -> None:
    lines = ["Invalid version '18.0.1.0.0'."]
    assert build_fixes.suggest(lines, shop(), "18.0") is None
    lines = ["Invalid version '12.0.1.0.0'."]  # no manifest has it
    assert build_fixes.suggest(lines, shop(), "18.0") is None
    lines = ["Invalid version 'abc'."]
    assert build_fixes.suggest(lines, shop(), "18.0") is None


def test_a_data_file_that_does_not_exist_leaves_the_manifest() -> None:
    lines = ["FileNotFoundError: File not found: shop/views/gone.xml"]
    found = build_fixes.suggest(lines, shop(**{"shop/views/menu.xml": "<odoo/>"}), "18.0")
    assert found is not None and found["id"] == "missing_data_file"
    after = found["files"][0]["after"]
    assert "gone.xml" not in after and "'views/menu.xml'," in after
    assert found["captured"] == {"module": "shop", "file": "views/gone.xml"}


def test_a_missing_file_that_exists_or_is_not_listed_gets_no_fix() -> None:
    lines = ["FileNotFoundError: File not found: shop/views/gone.xml"]
    assert build_fixes.suggest(lines, shop(**{"shop/views/gone.xml": "<odoo/>"}), "18.0") is None
    lines = ["FileNotFoundError: File not found: shop/views/other.xml"]
    assert build_fixes.suggest(lines, shop(), "18.0") is None


def test_an_unescaped_ampersand_in_xml_is_escaped() -> None:
    xml = '<odoo>\n  <record id="a" model="ir.ui.menu">\n    <field name="name">Tea & Coffee</field>\n  </record>\n</odoo>\n'
    lines = ["lxml.etree.XMLSyntaxError: xmlParseEntityRef: no name, line 3, column 33"]
    found = build_fixes.suggest(lines, shop(**{"shop/views/menu.xml": xml}), "18.0")
    assert found is not None and found["id"] == "xml_syntax"
    change = found["files"][0]
    assert change["path"] == "shop/views/menu.xml"
    assert "Tea &amp; Coffee" in change["after"] and change["after"].count("&amp;") == 1
    assert found["captured"] == {"file": "shop/views/menu.xml", "line": "3"}


def test_entities_already_written_stay_and_other_xml_errors_get_no_fix() -> None:
    good = "<odoo>\n  <a>Tea &amp; Coffee &lt; &#38; &#x26;</a>\n</odoo>\n"
    lines = ["lxml.etree.XMLSyntaxError: xmlParseEntityRef: no name, line 2, column 10"]
    assert build_fixes.suggest(lines, shop(**{"shop/views/menu.xml": good}), "18.0") is None
    broken = "<odoo>\n  <a>Tea</b>\n</odoo>\n"  # a tag mismatch: what was meant cannot be told
    lines = ["lxml.etree.XMLSyntaxError: Opening and ending tag mismatch: a line 2 and b, line 2, column 13"]
    assert build_fixes.suggest(lines, shop(**{"shop/views/menu.xml": broken}), "18.0") is None


def test_only_files_the_manifests_list_are_looked_at() -> None:
    xml = "<odoo>\n  <a>Tea & Coffee</a>\n</odoo>\n"
    lines = ["XMLSyntaxError: xmlParseEntityRef: no name, line 2, column 10"]
    assert build_fixes.suggest(lines, shop(**{"shop/views/unlisted.xml": xml}), "18.0") is None


def test_a_missing_python_library_is_added_to_requirements() -> None:
    lines = ["ModuleNotFoundError: No module named 'yaml'"]
    found = build_fixes.suggest(lines, shop(**{"requirements.txt": "requests\n"}), "18.0")
    assert found is not None and found["id"] == "python_requirement"
    assert found["files"][0] == {
        "path": "requirements.txt",
        "before": "requests\n",
        "after": "requests\nPyYAML\n",
        "diff": found["files"][0]["diff"],
    }
    assert found["captured"] == {"package": "PyYAML", "module": "yaml"}


def test_requirements_are_created_and_a_listed_library_gets_no_fix() -> None:
    found = build_fixes.suggest(["No module named 'phonenumbers.util'"], shop(), "18.0")
    assert found is not None and found["files"][0]["before"] == "" and found["files"][0]["after"] == "phonenumbers\n"
    assert "--- /dev/null" in found["files"][0]["diff"]
    listed = shop(**{"requirements.txt": "PyYAML>=6\n"})
    assert build_fixes.suggest(["No module named 'yaml'"], listed, "18.0") is None
    no_newline = shop(**{"requirements.txt": "requests"})
    found = build_fixes.suggest(["No module named 'xlrd'"], no_newline, "18.0")
    assert found is not None and found["files"][0]["after"] == "requests\nxlrd\n"


def test_odoo_itself_is_never_a_requirement() -> None:
    assert build_fixes.suggest(["No module named 'odoo.addons.sale'"], shop(), "18.0") is None


def test_nothing_recognisable_gets_no_fix() -> None:
    assert build_fixes.suggest(["ERROR: something else happened"], shop(), "18.0") is None
    assert build_fixes.suggest([], shop(), "18.0") is None


def test_the_patch_joins_every_file_as_git_apply_reads_it() -> None:
    lines = ["ModuleNotFoundError: No module named 'yaml'"]
    found = build_fixes.suggest(lines, shop(**{"requirements.txt": "requests\n"}), "18.0")
    assert found is not None
    assert found["patch"].startswith("--- a/requirements.txt\n+++ b/requirements.txt\n@@")
    assert found["patch"].endswith("+PyYAML\n")


DEP_LINES = ["while parsing shop/views/menu.xml:3", "External ID not found in the system: sale.action_x"]


@pytest.mark.parametrize(
    ("depends", "expected"),
    [
        ("'depends': [],", "'depends': ['sale'],"),
        ('"depends": ["base"],', '"depends": ["base", "sale"],'),
        ("'depends': ['base', ],", "'depends': ['base', 'sale'],"),
        (
            "'depends': [\n        'base',\n        'stock'\n    ],",
            "'depends': [\n        'base',\n        'stock',\n        'sale',\n    ],",
        ),
        ("'depends': [\n\t'base',\n    ],", "'depends': [\n\t'base',\n\t'sale',\n    ],"),
    ],
)
def test_depends_in_every_layout(depends: str, expected: str) -> None:
    manifest = "{\n    'name': 'Shop',\n    " + depends + "\n}\n"
    found = build_fixes.suggest(DEP_LINES, MemorySource({"shop/__manifest__.py": manifest}), "18.0")
    assert found is not None
    assert found["files"][0]["after"] == "{\n    'name': 'Shop',\n    " + expected + "\n}\n"
    assert found["files"][0]["diff"].startswith("--- a/shop/__manifest__.py\n+++ b/shop/__manifest__.py\n")


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("'data': ['views/a.xml', 'views/gone.xml'],", "'data': ['views/a.xml'],"),
        ("'data': ['views/gone.xml', 'views/a.xml'],", "'data': ['views/a.xml'],"),
        ("'data': [\n        'views/gone.xml'\n    ],", "'data': [\n    ],"),
    ],
)
def test_a_missing_data_file_in_every_layout(data: str, expected: str) -> None:
    manifest = "{\n    " + data + "\n}\n"
    lines = ["FileNotFoundError: File not found: shop/views/gone.xml."]  # the sentence's full stop is not the name
    found = build_fixes.suggest(lines, MemorySource({"shop/__manifest__.py": manifest}), "18.0")
    assert found is not None and found["files"][0]["after"] == "{\n    " + expected + "\n}\n"
    assert found["captured"]["file"] == "views/gone.xml"
    assert found["files"][0]["diff"].startswith("--- a/shop/__manifest__.py")


def test_the_missing_file_is_looked_for_in_the_module_named() -> None:
    source = MemorySource({
        "other/__manifest__.py": "{'data': ['views/gone.xml']}\n",
        "shop/__manifest__.py": "{'data': ['views/gone.xml']}\n",
        "other/views/gone.xml": "<odoo/>",
    })  # fmt: skip
    found = build_fixes.suggest(["File not found: shop/views/gone.xml"], source, "18.0")
    assert found is not None and found["files"][0]["path"] == "shop/__manifest__.py"
    rooted = MemorySource({"__manifest__.py": "{'data': ['views/gone.xml']}\n", "views/gone.xml": "<odoo/>"})
    assert build_fixes.suggest(["File not found: shop/views/gone.xml"], rooted, "18.0") is None
