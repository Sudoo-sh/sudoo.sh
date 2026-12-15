"""The interface layout (ui_layout.py): presentation rules for everyone or chosen roles, never a right.

    GET    /api/v1/ui-layout                       the rules that apply to the signed-in person's role:
                                                   {"version", "rules", "enabled"}; ETag, so an unchanged layout
                                                   answers 304 (everyone signed in, clients too)
    GET    /api/v1/ui-layout/document              the whole layout {"version", "updated_by", "updated_at",
                                                   "rules"}; meta: "protected", "unhideable", "actions", "roles",
                                                   "name_max", "max_bytes", "import_confirm" (ui.customise)
    PUT    /api/v1/ui-layout                       {"version", "rules"}: a new version, refused with 409 when someone
                                                   saved meanwhile; rules on protected parts are dropped and listed in
                                                   meta "dropped" (ui.customise)
    DELETE /api/v1/ui-layout                       back to the default (no rules), as a new version (ui.customise)
    GET    /api/v1/ui-layout/versions              the versions kept, newest first (ui.customise)
    POST   /api/v1/ui-layout/versions/<n>/revert   version n's rules as a new version; 404 when no longer kept
    GET    /api/v1/ui-layout/export                the layout as a JSON file (ui.customise)
    POST   /api/v1/ui-layout/import                {"document", "dry_run"}: dry_run true previews {"rules", "dropped"}
                                                   and changes nothing; otherwise applies it as a new version, after
                                                   "Confirm it's you" while UI_CUSTOMISATION_IMPORT_CONFIRM is on
                                                   (ui.customise)

Every change is in the audit log with the targets and roles it touched (never the new names). The right to these
endpoints comes from roles.py (ui.customise); with UI_CUSTOMISATION off nobody holds it and GET /ui-layout answers no
rules.
"""

from __future__ import annotations

import json
import time
from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g, request

from sudoo import roles, ui_layout
from sudoo.config import settings

from .. import credential_gate
from .. import validation as check
from ..security import log, require
from .responses import ok

blueprint = Blueprint("ui_layout", __name__)


def _meta() -> dict[str, Any]:
    return {
        "protected": sorted(ui_layout.PROTECTED),
        "unhideable": sorted(ui_layout.UNHIDEABLE),
        "actions": list(ui_layout.ACTIONS),
        "roles": list(roles.ROLES),
        "name_max": int(settings.ui_customisation_name_max),
        "max_bytes": ui_layout.max_bytes(),
        "import_confirm": bool(settings.ui_customisation_import_confirm),
    }


def _touched(rules: list[dict[str, Any]]) -> str:
    """What a change touched, for the audit log: targets, actions and roles only."""
    parts = [
        f"{r['action']} {r['target']} ({r['roles'] if r['roles'] == ui_layout.EVERYONE else ','.join(r['roles'])})"
        for r in rules
    ]
    return "; ".join(parts) or "no rules"


def _failed(error: ui_layout.LayoutError) -> NoReturn:
    status = 409 if isinstance(error, ui_layout.Conflict) else 413 if isinstance(error, ui_layout.TooLarge) else 400
    abort(status, str(error))


def _limit_body() -> None:
    if (request.content_length or 0) > ui_layout.max_bytes() * 2 + 1024:
        abort(413, f"The interface layout may take at most {settings.ui_customisation_max_kb} KB.")


@blueprint.get("/ui-layout")
def read_mine() -> Response:
    answer = ui_layout.for_role(str(g.user["role"]))
    tag = f'"{answer["version"]}-{g.user["role"]}-{int(answer["enabled"])}"'
    response = Response(status=304) if request.headers.get("If-None-Match") == tag else ok(answer)
    response.headers["ETag"] = tag
    response.headers["Cache-Control"] = "private, no-cache"
    return response


@blueprint.get("/ui-layout/document")
@require(ui_layout.PERMISSION)
def read_document() -> Response:
    return ok(ui_layout.current(), meta=_meta())


@blueprint.put("/ui-layout")
@require(ui_layout.PERMISSION)
def save() -> Response:
    _limit_body()
    data = check.body()
    expected = data.get("version")
    if isinstance(expected, bool) or not isinstance(expected, int):
        abort(400, "Send the version the changes were made on.")
    try:
        saved, dropped = ui_layout.save(data.get("rules"), by=str(g.user["name"]), expected=expected)
    except ui_layout.LayoutError as error:
        _failed(error)
    log("interface layout saved", detail=f"version {saved['version']}: {_touched(saved['rules'])}", whole=True)
    return ok(saved, meta={**_meta(), "dropped": dropped})


@blueprint.delete("/ui-layout")
@require(ui_layout.PERMISSION)
def reset() -> Response:
    saved = ui_layout.reset(by=str(g.user["name"]))
    log("interface layout reset", detail=f"version {saved['version']}")
    return ok(saved, meta=_meta())


@blueprint.get("/ui-layout/versions")
@require(ui_layout.PERMISSION)
def list_versions() -> Response:
    return ok(ui_layout.versions())


@blueprint.post("/ui-layout/versions/<int:version>/revert")
@require(ui_layout.PERMISSION)
def revert(version: int) -> Response:
    try:
        saved = ui_layout.revert(version, by=str(g.user["name"]))
    except LookupError as error:
        abort(404, str(error))
    log("interface layout reverted", detail=f"to version {version}, now version {saved['version']}")
    return ok(saved, meta=_meta())


@blueprint.get("/ui-layout/export")
@require(ui_layout.PERMISSION)
def export() -> Response:
    exported = ui_layout.export()
    log("interface layout exported", detail=f"version {exported['version']}")
    response = Response(json.dumps(exported, ensure_ascii=False, indent=2), mimetype="application/json")
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    response.headers["Content-Disposition"] = f'attachment; filename="sudoo-interface-layout-{stamp}.json"'
    response.headers["Cache-Control"] = "no-store"
    return response


@blueprint.post("/ui-layout/import")
@require(ui_layout.PERMISSION)
def import_layout() -> Response:
    _limit_body()
    data = check.body()
    document = data.get("document")
    try:
        rules, dropped = ui_layout.read_import(document)  # a bad file is refused before any confirmation
    except ui_layout.LayoutError as error:
        _failed(error)
    if check.flag(data, "dry_run"):
        return ok({"rules": rules, "dropped": dropped})
    if settings.ui_customisation_import_confirm:
        credential_gate.confirmed("interface layout import", None, data)
    try:
        saved, dropped = ui_layout.apply_import(document, by=str(g.user["name"]))
    except ui_layout.LayoutError as error:
        _failed(error)
    log("interface layout imported", detail=f"version {saved['version']}: {_touched(saved['rules'])}", whole=True)
    return ok(saved, meta={**_meta(), "dropped": dropped})
