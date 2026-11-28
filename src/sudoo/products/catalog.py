"""A product's repository as the panel reads it: each version branch's manifest (sudoo-product.yaml), its checks, its
images and changelog, and the starter data it offers.

The panel downloads each version branch of a product (latest commit only) into <manager dir>/products/<id>/<version>
when the product is created from its repository, when someone asks for it again (Refresh), and before the product is
added to a branch. Each branch is checked there (manifest_check.check_branch, the same checks as the command line):
the result is the version's "Checked" status, kept on the product ("checks": {version: {"status", "checks", "branch",
"commit", "at"}}). The manifest of the newest version that has one becomes the product's "manifest"; the fields
someone set by hand ("manual") stay on top of it (products.effective).

Images are served from the downloaded branch only when the manifest names them and they are what they claim to be
(asset()); the changelog is shown as Markdown with every raw HTML tag escaped and only web and e-mail links kept
(changelog_html()). Starter data templates a product offers are added to the panel's templates (id
"<product>-<template>"), and kept up to date by later reads; a template with problems is left out, with a warning.
"""

from __future__ import annotations

import html
import re
import shutil
import time
from pathlib import Path
from typing import Any

import markdown

from sudoo.config import settings
from sudoo.core.shared import SharedLock
from sudoo.core.shell import capture, succeeds
from sudoo.repos.gitrepo import git

from . import manifest_check

ASSETS = {"logo": ("png", "svg"), "banner": ("png", "jpeg", "webp"), "screenshot": ("png", "jpeg", "webp")}
MIME = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml"}
CHANGELOG_MAX = 64 * 1024
DESCRIPTION_HTML_MAX = 40 * 1024


def folder(product_id: str, version: str) -> Path:
    return settings.manager_dir / "products" / product_id / version


def _lock(product_id: str) -> SharedLock:
    return SharedLock(f"product-read-{product_id}")


