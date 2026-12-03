"""A person's profile picture (account_pictures.py), modelled on a project's icon (web/v1/projects.py).

    GET    /api/v1/accounts/<name>/picture   the picture of an account (any signed-in caller; 404 without one or while
                                             ACCOUNT_PICTURES is off)
    PUT    /api/v1/accounts/me/picture       your own picture, as application/octet-stream: PNG, JPEG, WebP or SVG;
                                             the limits are ACCOUNT_PICTURE_MAX_KB, ACCOUNT_PICTURE_MIN_PX and
                                             ACCOUNT_PICTURE_MAX_PX (GET /api/v1/accounts/me/picture/limits)
    DELETE /api/v1/accounts/me/picture       back to the initials -> 204
    DELETE /api/v1/accounts/<name>/picture   remove another person's picture (administrators who manage accounts;
                                             audit-logged) -> 204. Nobody sets another person's picture.

Every answer that lists people carries `picture_url` (the picture's address, or null).
"""

from __future__ import annotations

from flask import Blueprint, Response, abort, g, request

from sudoo import account_pictures as pictures
from sudoo import accounts
from sudoo.projects import access

from .. import validation as check
from ..security import can, log
from .responses import no_content, ok

blueprint = Blueprint("account_pictures", __name__)

OFF = "Profile pictures are turned off on this panel."


def _on() -> None:
    if not pictures.enabled():
        abort(404, OFF)


@blueprint.get("/accounts/me/picture/limits")
def limits() -> Response:
    mine = g.user["name"]
    return ok({**pictures.limits(), "picture_url": pictures.address(mine), "picture": pictures.details(mine)})


@blueprint.get("/accounts/<name>/picture")
def read(name: str) -> Response:
    _on()
    if name == "me":
        name = g.user["name"]
    check.username(name)
    found = pictures.get(name) if accounts.get(name) else None
    if found is None:
        abort(404, "This person has no picture.")
    data, media_type, _ = found
    response = Response(data, mimetype=media_type)
    response.headers["Cache-Control"] = "private, max-age=86400"
    return response  # security.py adds nosniff, and for SVG a policy that runs and loads nothing


@blueprint.put("/accounts/me/picture")
def upload() -> Response:
    _on()
    if access.is_client(g.user):
        log("refused: change a profile picture", ok=False, detail="client account")
        abort(403, "Client accounts have no profile picture.")
    if request.mimetype != "application/octet-stream":
        abort(415, "Send the picture itself, as application/octet-stream.")
    name = g.user["name"]
    try:
        saved = pictures.save(name, request.get_data(cache=False), name)
    except ValueError as error:
        abort(400, str(error))
    log("profile picture changed", detail=f"{name}: {saved['media_type']}, {saved['digest']}")
    return ok({"picture_url": pictures.address(name), "picture": pictures.details(name)})


@blueprint.delete("/accounts/<name>/picture")
def remove(name: str) -> Response:
    if name == "me":
        name = g.user["name"]
    check.username(name)
    account = accounts.get(name)
    if account is None:
        abort(404, "No such account.")
    if name != g.user["name"]:
        if not can("accounts.manage"):
            log("refused: remove another person's picture", ok=False, detail=name)
            abort(403, "Only an administrator removes another person's picture.")
        if account.get("role") == "super_admin" and g.user["role"] != "super_admin":
            abort(403, "Only a super admin can manage super admin accounts.")
    if not pictures.remove(name):
        abort(404, "This person has no picture.")
    log("profile picture removed", detail=f"{name}, by {g.user['name']}")
    return no_content()
