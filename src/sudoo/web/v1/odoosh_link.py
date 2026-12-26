"""Upload links for a client's Odoo.sh backup (projects/odoosh_link.py).

For the members who run the move (projects.move and instances.restore in the branch):

    POST   /api/v1/projects/<id>/odoosh-move/<move>/links              {"branch"}: make a link -> 201 with the link and
                                                            its code, shown this once ("path": the page that takes it;
                                                            the code goes after "#" so it never reaches a server log)
    GET    /api/v1/projects/<id>/odoosh-move/<move>/links              the links of the move, newest first
    DELETE /api/v1/projects/<id>/odoosh-move/<move>/links/<link>       revoke an open link
    POST   /api/v1/projects/<id>/odoosh-move/<move>/links/<link>/attach  attach the received file to the branch

For the client, with no account. The code is sent in the X-Upload-Code header (never in the address, so no log of an
address holds it); every answer for a wrong, ended or unknown code is the same 404:

    POST   /api/v1/odoosh-upload/open               what the link is for: branch, Odoo version, limits
    POST   /api/v1/odoosh-upload/files              {"file_name", "size"}: start the one upload
    PUT    /api/v1/odoosh-upload/files/<upload>?offset=   one piece (application/octet-stream)
    POST   /api/v1/odoosh-upload/finish             check the file and close the link (single use)

Answers carry X-Robots-Tag: noindex. The client's page can do nothing else, and starts no import.
"""

from __future__ import annotations

import re
from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g, request

from sudoo import projects
from sudoo.config import settings
from sudoo.instances import imports
from sudoo.limits import limiter
from sudoo.projects import access
from sudoo.projects import odoosh_link as links
from sudoo.projects import odoosh_move as move

from .. import validation as check
from ..security import client_ip, log, refuse_support
from .odoosh_move import PERMISSION, _move_project
from .projects import _branch, _refuse_unless
from .responses import iso, no_content, ok

blueprint = Blueprint("odoosh_link", __name__)
PAGE = "/odoosh-upload"


def _shown(doc: dict[str, Any]) -> dict[str, Any]:
    shown = links.public(doc)
    for key in ("created", "expires"):
        shown[key] = iso(shown[key]) if shown.get(key) else None
    return shown


def _refuse(error: links.LinkError) -> NoReturn:
    log("odoo.sh upload link refused", detail=error.message[:300], ok=False)
    abort(error.status, error.message)


