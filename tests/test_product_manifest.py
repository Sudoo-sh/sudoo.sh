"""The product manifest (sudoo-product.yaml) and its checks (products/manifest_check.py), and reading a product's
repository (products/catalog.py). Repositories are local git repositories made here; nothing reaches GitHub."""

from __future__ import annotations

import json
import re
import struct
import subprocess
import zlib
from pathlib import Path
from typing import Any

import pytest
import yaml

from sudoo.products import catalog, manifest_check

REPO = Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "PRODUCT_MANIFEST.md"


def _png(width: int, height: int) -> bytes:
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + struct.pack(">I", 13)
        + b"IHDR"
        + header
        + struct.pack(">I", zlib.crc32(b"IHDR" + header))
    )


def _example() -> dict[str, Any]:
    block = re.search(r"```yaml\n(.*?)```", DOC.read_text(), re.S)
    assert block
    loaded: dict[str, Any] = yaml.safe_load(block.group(1))
    return loaded


def _branch(root: Path, manifest: dict[str, Any], files: dict[str, bytes] | None = None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "sudoo-product.yaml").write_text(yaml.safe_dump(manifest, allow_unicode=True))
    folder = root / (manifest.get("path") or "")
    for module in manifest["modules"]:
        (folder / module).mkdir(parents=True, exist_ok=True)
        (folder / module / "__manifest__.py").write_text(
            "{'name': 'X', 'version': '19.0.1.0.0', 'depends': ['crm', 'sale_management']}\n"
        )
    defaults = {
        "assets/logo.png": _png(256, 256),
        "assets/banner.png": _png(1600, 400),
        "assets/pipeline.png": _png(1280, 800),
        "assets/forecast.png": _png(1280, 800),
        "CHANGELOG.md": b"# Changes\n\n- First release <script>alert(1)</script>\n",
        "starter-data/crm-demo.yaml": b"name: CRM demo\nrecords:\n  - model: crm.lead\n    values: {name: First lead}\n",
    }
    for path, data in {**defaults, **(files or {})}.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    return root


# ---------------------------------------------------------------- the format


def test_the_schema_is_in_one_place_and_the_documented_example_follows_it() -> None:
    in_package = (REPO / "src/sudoo/products/schema/sudoo-product.schema.json").read_text()
    assert in_package == (REPO / "docs/schemas/sudoo-product.schema.json").read_text()
    schema = json.loads(in_package)
    assert schema["$id"] == "https://sudoo.sh/schemas/sudoo-product/1.json"
    assert manifest_check.validate(_example()) == []
    documented = DOC.read_text()
    for field in schema["properties"]:
        assert f"`{field}`" in documented or f"`{field}." in documented, field


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"schema": 2}, "schema"),
        ({"slug": "CRM Plus"}, "slug"),
        ({"name": {"ar": "بلس"}}, "name: en is required"),
        ({"author": {"name": "A", "website": "http://insecure.example"}}, "author.website"),
        ({"versions": {"latest": "main"}}, "versions.latest (name)"),
        ({"versions": {}}, "versions"),
        ({"modules": ["Bad-Module"]}, "modules[0]"),
        ({"modules": ["a", "a"]}, "modules"),
        ({"category": "games"}, "category"),
        ({"logo": "../secrets.png"}, "logo"),
        ({"logo": "/etc/passwd"}, "logo"),
        ({"price": 10}, "price: unknown field"),
        ({"depends": {"python": ["requests"]}}, "depends.python"),
    ],
)
def test_manifests_that_break_the_format_are_refused(change: dict[str, Any], where: str) -> None:
    problems = manifest_check.validate({**_example(), **change})
    assert any(where in problem for problem in problems), problems


def test_the_required_fields_are_those_of_the_schema() -> None:
    for field in manifest_check.schema()["required"]:
        found = _example()
        del found[field]
        assert any(f"{field} is required" in p for p in manifest_check.validate(found))


# ---------------------------------------------------------------- the checks of a branch


def test_a_good_branch_passes(tmp_path: Path) -> None:
    root = _branch(tmp_path / "b", _example())
    result = manifest_check.check_branch(root, "19.0", "19.0", known_products=["arabic-reports"], slug="crm-plus")
    assert result["status"] == "passed", result["checks"]
    assert {c["id"] for c in result["checks"]} >= {"manifest", "versions", "logo", "banner", "modules"}


