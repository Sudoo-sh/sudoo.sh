"""Who a plugin acts for: the callers the panel issued, and what they may do (docs/PLUGINS.md "Services").

A plugin gets a `Caller` with each request the panel hands it (a call of /mcp, a question about a failure) and passes
it back with every service call. The object itself proves nothing, a plugin could build one: the panel keeps the real
person or token behind each caller it issued under an unguessable id, and refuses every other. A caller stops working
when the request it was made for ends.

The rights of a call are the person's (or token's) own, and never more than the plugin's granted permissions: the user
handed to the panel's own checks carries CEILING, which projects/access.py applies wherever it works out rights.
"""

from __future__ import annotations

import contextlib
import secrets
import threading
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from sudoo_plugin_sdk import Caller, ServiceError
from sudoo_plugin_sdk.context import granted

from sudoo import accounts, api_tokens, plugin_manager
from sudoo.projects import access

CEILING = access.CEILING

_LOCK = threading.Lock()
_ISSUED: dict[str, Issued] = {}


@dataclass(frozen=True)
class Issued:
    """A caller in use: the plugin it was given to and the real user behind it."""

    caller: Caller
    plugin_id: str
    user: dict[str, Any]
    scope: str | None  # an API token's scope (api_tokens.SCOPES); None for a person


def permissions_of(plugin_id: str) -> frozenset[str]:
    """The manifest permissions the plugin was granted at install; none once it is gone or may not run."""
    rec = plugin_manager.record(plugin_id)
    if rec is None or not plugin_manager.allowed(rec)[0]:
        return frozenset()
    return frozenset(str(permission) for permission in rec.get("permissions") or [])


@contextlib.contextmanager
def issue(
    plugin_id: str, user: Mapping[str, Any], *, via: str, ip: str | None, scope: str | None = None
) -> Iterator[Caller]:
    """A caller for `plugin_id` standing for `user`, for as long as the block runs."""
    limited = {**user, CEILING: granted(permissions_of(plugin_id))}
    caller = Caller(
        name=str(user["name"]),
        permissions=access.reach_permissions(limited),
        via=via,  # type: ignore[arg-type]
        token_id=str(user["token_id"]) if user.get("token_id") else None,
        ip=ip or "",
        request_id=secrets.token_urlsafe(32),
    )
    key = str(caller.request_id)
    with _LOCK:
        _ISSUED[key] = Issued(caller, plugin_id, limited, scope)
    try:
        yield caller
    finally:
        with _LOCK:
            _ISSUED.pop(key, None)


def resolve(plugin_id: str, caller: Any) -> Issued:
    """What the panel issued `caller` for; ServiceError 403 for one it did not issue, one that was changed, one given to
    another plugin and one whose request has ended; 501 for the plugin's own caller, which stands for no person."""
    if isinstance(caller, Caller) and caller.via == "plugin":
        raise ServiceError(501, "Not available", "A plugin cannot use the services by itself in this version.")
    found = None
    if isinstance(caller, Caller) and caller.request_id:
        with _LOCK:
            found = _ISSUED.get(caller.request_id)
    if found is None or found.plugin_id != plugin_id or found.caller != caller:
        raise ServiceError(403, "Not allowed", "This request has ended, or did not come from the panel.")
    if not _still_valid(found.user):
        raise ServiceError(403, "Not allowed", "The account or API token behind this request is no longer active.")
    return found


def _still_valid(user: Mapping[str, Any]) -> bool:
    """A question can run for minutes: the account may be disabled or deleted, or the token revoked, meanwhile."""
    if user.get("token_id"):
        owner = accounts.get(str(user.get("owner") or ""))
        return api_tokens.exists(str(user["token_id"])) and not accounts.is_disabled(owner)
    account = accounts.get(str(user["name"]))
    return account is not None and not accounts.is_disabled(account)
