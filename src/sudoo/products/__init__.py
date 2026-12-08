"""Products: building blocks a company defines by hand, each a set of Odoo modules from one of its repositories, that
can be added to the branches of its projects.

A product is a document in the storage (collection "products", key: the product's id):

    id, name            "crm-plus" (letters, digits, hyphens; never changes) and the name people read
    description, logo   free text; the logo is a small PNG, JPEG or WebP image as a data: address (at most LOGO_MAX)
    repository          "Owner/Repo" on GitHub, and `path`: the folder of the repository that holds the modules ("" for
                        its top level)
    modules             the technical names installed when the product is added to a branch
    versions            the Odoo versions it supports ("19.0", "20.0"), and `branches`: the repository's branch of
                        each version. A version without its own branch uses the PRODUCTS_BRANCH_PATTERN setting
                        ("{version}": 19.0 -> branch 19.0), so a repository named the recommended way needs nothing
    way                 how its modules reach an instance: "linked" (the panel downloads the branch next to the
                        instance's code and adds it to Odoo's addons_path) or "submodule" (the panel adds it to the
                        project's repository as a git submodule under products/<id>, committed and pushed). New
                        products get PRODUCTS_MODULE_WAY; with PRODUCTS_MODULE_WAY_LOCKED nobody can choose another
    scope               where it may be added: {"stages": [...], "branches": [patterns]}; an empty list: everywhere.
                        A pattern is a branch name, with * for any text ("release/*")
    revision            counts the changes: a change sent with the revision it was made from is refused (409) when
                        someone else changed the product meanwhile, so no edit is lost without being seen
    created_at, created_by, changed_at, changed_by

A branch's products are kept in its project: project["branches"][branch]["products"] (ids, in the order added), with
"products_changed_by" and "products_changed_at". Adding or removing one starts, for every instance of the branch, the
"Apply products" job (products/apply.py): a backup first, then the code, the modules installed or uninstalled, and a
restart. Every change goes through storage().change under LOCK, so two changes made at the same moment both stay.
"""

from __future__ import annotations

import base64
import binascii
import fnmatch
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo.addons.folder import expand
from sudoo.config import settings
from sudoo.core.odoo_args import parse_modules
from sudoo.core.shared import SharedLock
from sudoo.instances import stages
from sudoo.instances.naming import slug
from sudoo.storage import Document, storage

COLLECTION = "products"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
PATH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]{0,119}$")
PATTERN_RE = re.compile(r"^[A-Za-z0-9_*][A-Za-z0-9._/*-]{0,99}$")
VERSION_RE = re.compile(r"^(saas-)?\d{1,3}\.\d{1,2}$")
WAYS = ("linked", "submodule")
NAME_MAX = 60
DESCRIPTION_MAX = 2000
LOGO_MAX = 96 * 1024
"""The largest logo kept, in bytes of the image itself."""
LOGO_TYPES = ("image/png", "image/jpeg", "image/webp")
MAX_PATTERNS = 20
FIELDS = ("name", "description", "logo", "repository", "path", "modules", "versions", "branches", "way", "scope")
LINKED_FOLDER = ".sudoo-products"
"""Where linked products are downloaded inside an instance's code folder (ignored by git, never committed)."""
SUBMODULE_FOLDER = "products"
"""Where submodule products are added in the project's repository."""

LOCK = SharedLock("products")  # every worker process: products and the branches that use them change together


class ProductError(Exception):
    """A change to a product that is not allowed; the message is meant for people."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- reading


def all_products() -> list[Document]:
    """Every product, by name."""
    return sorted(storage().all(COLLECTION).values(), key=lambda p: (str(p.get("name", "")).lower(), p["id"]))


def get(product_id: str) -> Document | None:
    return storage().get(COLLECTION, product_id) if product_id and ID_RE.match(product_id) else None


def repository_branch(product: Mapping[str, Any], version: str) -> str:
    """The repository's branch that holds the product's modules for Odoo `version`: its own mapping, else the
    PRODUCTS_BRANCH_PATTERN setting ({version} 19.0, {major} 19)."""
    own = (product.get("branches") or {}).get(version)
    return str(own) if own else expand(settings.products_branch_pattern, version)


def address(product: Mapping[str, Any]) -> str:
    """The address git downloads the product's repository from."""
    return f"https://github.com/{product['repository']}"


