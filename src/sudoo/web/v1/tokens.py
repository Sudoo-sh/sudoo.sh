"""API tokens.

    GET    /api/v1/tokens         tokens (never their secrets)
    POST   /api/v1/tokens         create: {"name", "scope", "mcp"?}; token and signing secret in this answer only -> 201
                                  ("mcp": true also lets it in at /mcp, there without a signature)
    DELETE /api/v1/tokens/<id>    revoke -> 204

A "write" token acts as an administrator, a "read" token as a viewer, an "instances" token as a connected app
(roles.py; it may call only security.CONNECTED_APP_ENDPOINTS), a "developer" token as a developer token (only
security.DEVELOPER_ENDPOINTS).

A token that creates a token gives it its own owner (the account behind it), so the new token acts for that account
and follows its role; a token whose account no longer exists cannot create one.

A person in the web app creates or revokes a token inside the "Confirm it's you" window of the session (POST
/api/v1/session/confirm; without it: 403 "confirm_required"). An API token with tokens.manage is not a person and is not
asked; an account that signs in without a password has no way to confirm here and is not asked either.
"""

from __future__ import annotations

from flask import Blueprint, Response, abort, g, session

from sudoo import accounts, api_tokens
from sudoo.projects import access

from .. import credential_gate, grant_gate
from .. import validation as check
from ..security import log, require
from .responses import PREFIX, created, no_content, ok

blueprint = Blueprint("tokens", __name__)


@blueprint.get("/tokens")
@require("tokens.manage")
def list_tokens() -> Response:
    return ok(api_tokens.all_tokens())


def confirmed(what: str) -> None:
    """A person in a browser session needs the confirmation window; an API token (not a person) is not asked."""
    user = g.user["name"]
    if g.user.get("token_id") or user.startswith("api:") or not session.get("csrf"):
        return
    account = accounts.get(user)
    if account and account.get("hash"):
        credential_gate.confirmed(what, None, check.body(), password_sign_in=False)


@blueprint.post("/tokens")
@require("tokens.manage")
def create_token() -> Response:
    data = check.body()
    confirmed("API token creation")
    name = check.text(data, "name", max_length=40)
    scope = check.one_of(
        check.text(data, "scope"),
        api_tokens.SCOPES,
        "Choose the scope read, instances, developer, write, orders.write, support.ask or support.read.",
    )
    mcp = check.flag(data, "mcp")
    owner = access.person(g.user) if g.user.get("token_id") else g.user["name"]
    if not owner:
        abort(403, "This API token has no account behind it any more: it cannot create tokens.")
    credentials = grant_gate.token_has_credentials(scope, owner)
    if credentials:  # a token that can read instance passwords needs the person's password and a fresh factor
        grant_gate.guard("creation of a token that can read instance passwords")
    try:
        with grant_gate.committing(
            api_tokens.TOKENS, None, "token", "token creation with credentials" if credentials else "token creation"
        ):
            token, signing_secret = api_tokens.create(name, scope, owner, mcp)
    except ValueError as error:
        abort(400, str(error))
    log("API token created", detail=f"{name} ({scope}{', MCP' if mcp else ''})")
    token_id = token.split("_")[1]
    made = {"id": token_id, "name": name, "scope": scope, "mcp": mcp, "token": token, "signing_secret": signing_secret}
    return created(made, f"{PREFIX}/tokens/{token_id}")


@blueprint.delete("/tokens/<token_id>")
@require("tokens.manage")
def revoke_token(token_id: str) -> Response:
    confirmed("API token revocation")
    try:
        name = api_tokens.revoke(token_id)
    except KeyError:
        abort(404, "This API token does not exist.")
    log("API token revoked", detail=name)
    return no_content()