def _move(project_id: str, move_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    project = _move_project(project_id)
    found = move.get(move_id)
    if found is None or found.get("project") != project_id:
        abort(404, "There is no such move.")
    return project, found


def _branch_of(project: dict[str, Any], branch: str) -> None:
    if not access.sees_branch(g.user, project, branch):
        abort(404, "This project has no such branch in the move.")
    _refuse_unless(PERMISSION, project, f"ask for the Odoo.sh file of {branch}", branch)


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/links")
def make(project_id: str, move_id: str) -> Response:
    project, _found = _move(project_id, move_id)
    refuse_support(f"make an Odoo.sh upload link in {project_id}")
    branch = _branch(check.text(check.body(), "branch", max_length=255))
    _branch_of(project, branch)
    try:
        link, code = links.make(move_id, branch, g.user["name"])
    except links.LinkError as error:
        _refuse(error)
    log("odoo.sh upload link made", detail=f"{project_id} {branch}")
    return ok({**_shown(link), "code": code, "path": PAGE}, status=201)


@blueprint.get("/projects/<project_id>/odoosh-move/<move_id>/links")
def list_links(project_id: str, move_id: str) -> Response:
    project, _found = _move(project_id, move_id)
    return ok([_shown(d) for d in links.of_move(move_id) if access.sees_branch(g.user, project, str(d["branch"]))])


def _link(project_id: str, move_id: str, link_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    project, _found = _move(project_id, move_id)
    doc = links.get(link_id)
    if doc is None or doc["move"] != move_id or not access.sees_branch(g.user, project, str(doc["branch"])):
        abort(404, "There is no such link.")
    return project, doc


@blueprint.delete("/projects/<project_id>/odoosh-move/<move_id>/links/<link_id>")
def revoke(project_id: str, move_id: str, link_id: str) -> Response:
    project, doc = _link(project_id, move_id, link_id)
    _refuse_unless(PERMISSION, project, "revoke an upload link", str(doc["branch"]))
    try:
        links.revoke(link_id, g.user["name"])
    except links.LinkError as error:
        _refuse(error)
    log("odoo.sh upload link revoked", detail=f"{project_id} {doc['branch']}")
    return no_content()


@blueprint.post("/projects/<project_id>/odoosh-move/<move_id>/links/<link_id>/attach")
def attach(project_id: str, move_id: str, link_id: str) -> Response:
    project, doc = _link(project_id, move_id, link_id)
    _refuse_unless(PERMISSION, project, "attach a received Odoo.sh file", str(doc["branch"]))
    try:
        links.attach(link_id, g.user["name"])
    except links.LinkError as error:
        _refuse(error)
    from .odoosh_move import _resource

    return ok(_resource(move.get(move_id) or {}, project))


# ---------------------------------------------------------------- the client (no account)


def _code() -> str:
    return request.headers.get("X-Upload-Code", "")[:80]


def _open() -> dict[str, Any]:
    """The open link of the request's code; the same 404 for anything else. Wrong codes are counted per address."""
    address = client_ip()
    try:
        return links.resolve(_code(), address)
    except links.LinkError as error:
        wrong = limiter().hit(f"odoosh-link-wrong:{address}", settings.odoosh_client_link_failures_per_minute)
        if not wrong.allowed:
            abort(429, f"Too many tries. Try again in {wrong.reset_seconds} seconds.")
        abort(error.status, error.message)


def _quiet(response: Response) -> Response:
    response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    return response


@blueprint.after_request
def _noindex(response: Response) -> Response:
    if request.path.startswith("/api/v1/odoosh-upload/"):
        _quiet(response)
    return response


@blueprint.post("/odoosh-upload/open")
def client_open() -> Response:
    doc = _open()
    links._audit(doc, "opened", f"address {client_ip()}")
    return ok(links.info(doc))


@blueprint.post("/odoosh-upload/files")
def client_start() -> Response:
    doc = _open()
    data = check.body()
    size = data.get("size")
    if not isinstance(size, int) or isinstance(size, bool):
        abort(400, "The field 'size' must be a whole number of bytes.")
    try:
        meta = links.start_upload(doc, check.text(data, "file_name", max_length=255), size, client_ip())
    except imports.ImportProblem as problem:
        abort(413 if size > imports.max_bytes() else 400, str(problem))
    except links.LinkError as error:
        abort(error.status, error.message)
    return ok(imports.public(meta), status=201)


@blueprint.put("/odoosh-upload/files/<upload_id>")
def client_piece(upload_id: str) -> Response:
    doc = _open()
    try:
        meta = links.upload_of(doc, upload_id)
    except links.LinkError as error:
        abort(error.status, error.message)
    if request.mimetype != "application/octet-stream":
        abort(415, "Send the piece as application/octet-stream.")
    raw = request.args.get("offset", "")
    if not re.fullmatch(r"[0-9]{1,15}", raw):
        abort(400, "'offset' must be a whole number.")
    try:
        meta = imports.append(meta, int(raw), request.get_data(cache=False))
    except imports.ImportProblem as problem:
        current = links.upload_of(doc, upload_id)
        return ok({"detail": str(problem)}, status=409, meta={"received": current["received"]})
    return ok(imports.public(meta))


@blueprint.post("/odoosh-upload/finish")
def client_finish() -> Response:
    doc = _open()
    try:
        done = links.finish(doc, client_ip())
    except imports.ImportProblem as problem:
        links._audit(doc, "file refused", f"address {client_ip()}", ok=False, detail=str(problem))
        abort(400, str(problem))
    except links.LinkError as error:
        abort(error.status, error.message)
    return ok({"received": True, "file": done["file"]})


# ---------------------------------------------------------------- the list across projects


@blueprint.get("/odoosh-moves")
def overview() -> Response:
    """Every branch of every move in the projects where the caller has projects.move (and sees the branch), with who
    each waits for. ?state= ?project= filter; ?format=csv|xlsx downloads the same rows."""
    from sudoo.core import audit, xlsx

    chosen = check.one_of(
        request.args.get("format", "json"), ("json", "csv", "xlsx"), 'format is "json", "csv" or "xlsx".'
    )
    state = request.args.get("state", "")[:20] or None
    only = request.args.get("project", "")[:64] or None
    rows = [
        r
        for r in move.overview(lambda p: access.allowed(g.user, "projects.move", p), state, only)
        if access.sees_branch(g.user, projects.get(r["project"]) or {}, r["branch"])
    ]
    if chosen == "json":
        return ok([{**r, "updated": iso(r["updated"]) if r.get("updated") else None} for r in rows])
    table = [
        [r["project"], r["move"], r["state"], r["branch"], r["stage"], r["branch_state"], r["waiting_on"],
         str(iso(r["updated"]) if r.get("updated") else "")]
        for r in rows
    ]  # fmt: skip
    log("odoo.sh moves exported", detail=f"{chosen}, {len(rows)} rows")
    if chosen == "xlsx":
        body = xlsx.workbook(
            "Odoo.sh moves", [list(move.OVERVIEW_COLUMNS), *table], widths=[20, 14, 12, 24, 14, 16, 12, 24]
        )
        response = Response(body, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    else:
        import csv
        import io

        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\r\n")
        writer.writerow(move.OVERVIEW_COLUMNS)
        for row in table:
            writer.writerow([audit._safe_cell(value) for value in row])
        response = Response(("\ufeff" + out.getvalue()).encode(), mimetype="text/csv; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="odoosh-moves.{chosen}"'
    return response