def in_scope(product: Mapping[str, Any], branch: str, stage: str) -> bool:
    """Whether the product may be on `branch` of `stage` (its scope; an empty list allows everything)."""
    scope = product.get("scope") or {}
    chosen_stages = list(scope.get("stages") or [])
    patterns = list(scope.get("branches") or [])
    if chosen_stages and stage not in chosen_stages:
        return False
    return not patterns or any(fnmatch.fnmatchcase(branch, pattern) for pattern in patterns)


def refusal(product: Mapping[str, Any], branch: str, stage: str, version: str) -> str | None:
    """Why the product cannot be added to `branch` (of `stage`, running Odoo `version`), or None."""
    from .status import lifecycle

    if lifecycle(product) != "active":
        return f"{product['name']} is {lifecycle(product)}: only an active product is added to branches."
    if not in_scope(product, branch, stage):
        return f"{product['name']} is limited to other branches or stages (its scope); {branch} is {stage}."
    if version not in (product.get("versions") or []):
        supported = ", ".join(product.get("versions") or []) or "none"
        return f"{product['name']} does not support Odoo {version} (it supports: {supported})."
    return None


def of_branch(project: Mapping[str, Any], branch: str) -> list[str]:
    """The ids of the products on a project's branch, in the order they were added."""
    found = ((project.get("branches") or {}).get(branch) or {}).get("products") or []
    return [str(product_id) for product_id in found if isinstance(product_id, str)]


def users_of(product_id: str) -> list[dict[str, str]]:
    """Where a product is used: [{"project", "branch"}]."""
    from sudoo import projects  # late: projects/ is large and imports instances/

    return [
        {"project": str(project["id"]), "branch": branch}
        for project in projects.all_projects()
        for branch in sorted(project.get("branches") or {})
        if product_id in of_branch(project, branch)
    ]


def plan_entry(product: Mapping[str, Any], version: str) -> dict[str, Any]:
    """What an instance needs to get a product: kept in its plan and in its state (products/apply.py)."""
    return {
        "id": product["id"],
        "name": product["name"],
        "way": product.get("way") or "linked",
        "address": address(product),
        "branch": repository_branch(product, version),
        "path": product.get("path") or "",
        "modules": list(product.get("modules") or []),
        # the commit its version was last read and checked at: an instance that has an older one shows "new version
        # available" on its branch (applying stays a person's action)
        "commit": str((check_of(product, version) or {}).get("commit") or ""),
    }


def for_branch(project: Mapping[str, Any], branch: str, version: str) -> list[dict[str, Any]]:
    """The products an instance of `branch` gets now (plan_entry each); products deleted meanwhile are left out."""
    found = []
    for product_id in of_branch(project, branch):
        product = get(product_id)
        if product is not None:
            found.append(plan_entry(product, version))
    return found


# ---------------------------------------------------------------- checking values


def _text(data: Mapping[str, Any], key: str, maximum: int, required: bool = False) -> str:
    value = data.get(key)
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ProductError(f"{key}: text.")
    value = value.strip()
    if required and not value:
        raise ProductError(f"{key}: required.")
    if len(value) > maximum:
        raise ProductError(f"{key}: at most {maximum} characters.")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", value):
        raise ProductError(f"{key}: contains characters that are not allowed.")
    return value