def test_a_branch_with_problems_fails_and_says_why(tmp_path: Path) -> None:
    manifest = {**_example(), "modules": ["crm_plus", "crm_plus_reports"]}
    root = _branch(tmp_path / "b", manifest, {"assets/banner.png": _png(800, 200), "assets/logo.png": b"GIF89a"})
    (root / "addons" / "crm_plus_reports" / "__manifest__.py").unlink()
    (root / "CHANGELOG.md").unlink()
    result = manifest_check.check_branch(root, "20.0", "19.0", known_products=[], slug="other")
    errors = {c["id"]: c["message"] for c in result["checks"] if c["level"] == "error"}
    assert result["status"] == "failed"
    assert "slug" in errors and "branch 20.0" in errors["versions"]
    assert "PNG or SVG" in errors["logo"] and "800 x 200" in errors["banner"]
    assert "crm_plus_reports" in errors["modules"] and "arabic-reports" in errors["product_dependencies"]
    assert "CHANGELOG.md" in errors["changelog"]


def test_an_svg_logo_with_a_script_fails(tmp_path: Path) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect/></svg>'
    root = _branch(tmp_path / "b", {**_example(), "logo": "assets/logo.svg"}, {"assets/logo.svg": svg})
    checks = manifest_check.check_branch(root, "19.0", "19.0")["checks"]
    assert any(c["id"] == "logo" and c["level"] == "error" and "scripts" in c["message"] for c in checks)


def test_a_path_leaving_the_branch_is_never_read(tmp_path: Path) -> None:
    (tmp_path / "secret.png").write_bytes(_png(500, 500))
    root = _branch(tmp_path / "b", {**_example(), "logo": "assets/link.png"})
    (root / "assets" / "link.png").symlink_to(tmp_path / "secret.png")
    checks = manifest_check.check_branch(root, "19.0", "19.0")["checks"]
    assert any(c["id"] == "logo" and c["level"] == "error" for c in checks)


def test_dependencies_follow_the_command_line_s_rules(tmp_path: Path) -> None:
    """Standard Odoo apps of the version need no declaration; a depend in the branch but not in the product's modules,
    or found nowhere, is an error; one that may come from another product is a warning."""
    manifest = {**_example(), "depends": {"products": [], "odoo": []}}
    root = _branch(tmp_path / "b", manifest)
    assert manifest_check.check_branch(root, "19.0", "19.0")["status"] == "passed"  # crm, sale_management: standard
    folder = root / "addons" / "crm_plus"
    (folder / "__manifest__.py").write_text("{'version': '19.0.1.0.0', 'depends': ['crm', 'x_custom', 'helper']}\n")
    (root / "addons" / "helper").mkdir()
    (root / "addons" / "helper" / "__manifest__.py").write_text("{'version': '19.0.1.0.0'}\n")
    errors = [
        c["message"] for c in manifest_check.check_branch(root, "19.0", "19.0")["checks"] if c["level"] == "error"
    ]
    assert any("helper, which is in the branch" in m for m in errors) and any(
        "x_custom, which is neither" in m for m in errors
    )
    (root / "sudoo-product.yaml").write_text(yaml.safe_dump({**manifest, "modules": ["crm_plus", "crm_plus_reports",
                                                              "helper"], "depends": {"products": ["arabic-reports"]}}))  # fmt: skip
    result = manifest_check.check_branch(root, "19.0", "19.0")
    assert result["status"] == "warning" and any("taken to come from arabic-reports" in c["message"]
                                                 for c in result["checks"])  # fmt: skip
    assert manifest_check.standard_apps("19.0") and "sale_management" in (manifest_check.standard_apps("19.0") or ())
    assert manifest_check.standard_apps("9.0") is None


def test_a_module_of_another_odoo_version_is_an_error(tmp_path: Path) -> None:
    root = _branch(tmp_path / "b", _example())
    checks = manifest_check.check_branch(root, "20.0", "20.0")["checks"]
    assert any(c["id"] == "module_versions" and c["level"] == "error" for c in checks)


