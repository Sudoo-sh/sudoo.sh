"""Import database: upload an Odoo dump in pieces and put it into an instance (instances/imports.py).

    POST   /api/v1/instances/<name>/imports                 {"file_name", "size"} -> 201: the upload
                                                            {"id", "file_name", "format", "size", "received",
                                                            "complete", "chunk_size"}
    GET    /api/v1/instances/<name>/imports/<id>            the upload: how much arrived (to continue after a lost
                                                            connection)
    PUT    /api/v1/instances/<name>/imports/<id>?offset=    the next piece, as application/octet-stream (at most
                                                            imports.CHUNK_MAX); 409 with meta.received when the
                                                            offset is not where the upload stands
    DELETE /api/v1/instances/<name>/imports/<id>            cancel -> 204
    POST   /api/v1/instances/<name>/imports/<id>/restore    {"neutralize": true|false, "confirm_production": true,
                                                            "confirm_stage": "production"} -> 202: the job

All need instances.restore in the instance, and an upload belongs to the person who started it. The file is checked
before the job starts (zip slip, dump.sql, a manifest of another major Odoo version: 400). "neutralize" is true by
default outside production, false in production (where the dump usually is the production data itself).
Production also needs "confirm_production": true and "confirm_stage": "production" (typed); its current state is
backed up first, as before every import.

An ERPNext instance takes the files of `bench backup --with-files` (instances/site_import.py): each is an upload of its
own, and "format" says which part it is. The restore is asked of the database's upload, with the others beside it:

                                                            {"uploads": ["<id>", ...], "accept_missing": true,
                                                            "confirm_production": true, "confirm_stage": "production"}
                                                            409 with "code": "incomplete_backup" and "missing": [...]
                                                            when the backup is without its encryption key or its
                                                            files, unless "accept_missing" is true

Outside production its data is always made safe as a copy of production, so "neutralize" is refused.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from flask import Blueprint, Response, abort, g, request

from sudoo import frameworks
from sudoo.core import jobs
from sudoo.instances import imports, site_import, stages, store
from sudoo.limits import quotas

from .. import validation as check
from ..security import log, require
from .instances import _accepted, admit_start, existing
from .responses import no_content, ok
from .responses import problem as problem_response

blueprint = Blueprint("imports", __name__)


def _upload(name: str, upload_id: str) -> dict[str, Any]:
    found = imports.get(upload_id, name, g.user["name"])
    if found is None:
        abort(404, "This upload does not exist (any more). Upload the file again.")
    return found


@blueprint.post("/instances/<name>/imports")
@require("instances.restore")
def start(name: str) -> Response:
    existing(name)
    data = check.body()
    file_name = check.text(data, "file_name", max_length=255)
    size = data.get("size")
    if not isinstance(size, int) or isinstance(size, bool):
        abort(400, "The field 'size' must be a whole number of bytes.")
    try:
        meta = imports.start(name, g.user["name"], file_name, size)
    except imports.ImportProblem as problem:
        abort(413 if size > imports.max_bytes() else 400, str(problem))
    log("database import upload started", instance=name, detail=f"{file_name} ({size} bytes)")
    return ok(imports.public(meta), status=201)


@blueprint.get("/instances/<name>/imports/<upload_id>")
@require("instances.restore")
def status(name: str, upload_id: str) -> Response:
    return ok(imports.public(_upload(existing(name), upload_id)))


@blueprint.put("/instances/<name>/imports/<upload_id>")
@require("instances.restore")
def piece(name: str, upload_id: str) -> Response:
    meta = _upload(existing(name), upload_id)
    if request.mimetype != "application/octet-stream":
        abort(415, "Send the piece as application/octet-stream.")
    raw = request.args.get("offset", "")
    if not re.fullmatch(r"[0-9]{1,15}", raw):
        abort(400, "'offset' must be a whole number.")
    offset = int(raw)
    try:
        meta = imports.append(meta, offset, request.get_data(cache=False))
    except imports.ImportProblem as problem:
        current = imports.get(upload_id, name, g.user["name"]) or meta
        return ok({"detail": str(problem)}, status=409, meta={"received": current["received"]})
    return ok(imports.public(meta))


@blueprint.delete("/instances/<name>/imports/<upload_id>")
@require("instances.restore")
def cancel(name: str, upload_id: str) -> Response:
    _upload(existing(name), upload_id)
    imports.remove(upload_id)
    return no_content()


@blueprint.post("/instances/<name>/imports/<upload_id>/restore")
@require("instances.restore")
def restore(name: str, upload_id: str) -> Response:
    meta = _upload(existing(name), upload_id)
    data = check.body()
    env = store.read_env(name)
    production = stages.is_production(env)
    several = site_import.possible(name)
    if production and (
        check.flag(data, "confirm_production") is not True
        or check.text(data, "confirm_stage", max_length=20) != stages.PRODUCTION
    ):
        log("database import refused (production not confirmed)", instance=name, ok=False)
        abort(400, 'This is a production instance: confirm, and type "production", to replace its database.')
    if several:
        return _restore_site(name, meta, data, production)
    neutralize = check.flag(data, "neutralize", default=not production)
    try:
        imports.check_file(meta, env["ODOO_VERSION"])
    except imports.ImportProblem as problem:
        log("database import refused", instance=name, ok=False, detail=str(problem))
        abort(400, str(problem))
    with quotas.LOCK:  # from the limit check until the job is registered (it holds the instance's slot from then on)
        admit_start(name, f"database import into {name} refused (running instances)")
        job = jobs.start(
            name,
            "Import a database",
            "restore",
            imports.import_database,
            name,
            upload_id,
            g.user["name"],
            bool(neutralize),
            user=g.user["name"],
            holds_slot=True,
        )
    log(
        "database import started" + (" (production)" if production else ""),
        instance=name,
        detail=f"{meta['file_name']}, neutralise: {'yes' if neutralize else 'no'}",
    )
    return _accepted(job)


UPLOADS_MOST = 10  # a backup has a few parts; no framework has more


def _restore_site(name: str, meta: Mapping[str, Any], data: Mapping[str, Any], production: bool) -> Response:
    if "neutralize" in data:
        abort(400, "'neutralize' is no choice here: outside production the data is always made safe.")
    others = data.get("uploads", [])
    if not isinstance(others, list) or len(others) > UPLOADS_MOST or not all(isinstance(one, str) for one in others):
        abort(400, "The field 'uploads' must be a list of the other uploads.")
    if refused := site_import.problem(name):
        abort(409, refused)
    uploads: dict[str, str] = {}
    for found in (meta, *(_upload(name, one) for one in others)):
        part = str(found["format"])
        if part in uploads and uploads[part] != found["id"]:
            abort(400, f"The same part of the backup was given twice: {found['file_name']}.")
        uploads[part] = str(found["id"])
    try:
        files = site_import.files_of(name, uploads, g.user["name"])
        missing = frameworks.of(name).import_missing(files, stages.of(store.read_env(name)))
    except imports.ImportProblem as problem:
        log("import refused", instance=name, ok=False, detail=str(problem))
        abort(400, str(problem))
    if missing and check.flag(data, "accept_missing") is not True:
        # the code is for the web app, which shows what is missing and asks whether to go on
        said = [{"code": one.code, "text": one.text} for one in missing]
        abort(
            problem_response(409, " ".join(one.text for one in missing), {"code": "incomplete_backup", "missing": said})
        )
    with quotas.LOCK:  # as above
        admit_start(name, f"import into {name} refused (running instances)")
        job = jobs.start(
            name,
            "Import a database",
            "restore",
            site_import.import_site,
            name,
            uploads,
            g.user["name"],
            production,
            user=g.user["name"],
            holds_slot=True,
        )
    log(
        "import started" + (" (production)" if production else ""),
        instance=name,
        detail=f"{meta['file_name']} with {len(uploads) - 1} more" + (", incomplete" if missing else ""),
    )
    return _accepted(job)