def clean_logo(value: Any) -> str:
    """A logo: "" (none) or a data: address of a PNG, JPEG or WebP image of at most LOGO_MAX bytes whose content is
    really that kind of image (never SVG: it can carry scripts)."""
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        raise ProductError("logo: a data: address of a PNG, JPEG or WebP image.")
    found = re.fullmatch(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)", value.strip())
    if found is None:
        raise ProductError("logo: a PNG, JPEG or WebP image (SVG is not accepted).")
    try:
        raw = base64.b64decode(found.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise ProductError("logo: the image could not be read.") from None
    if len(raw) > LOGO_MAX:
        raise ProductError(f"logo: at most {LOGO_MAX // 1024} KB.")
    magic = {
        "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": raw.startswith(b"\xff\xd8\xff"),
        "image/webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP",
    }
    if not magic[found.group(1)]:
        raise ProductError("logo: the file is not the kind of image its name says.")
    return f"data:{found.group(1)};base64,{found.group(2)}"


def _repository(value: Any) -> str:
    from sudoo.repos import github

    name = github.repo_name(value) if isinstance(value, str) else None
    if not name:
        raise ProductError("repository: owner/repository, or its GitHub address.")
    return name


def _path(value: Any) -> str:
    if value in (None, ""):
        return ""
    if not isinstance(value, str):
        raise ProductError("path: a folder of the repository, such as addons.")
    value = value.strip().strip("/")
    if value and (not PATH_RE.match(value) or ".." in value.split("/") or "//" in value):
        raise ProductError("path: a folder of the repository (letters, digits, . _ - and /), such as addons.")
    return value


def _versions(value: Any) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ProductError('versions: the Odoo versions it supports, such as ["19.0", "20.0"].')
    found: list[str] = []
    for item in value:
        if not isinstance(item, str) or not VERSION_RE.match(item):
            raise ProductError(f"versions: {str(item)[:20]!r} is not an Odoo version (such as 19.0).")
        if item not in found:
            found.append(item)
    return found


def _branches(value: Any, versions: list[str]) -> dict[str, str]:
    from sudoo.repos import github

    if value in (None, {}):
        return {}
    if not isinstance(value, dict):
        raise ProductError('branches: {"<version>": "<branch>"}.')
    found: dict[str, str] = {}
    for version, branch in value.items():
        if version not in versions:
            raise ProductError(f"branches: {str(version)[:20]!r} is not one of the product's versions.")
        if branch in (None, ""):
            continue  # follows PRODUCTS_BRANCH_PATTERN
        if not isinstance(branch, str) or not github.valid_branch(branch):
            raise ProductError(f"branches.{version}: not a valid branch name.")
        if branch != expand(settings.products_branch_pattern, version):
            found[version] = branch  # only what differs from the automatic name is kept
    return found


def _scope(value: Any) -> dict[str, list[str]]:
    if value in (None, {}):
        return {"stages": [], "branches": []}
    if not isinstance(value, dict) or set(value) - {"stages", "branches"}:
        raise ProductError('scope: {"stages": [...], "branches": [patterns]}.')
    chosen = value.get("stages") or []
    if not isinstance(chosen, list) or any(s not in stages.STAGES for s in chosen):
        raise ProductError(f"scope.stages: some of {', '.join(stages.STAGES)}.")
    patterns = value.get("branches") or []
    if not isinstance(patterns, list) or len(patterns) > MAX_PATTERNS:
        raise ProductError(f"scope.branches: at most {MAX_PATTERNS} branch names or patterns.")
    for pattern in patterns:
        if not isinstance(pattern, str) or not PATTERN_RE.match(pattern) or ".." in pattern:
            raise ProductError(f"scope.branches: {str(pattern)[:40]!r} is not a branch name or pattern (release/*).")
    return {
        "stages": [s for s in stages.STAGES if s in chosen],
        "branches": list(dict.fromkeys(str(p) for p in patterns)),
    }


def _way(value: Any, current: str | None) -> str:
    """The way of a new product (current None) or of one changed. With PRODUCTS_MODULE_WAY_LOCKED only the
    setting's way is accepted (a product made before the lock keeps its own until changed)."""
    default = settings.products_module_way
    if value is None:
        return current or default
    if value not in WAYS:
        raise ProductError(f"way: {' or '.join(WAYS)}.")
    if settings.products_module_way_locked and value != default and value != current:
        raise ProductError(
            f"The administrator locked how products' modules are added: {default} (PRODUCTS_MODULE_WAY_LOCKED).", 409
        )
    return str(value)


def cleaned(data: Mapping[str, Any], current: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The fields of `data` checked and normalised, merged onto `current` (a change: keys left out are kept).
    Raises ProductError."""
    unknown = sorted(set(data) - set(FIELDS) - {"revision"})
    if unknown:
        raise ProductError(f"Unknown field {unknown[0][:40]!r}. Fields: {', '.join(FIELDS)}.")
    base = dict(current or {})
    values: dict[str, Any] = {}
    if current is None or "name" in data:
        values["name"] = _text(data, "name", NAME_MAX, required=True)
    if "description" in data:
        values["description"] = _text(data, "description", DESCRIPTION_MAX)
    if "logo" in data:
        values["logo"] = clean_logo(data["logo"])
    if current is None or "repository" in data:
        values["repository"] = _repository(data.get("repository"))
    if "path" in data:
        values["path"] = _path(data["path"])
    if current is None or "modules" in data:
        raw = data.get("modules")
        try:
            modules = parse_modules(raw) if isinstance(raw, (str, list)) else []
        except ValueError as error:
            raise ProductError(f"modules: {error}") from None
        if not modules:
            raise ProductError("modules: the technical names of the product's modules, such as crm_plus.")
        values["modules"] = modules
    if current is None or "versions" in data:
        values["versions"] = _versions(data.get("versions"))
    versions = values.get("versions", base.get("versions") or [])
    if "branches" in data or "versions" in values:
        own = data["branches"] if "branches" in data else base.get("branches") or {}
        values["branches"] = _branches({k: v for k, v in (own or {}).items() if k in versions}, versions)
    values["way"] = _way(data.get("way"), base.get("way") if current is not None else None)
    if current is None or "scope" in data:
        values["scope"] = _scope(data.get("scope"))
    return {**base, **values}


# ---------------------------------------------------------------- changing


def _new_id(name: str) -> str:
    base = slug(name)[:36].strip("-") or "product"
    taken = set(storage().all(COLLECTION))
    found, counter = base, 2
    while found in taken:
        found, counter = f"{base[:33].strip('-')}-{counter}", counter + 1
    return found


MANIFEST_EXTRAS = ("name_ar", "summary_ar", "long_description", "long_description_ar", "author", "category", "tags",
                   "licence", "depends", "images", "starter_data", "changelog", "slug")  # fmt: skip
"""Fields only a manifest gives (products/catalog.fields_of)."""


def compose(
    manifest: Mapping[str, Any] | None, manual: Mapping[str, Any], current: Mapping[str, Any]
) -> dict[str, Any]:
    """The product's fields in effect: the manifest's, with those set by hand on top ("manual stays an override")."""
    from_manifest = {k: v for k, v in (manifest or {}).items() if k in FIELDS or k in MANIFEST_EXTRAS}
    found = {**{k: v for k, v in current.items() if k not in FIELDS and k not in MANIFEST_EXTRAS}, **from_manifest,
             **manual}  # fmt: skip
    found.setdefault("way", settings.products_module_way)
    found.setdefault("scope", {"stages": [], "branches": []})
    for key, empty in (("description", ""), ("logo", ""), ("path", ""), ("branches", {})):
        found.setdefault(key, empty)
    return found


def _manual_of(data: Mapping[str, Any], values: Mapping[str, Any]) -> dict[str, Any]:
    return {key: values[key] for key in FIELDS if key in data and data[key] is not None}


def create(data: Mapping[str, Any], user: str, read: Mapping[str, Any] | None = None) -> Document:
    """A new product from `data` (cleaned()), or from its repository's manifest (`read`: what catalog.read found;
    then `data` holds the fields set by hand on top of it). Raises ProductError (409 beyond PRODUCTS_MAX, or a name
    in use)."""
    manifest = (read or {}).get("manifest")
    base = {k: v for k, v in (manifest or {}).items() if k in FIELDS} or None
    values = cleaned(data, base) if base else cleaned(data)
    manual = {**_manual_of(data, values), "way": values["way"],
              "scope": values.get("scope") or {"stages": [], "branches": []}}  # fmt: skip
    with LOCK:
        existing = storage().all(COLLECTION)
        if settings.products_max and len(existing) >= settings.products_max:
            raise ProductError(f"This panel has {settings.products_max} products already (PRODUCTS_MAX).", 409)
        name = str(manual.get("name") or values["name"])
        if any(str(p.get("name", "")).lower() == name.lower() for p in existing.values()):
            raise ProductError(f"A product named {name} exists already.", 409)
        slug_wanted = str((manifest or {}).get("slug") or "")
        if slug_wanted and slug_wanted in existing:
            raise ProductError(f"A product {slug_wanted} exists already.", 409)
        now = round(time.time())
        product: Document = {
            "id": slug_wanted or _new_id(name),
            **compose(manifest, manual, {}),
            "manual": manual,
            "manifest": manifest,
            "checks": dict((read or {}).get("checks") or {}),
            "status": "draft",  # products/status.py: made ready, then made active
            "sales_status": "not_for_sale",
            "read_at": (read or {}).get("read_at"),
            "revision": 1,
            "created_at": now,
            "created_by": user,
            "changed_at": now,
            "changed_by": user,
        }
        storage().put(COLLECTION, product["id"], product)
        return product


def set_pinned_servers(product_id: str, user: str, servers: list[str], revision: Any = None) -> Document:
    """The servers the Product's instances may go on (sales/placement.py; [] = any). Kept beside the fields the
    manifest cannot set, so a re-read never loses it. Raises ProductError."""
    if revision is not None and (not isinstance(revision, int) or isinstance(revision, bool)):
        raise ProductError("revision: the product's revision the change was made from (a whole number).")
    with LOCK:

        def update(found: Document | None) -> Document:
            if found is None:
                raise ProductError("This product does not exist.", 404)
            if revision is not None and int(found.get("revision") or 0) != revision:
                raise ProductError(f"{found['name']} was changed meanwhile. Reload it and try again.", 409)
            return {
                **found,
                "pinned_servers": servers,
                "revision": int(found.get("revision") or 0) + 1,
                "changed_at": round(time.time()),
                "changed_by": user,
            }

        product = storage().change(COLLECTION, product_id, update)
    assert product is not None
    return product


def change(product_id: str, data: Mapping[str, Any], user: str) -> tuple[Document, list[str]]:
    """Change the fields `data` names (the others stay as they are now, whoever changed them); a field sent as null
    on a product read from its repository goes back to the manifest's value. With "revision": only when the product
    is still at that revision (409 otherwise). Returns the product and the fields changed."""
    revision = data.get("revision")
    if revision is not None and (not isinstance(revision, int) or isinstance(revision, bool)):
        raise ProductError("revision: the product's revision the change was made from (a whole number).")
    changed: list[str] = []
    with LOCK:

        def update(found: Document | None) -> Document:
            if found is None:
                raise ProductError("This product does not exist.", 404)
            if revision is not None and int(found.get("revision") or 0) != revision:
                raise ProductError(
                    f"{found['name']} was changed by {found.get('changed_by') or 'someone'} meanwhile. Reload it "
                    "and make your change again.",
                    409,
                )
            sent = {k: v for k, v in data.items() if k != "revision"}
            manifest = found.get("manifest")
            cleared = [k for k, v in sent.items() if v is None and manifest]
            manual = {k: v for k, v in dict(found.get("manual") or _legacy_manual(found)).items() if k not in cleared}
            values = cleaned({k: v for k, v in sent.items() if k not in cleared}, found)
            manual |= _manual_of({k: v for k, v in sent.items() if k not in cleared}, values)
            if "way" in sent and sent["way"] is not None:
                manual["way"] = values["way"]
            after = compose(manifest, manual, found)
            if after["name"].lower() != str(found["name"]).lower() and any(
                str(p.get("name", "")).lower() == after["name"].lower()
                for key, p in storage().all(COLLECTION).items()
                if key != product_id
            ):
                raise ProductError(f"A product named {after['name']} exists already.", 409)
            changed[:] = sorted(key for key in FIELDS if after.get(key) != found.get(key)) + sorted(
                f"{k} (back to the manifest)" for k in cleared
            )
            if not changed:
                return found
            return {
                **after,
                "manual": manual,
                "revision": int(found.get("revision") or 0) + 1,
                "changed_at": round(time.time()),
                "changed_by": user,
            }

        product = storage().change(COLLECTION, product_id, update)
    assert product is not None
    return product, changed


def _legacy_manual(found: Mapping[str, Any]) -> dict[str, Any]:
    """A product made by hand before manifests: everything it has was set by hand."""
    return {key: found[key] for key in FIELDS if key in found}


def refresh(product_id: str, user: str) -> tuple[Document, list[str]]:
    """Read the product's repository again (catalog.read: every version branch downloaded and checked), keep what
    it found, and add the starter data it offers. The download runs without holding the product, and what it found
    is put in one atomic change: an edit made meanwhile stays. Returns the product and warnings."""
    from . import catalog

    product = get(product_id)
    if product is None:
        raise ProductError("This product does not exist.", 404)
    found = catalog.read(product, [str(p["id"]) for p in all_products()])
    with LOCK:

        def update(current: Document | None) -> Document:
            if current is None:
                raise ProductError("This product was deleted meanwhile.", 404)
            manifest = found["manifest"] or current.get("manifest")
            manual = dict(current.get("manual") or _legacy_manual(current))
            return {
                **compose(manifest, manual, current),
                "manual": manual,
                "manifest": manifest,
                "checks": found["checks"],
                "read_at": found["read_at"],
                "read_by": user,
            }

        stored = storage().change(COLLECTION, product_id, update)
    assert stored is not None
    warnings = catalog.import_starter_data(stored, user)
    return stored, warnings


def create_demo_instance(product_id: str, *, request_id: str, user: str) -> str:
    """A demo instance of the Product for a booked demo (products/demo.py; asked by sales/products_hook.py): its
    name. Raises ValueError with a sentence for people."""
    from .demo import create_demo_instance as create

    return create(product_id, request_id=request_id, user=user)


def check_of(product: Mapping[str, Any], version: str) -> dict[str, Any] | None:
    found = (product.get("checks") or {}).get(version)
    return found if isinstance(found, dict) else None


def check_refusal(product: Mapping[str, Any], version: str, stage: str) -> tuple[str | None, str | None]:
    """(refusal, warning) of adding the product to a branch of `stage` running `version`, by its "Checked" status:
    a version whose checks failed (or that was never checked) is refused in production while
    PRODUCTS_CHECKS_BLOCK_PRODUCTION is on, and only warned about elsewhere."""
    found = check_of(product, version)
    status = found["status"] if found else "unchecked"
    if status in ("passed", "warning"):
        return None, (f"{product['name']} {version}: checked with warnings." if status == "warning" else None)
    what = "failed its checks" if status == "failed" else "has not been checked (Refresh reads and checks it)"
    if stage == stages.PRODUCTION and settings.products_checks_block_production:
        return (
            f"{product['name']} {version} {what}; it cannot be added to production (PRODUCTS_CHECKS_BLOCK_PRODUCTION).",
            None,
        )
    return None, f"{product['name']} {version} {what}."


def remove(product_id: str, hide: Callable[[Mapping[str, str]], bool] | None = None) -> None:
    """Delete a product that no branch uses (409 otherwise: remove it from those branches first)."""
    with LOCK:
        product = get(product_id)
        if product is None:
            raise ProductError("This product does not exist.", 404)
        used = users_of(product_id)
        if used:
            shown = [u for u in used if not (hide and hide(u))]  # `hide`: where the caller may not look
            where = ", ".join(f"{u['project']} {u['branch']}" for u in shown[:5]) or "branches you cannot open"
            raise ProductError(f"{product['name']} is used by {len(used)} branch(es) ({where}). Remove it there first.",
                               409)  # fmt: skip
        storage().delete(COLLECTION, product_id)


def set_branch_products(
    project_id: str,
    branch: str,
    wanted: list[str] | Callable[[list[str]], list[str]],
    user: str,
    check: Callable[[Mapping[str, Any], list[str]], None] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    """Set the products of a project's branch: `wanted` is the new list, or a function of the current one (add or
    remove one without losing another change made at the same moment). `check(project, ids)` may raise to refuse.
    Returns (the new list, ids added, ids removed)."""
    from sudoo import projects  # late: projects/ imports instances/, which import this package's users

    result: list[tuple[list[str], list[str], list[str]]] = []
    with LOCK:

        def update(project: Document) -> Document:
            found = dict(project.get("branches") or {})
            entry = dict(found.get(branch) or {})
            before = of_branch(project, branch)
            after = list(dict.fromkeys(wanted(before) if callable(wanted) else wanted))
            unknown = [product_id for product_id in after if get(product_id) is None and product_id not in before]
            if unknown:
                raise ProductError(f"There is no product {unknown[0][:40]!r}.", 404)
            if check is not None:
                check(project, [product_id for product_id in after if product_id not in before])
            result.append((after, [p for p in after if p not in before], [p for p in before if p not in after]))
            if after == before:
                return project
            if after:
                entry["products"] = after
            else:
                entry.pop("products", None)
            entry |= {"products_changed_by": user, "products_changed_at": round(time.time())}
            found[branch] = entry
            project["branches"] = found
            return project

        projects.change(project_id, update)
    return result[-1]


def resource_fields(product: Mapping[str, Any]) -> dict[str, Any]:
    from . import status

    """The product as the API shows it (without links): the fields in effect, what the manifest adds, which fields
    were set by hand ("overrides"), and each version's checks."""
    versions = list(product.get("versions") or [])
    images = (product.get("manifest") or {}).get("images") or {}
    base = f"/api/v1/products/{product['id']}/assets"
    logo = product.get("logo") or (f"{base}/logo" if images.get("logo") else "")
    checks = {
        version: {
            "status": found.get("status", "unchecked"),
            "branch": found.get("branch") or repository_branch(product, version),
            "commit": found.get("commit") or "",
            "at": found.get("at"),
            "checks": list(found.get("checks") or []),
        }
        for version, found in ((v, check_of(product, v) or {}) for v in versions)
    }
    return {
        "id": product["id"],
        "name": product["name"],
        "name_ar": product.get("name_ar") or "",
        "description": product.get("description") or "",
        "summary_ar": product.get("summary_ar") or "",
        "long_description": product.get("long_description") or "",
        "long_description_ar": product.get("long_description_ar") or "",
        "author": dict(product.get("author") or {}),
        "category": product.get("category") or "",
        "tags": list(product.get("tags") or []),
        "licence": product.get("licence") or "",
        "depends": dict(product.get("depends") or {"products": [], "odoo": []}),
        "starter_data": [f"{product['id']}-{item['id']}"[:40].strip("-") for item in product.get("starter_data") or []],
        "logo": logo,
        "banner": f"{base}/banner" if images.get("banner") else "",
        "screenshots": [f"{base}/screenshot/{i}" for i in range(len(images.get("screenshots") or []))],
        "repository": {"full_name": product["repository"], "url": address(product)},
        "path": product.get("path") or "",
        "modules": list(product.get("modules") or []),
        "versions": versions,
        "branches": {version: repository_branch(product, version) for version in versions},
        "own_branches": dict((product.get("manual") or product).get("branches") or {}),
        "way": product.get("way") or "linked",
        "scope": product.get("scope") or {"stages": [], "branches": []},
        "pinned_servers": list(product.get("pinned_servers") or []),
        "from_manifest": bool(product.get("manifest")),
        "overrides": (
            sorted(k for k in (product.get("manual") or {}) if k not in ("way", "scope", "repository"))
            if product.get("manifest")
            else []
        ),
        "checks": checks,
        "checked": _overall(checks),
        "status": status.lifecycle(product),
        "sales_status": status.sales(product),
        "pricing": product.get("pricing"),
        "history": list(product.get("history") or [])[-20:],
        "read_at": product.get("read_at"),
        "revision": int(product.get("revision") or 0),
        "created_at": product.get("created_at"),
        "created_by": product.get("created_by"),
        "changed_at": product.get("changed_at"),
        "changed_by": product.get("changed_by"),
    }


def _overall(checks: Mapping[str, Mapping[str, Any]]) -> str:
    """One word for every version: failed, unchecked, warning or passed (the worst of them)."""
    found = {c.get("status", "unchecked") for c in checks.values()}
    return next((s for s in ("failed", "unchecked", "warning", "passed") if s in found), "unchecked")