def download(address: str, branch: str, target: Path) -> str:
    """The branch's latest commit at `target` (made or brought up to date). Returns the commit, or raises
    RuntimeError with a sentence for people."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if (target / ".git").is_dir():
        done = (
            succeeds(git(target, "remote", "set-url", "origin", "--", address))
            and succeeds(git(target, "fetch", "--depth", "1", "origin", branch), timeout=300)
            and succeeds(git(target, "reset", "--hard", "FETCH_HEAD"), timeout=60)
        )
    else:
        shutil.rmtree(target, ignore_errors=True)
        done = succeeds(["git", "clone", "--depth", "1", "--branch", branch, "--", address, str(target)], timeout=600)
    if not done:
        from sudoo.repos import github

        found = github.diagnose(address)
        raise RuntimeError(found["message"] if found else f"Branch {branch} of {address} could not be downloaded.")
    return capture(git(target, "rev-parse", "HEAD"))


def default_manifest(address: str, branch: str = "") -> dict[str, Any]:
    """The manifest of the repository's default branch (or `branch`), checked against the format: what a product
    made from its repository starts with. Raises RuntimeError with a sentence."""
    target = settings.manager_dir / "products" / ".reading" / re.sub(r"[^a-z0-9-]", "-", address.lower())[-80:]
    shutil.rmtree(target, ignore_errors=True)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        cmd = ["git", "clone", "--depth", "1", *(["--branch", branch] if branch else []), "--", address, str(target)]
        if not succeeds(cmd, timeout=600):
            from sudoo.repos import github

            found = github.diagnose(address)
            raise RuntimeError(found["message"] if found else f"{address} could not be downloaded.")
        file = target / manifest_check.MANIFEST
        if not file.is_file():
            raise RuntimeError(f"The repository has no {manifest_check.MANIFEST} at the top of its "
                               f"{branch or 'default'} branch. See docs/PRODUCT_MANIFEST.md.")  # fmt: skip
        try:
            manifest = manifest_check.load(file.read_text()[: manifest_check.TEXT_MAX])
        except ValueError as error:
            raise RuntimeError(str(error)) from None
        problems = manifest_check.validate(manifest)
        if problems:
            raise RuntimeError(f"{manifest_check.MANIFEST}: {problems[0]}" + (f" (and {len(problems) - 1} more)"
                                                                              if len(problems) > 1 else ""))  # fmt: skip
        return dict(manifest)
    finally:
        shutil.rmtree(target, ignore_errors=True)


def fields_of(manifest: dict[str, Any]) -> dict[str, Any]:
    """The product's fields a manifest gives (products.FIELDS and the store's own)."""
    names, summary, description = manifest["name"], manifest["summary"], manifest.get("description") or {}
    return {
        "name": names["en"],
        "name_ar": names.get("ar", ""),
        "description": summary["en"],
        "summary_ar": summary.get("ar", ""),
        "long_description": description.get("en", ""),
        "long_description_ar": description.get("ar", ""),
        "author": dict(manifest["author"]),
        "path": manifest.get("path") or "",
        "modules": list(manifest["modules"]),
        "versions": sorted(manifest["versions"]),
        "branches": dict(manifest["versions"]),
        "category": manifest.get("category") or "",
        "tags": list(manifest.get("tags") or []),
        "licence": manifest.get("licence") or "",
        "depends": {"products": list((manifest.get("depends") or {}).get("products") or []),
                    "odoo": list((manifest.get("depends") or {}).get("odoo") or [])},  # fmt: skip
        "images": {
            "logo": manifest.get("logo") or "",
            "banner": manifest.get("banner") or "",
            "screenshots": list(manifest.get("screenshots") or []),
        },
        "starter_data": [dict(item) for item in manifest.get("starter_data") or []],
        "changelog": manifest.get("changelog") or "",
        "slug": manifest["slug"],
    }


def read(product: dict[str, Any], known: list[str]) -> dict[str, Any]:
    """Download and check every version branch of `product` (its effective versions and branches). Returns
    {"checks": {...}, "manifest": fields_of(newest manifest) | None, "read_at"}; nothing is stored here."""
    from sudoo import products

    checks: dict[str, Any] = {}
    newest: dict[str, Any] | None = None
    # a product defined by hand (no slug from a manifest): its branches are checked against what was entered
    by_hand = None if product.get("slug") else {k: product.get(k) for k in ("modules", "path", "depends")}
    with _lock(product["id"]):
        for version in sorted(product.get("versions") or [], key=_version_key):
            branch = products.repository_branch(product, version)
            target = folder(product["id"], version)
            try:
                commit = download(products.address(product), branch, target)
            except RuntimeError as error:
                checks[version] = {"status": "failed", "branch": branch, "commit": "", "at": round(time.time()),
                                   "checks": [{"id": "branch", "level": "error", "message": str(error)}]}  # fmt: skip
                continue
            result = manifest_check.check_branch(
                target, branch, version, known_products=known, slug=str(product.get("slug") or ""), described=by_hand
            )
            checks[version] = {"status": result["status"], "checks": result["checks"], "branch": branch,
                               "commit": commit[:40], "at": round(time.time())}  # fmt: skip
            if result["manifest"] is not None and not manifest_check.validate(result["manifest"]):
                newest = fields_of(result["manifest"])
                newest["read_from"] = version
    for gone in (settings.manager_dir / "products" / product["id"]).glob("*"):
        if gone.is_dir() and gone.name not in checks:
            shutil.rmtree(gone, ignore_errors=True)  # a version the product no longer supports
    return {"checks": checks, "manifest": newest, "read_at": round(time.time())}


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version)) or (0,)


def asset(product: dict[str, Any], kind: str, index: int = 0) -> tuple[bytes, str] | None:
    """(the bytes, the media type) of an image the manifest names, read from the version it was read from; None
    when there is none, or it is not what it claims to be."""
    manifest = product.get("manifest") or {}
    images = manifest.get("images") or {}
    shots = list(images.get("screenshots") or [])
    path = (shots[index] if 0 <= index < len(shots) else None) if kind == "screenshot" else images.get(kind)
    if not path or kind not in ASSETS or not manifest.get("read_from"):
        return None
    root = folder(product["id"], manifest["read_from"])
    found = manifest_check._inside(root, str(path))
    if found is None or not found.is_file():
        return None
    data = found.read_bytes()[: manifest_check.IMAGE_MAX + 1]
    size = manifest_check.image_size(data)
    if len(data) > manifest_check.IMAGE_MAX or size is None or size[0] not in ASSETS[kind]:
        return None
    if size[0] == "svg" and manifest_check.SVG_UNSAFE.search(data):
        return None
    return data, MIME[size[0]]


_LINK = re.compile(r'<a href="(?!(?:https://|http://|mailto:|#))[^"]*"', re.I)
_IMAGE = re.compile(r"<img [^>]*>", re.I)


def safe_markdown(text: str) -> str:
    """Markdown as HTML that cannot run anything: raw HTML escaped first, images left out (the panel's pages load
    nothing from elsewhere), links kept only to web pages and e-mail addresses (opened outside the panel)."""
    rendered = markdown.markdown(html.escape(text, quote=False), extensions=["sane_lists", "tables"])
    rendered = _IMAGE.sub("", _LINK.sub('<a href="#"', rendered))
    return rendered.replace("<a href=", '<a rel="noreferrer noopener" target="_blank" href=')


def changelog_html(product: dict[str, Any]) -> str:
    manifest = product.get("manifest") or {}
    if not manifest.get("changelog") or not manifest.get("read_from"):
        return ""
    found = manifest_check._inside(folder(product["id"], manifest["read_from"]), manifest["changelog"])
    if found is None or not found.is_file():
        return ""
    return safe_markdown(found.read_bytes()[:CHANGELOG_MAX].decode("utf-8", "replace"))


def import_starter_data(product: dict[str, Any], user: str) -> list[str]:
    """Add (or bring up to date) the starter data templates the product offers, as the panel's own templates
    "<product>-<template>". Returns warnings for those left out."""
    from sudoo import starter_data
    from sudoo.storage import storage

    manifest = product.get("manifest") or {}
    if not manifest.get("read_from"):
        return []
    warnings: list[str] = []
    root = folder(product["id"], manifest["read_from"])
    for item in manifest.get("starter_data") or []:
        template_id = f"{product['id']}-{item['id']}"[:40].strip("-")
        found = manifest_check._inside(root, item["path"])
        try:
            raw = (
                manifest_check.load(found.read_text()[: manifest_check.TEXT_MAX]) if found and found.is_file() else None
            )
        except (ValueError, UnicodeDecodeError):
            raw = None
        if not isinstance(raw, dict):
            warnings.append(f"Starter data {item['id']}: {item['path']} is not a template.")
            continue
        try:
            values = starter_data.cleaned({k: v for k, v in raw.items() if k in starter_data.FIELDS})
        except starter_data.StarterDataError as error:
            warnings.append(f"Starter data {item['id']}: {error}")
            continue
        current = starter_data.get(template_id)
        if current is not None and current.get("product") != product["id"]:
            warnings.append(f"Starter data {item['id']}: a template {template_id} of this panel exists already.")
            continue
        now = round(time.time())
        storage().put(starter_data.COLLECTION, template_id, {
            **(current or {"created_at": now, "created_by": user}), **values, "id": template_id,
            "product": product["id"], "revision": int((current or {}).get("revision") or 0) + 1,
            "changed_at": now, "changed_by": user,
        })  # fmt: skip
    return warnings