def test_the_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _branch(tmp_path / "b", _example())
    assert manifest_check.main([str(root), "--branch", "19.0", "--version", "19.0", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] in ("passed", "warning")
    (root / "sudoo-product.yaml").write_text("schema: [")
    assert manifest_check.main([str(root)]) == 1
    # the module runs on its own, outside the panel: Python and PyYAML only
    run = subprocess.run(["python", "-I", str(REPO / "src/sudoo/products/manifest_check.py"), str(root)],
                         capture_output=True, text=True)  # fmt: skip
    assert run.returncode == 1 and "FAILED" in run.stdout, run.stderr


def test_image_sizes_are_read_from_their_headers() -> None:
    assert manifest_check.image_size(_png(1600, 400)) == ("png", 1600, 400)
    jpeg = (
        b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"\0" * 14 + b"\xff\xc0" + struct.pack(">HBHH", 17, 8, 400, 1600)
    )
    assert manifest_check.image_size(jpeg + b"\0" * 20) == ("jpeg", 1600, 400)
    webp = b"RIFF" + b"\0" * 4 + b"WEBPVP8X" + b"\0" * 8 + (1599).to_bytes(3, "little") + (399).to_bytes(3, "little")
    assert manifest_check.image_size(webp) == ("webp", 1600, 400)
    assert manifest_check.image_size(b"GIF89a") is None


# ---------------------------------------------------------------- the panel reading a repository


def _repository(tmp_path: Path) -> str:
    """A git repository with the branches 19.0 and 20.0, each with its manifest; its file:// address."""
    work = tmp_path / "work"
    _branch(work, _example())
    subprocess.run(["git", "init", "-q", "-b", "19.0", str(work)], check=True)
    git = ["git", "-C", str(work), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "19"], check=True)
    subprocess.run([*git, "checkout", "-q", "-b", "20.0"], check=True)
    for module in ("crm_plus", "crm_plus_reports"):
        manifest = work / "addons" / module / "__manifest__.py"
        manifest.write_text(manifest.read_text().replace("19.0.1", "20.0.1"))
    subprocess.run([*git, "commit", "-q", "-am", "20"], check=True)
    return f"file://{work}"


def test_a_repository_is_read_and_each_version_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import products

    address = _repository(tmp_path)
    manifest = catalog.default_manifest(address, "19.0")
    assert manifest["slug"] == "crm-plus"
    monkeypatch.setattr(products, "address", lambda product: address)
    fields = catalog.fields_of(manifest)
    found = catalog.read({"id": "crm-plus", "repository": "acme/crm-plus", **fields}, ["arabic-reports"])
    assert {v: c["status"] for v, c in found["checks"].items()} == {"19.0": "passed", "20.0": "passed"}
    assert found["manifest"]["read_from"] == "20.0" and found["manifest"]["name_ar"] == "إدارة العملاء بلس"
    logo = catalog.asset({"id": "crm-plus", "manifest": found["manifest"]}, "logo")
    assert logo is not None and logo[1] == "image/png"
    assert catalog.asset({"id": "crm-plus", "manifest": found["manifest"]}, "screenshot", 5) is None
    changelog = catalog.changelog_html({"id": "crm-plus", "manifest": found["manifest"]})
    assert "<script>" not in changelog and "&lt;script&gt;" in changelog
    with pytest.raises(RuntimeError):
        catalog.default_manifest(f"file://{tmp_path}/missing")


def test_markdown_from_a_repository_cannot_run_anything() -> None:
    shown = catalog.safe_markdown("[x](javascript:alert(1)) [ok](https://a.example) ![i](https://t.example/p.png) <b>")
    assert "javascript:" not in shown and 'href="https://a.example"' in shown
    assert "<img" not in shown and "&lt;b&gt;" in shown and 'rel="noreferrer noopener"' in shown


def test_a_product_defined_by_hand_is_checked_against_what_was_entered(tmp_path: Path) -> None:
    """No manifest: only a warning, and the modules, versions and depends entered are checked instead, so such a
    product can reach production when the rest passes."""
    root = _branch(tmp_path / "b", _example())
    (root / "sudoo-product.yaml").unlink()
    entered = {"modules": ["crm_plus", "crm_plus_reports"], "path": "addons", "depends": {}}
    result = manifest_check.check_branch(root, "19.0", "19.0", described=entered)
    assert result["status"] == "warning", result["checks"]
    assert {c["id"]: c["level"] for c in result["checks"]}["manifest"] == "warning"
    missing = manifest_check.check_branch(root, "19.0", "19.0", described={**entered, "modules": ["nope"]})
    assert missing["status"] == "failed"
    assert manifest_check.check_branch(root, "19.0", "19.0")["status"] == "failed"  # the command line: no manifest


def test_only_the_files_of_the_branch_are_read(tmp_path: Path) -> None:
    root = _branch(tmp_path / "b", _example())
    outside = tmp_path / "outside.yaml"
    (root / "sudoo-product.yaml").rename(outside)
    (root / "sudoo-product.yaml").symlink_to(outside)
    checks = manifest_check.check_branch(root, "19.0", "19.0")["checks"]
    assert [c["message"] for c in checks] == ["The branch has no sudoo-product.yaml at its top level."]
    module = next(root.rglob("__manifest__.py"))
    assert manifest_check.module_manifest(module.parent) is not None
    module.rename(tmp_path / "outside.py")
    module.symlink_to(tmp_path / "outside.py")
    assert manifest_check.module_manifest(module.parent) is None
