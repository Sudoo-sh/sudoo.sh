"""The one way a plugin's request leaves the panel (docs/PLUGINS.md "Outbound addresses").

A plugin names a destination its manifest declares, a path from that destination's list, headers and a body. The panel
does the rest, and checks all of it again for every request:

    - an administrator approved exactly this host, port, paths and credential header (plugin_settings.approved);
    - the host is a name, never an address, and every address it resolves to at that moment is public: private,
      loopback, link-local and metadata addresses are refused; the connection goes to the checked address, over https
      with the certificate checked (explain/destination.py, notifications/guard.py);
    - a redirect is never followed: it is an error;
    - the credential is added here. The plugin never has it, and may not send that header or another one that decides
      where the request goes or who sends it (REFUSED_HEADERS);
    - the request, the answer and the time are limited (PLUGIN_HTTP_*).

Nothing here logs or repeats an address, a header, a body or the key. The caller writes the audit entry: the
destination's name, the sizes and the status.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping
from typing import Any

from sudoo_plugin_sdk import ServiceError
from sudoo_plugin_sdk.plugins import HttpRequest, HttpResponse

from sudoo import plugin_manager, plugin_settings
from sudoo.config import settings
from sudoo.explain import destination as addresses
from sudoo.notifications import guard

REFUSED_HEADERS = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "host",
        "content-length",
        "transfer-encoding",
        "connection",
        "upgrade",
        "te",
        "trailer",
        "expect",
    }
)
ANSWER_HEADERS = ("content-type", "retry-after", "request-id")
MAX_HEADERS = 30
_NAME = re.compile(r"[A-Za-z0-9!#$%&'*+.^_`|~-]{1,100}")
_VALUE = re.compile(r"[\x20-\x7e\t]{0,2000}")


def _refused(detail: str, status: int = 403) -> ServiceError:
    return ServiceError(status, "Not allowed" if status == 403 else "Not ready", detail)


def destination(plugin_id: str, name: str) -> dict[str, Any]:
    """The declared destination `name`; ServiceError 403 when the manifest has none of that name."""
    rec = plugin_manager.record(plugin_id)
    found = next((d for d in plugin_settings.destinations(rec) if d["name"] == name), None) if rec else None
    if found is None:
        raise _refused("The plugin's manifest does not declare this address.")
    return found


def _headers(given: Mapping[str, str], credential: str) -> dict[str, str]:
    if len(given) > MAX_HEADERS:
        raise _refused("Too many headers.")
    kept: dict[str, str] = {}
    for key, value in given.items():
        name = str(key)
        if not _NAME.fullmatch(name) or not _VALUE.fullmatch(str(value)):
            raise _refused("A header is not valid.")
        if name.lower() in REFUSED_HEADERS or name.lower() == credential:
            raise _refused("The plugin may not send this header: the panel adds it.")
        kept[name] = str(value)
    return kept


def send(plugin_id: str, name: str, request: HttpRequest, timeout: float) -> HttpResponse:
    """One request of the plugin to its destination `name`, within `timeout` seconds (at most
    PLUGIN_HTTP_TIMEOUT_SECONDS). ServiceError 403 when it is not allowed, 409 when the key is not set; TimeoutError and
    OSError when no answer came. Any status but a redirect is returned."""
    rec = plugin_manager.record(plugin_id)
    found = destination(plugin_id, name)
    if rec is None or "network.outbound" not in (rec.get("permissions") or []):
        raise _refused("The plugin was not granted the permission network.outbound.")
    if not plugin_settings.approved(plugin_id, found):
        raise _refused("An administrator has not approved this address.")
    if request.method not in ("GET", "POST"):
        raise _refused("Only GET and POST are allowed.")
    if request.path not in found["paths"]:
        raise _refused("The plugin's manifest does not declare this path.")
    body = bytes(request.body)
    if len(body) > settings.plugin_http_request_kb * 1024:
        raise _refused("The request is too large.")
    headers = _headers(request.headers, found["header"]) | {"User-Agent": "Sudoo.sh"}
    if found["secret"]:
        key = plugin_settings.secret(plugin_id, found["secret"])
        if not key:
            raise _refused("The key is not set.", 409)
        headers[found["header"]] = found["prefix"] + key
    target = _checked(found, request.path)
    try:
        status, data, answered = guard.fetch(
            target,
            request.method,
            body,
            headers,
            min(timeout, settings.plugin_http_timeout_seconds),
            settings.plugin_http_answer_kb * 1024,
            strict_size=True,
            wanted=ANSWER_HEADERS,
        )
    except guard.DeliveryError as error:
        if "no complete answer" in str(error):
            raise TimeoutError("no complete answer in time") from None
        raise OSError(str(error)) from None
    except (ValueError, UnicodeError):  # a key the connection cannot encode: the error's text could hold it
        raise _refused("The request could not be made with this key.", 409) from None
    if 300 <= status < 400:
        raise OSError("answered with a redirect, which is not followed")
    return HttpResponse(status, data, {key: answered[key][:500] for key in ANSWER_HEADERS if key in answered})


def _checked(found: Mapping[str, Any], path: str) -> guard.Target:
    host, port = str(found["host"]), int(found["port"])
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    else:
        raise _refused("The address must be a host name.")
    try:
        checked = addresses.check(f"https://{host}:{port}{path}", {f"{host}:{port}"})
    except guard.Refused as error:
        if "could not be found" in str(error):
            raise OSError("the host name could not be found") from None
        raise _refused("The address does not lead to a public server.") from None
    return guard.Target(checked.host, checked.port, checked.path, checked.address)
