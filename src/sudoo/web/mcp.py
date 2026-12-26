"""/mcp: assistant programs that speak the Model Context Protocol, served by an MCP plugin (docs/PLUGINS.md "MCP").

The panel owns the door, the plugin the conversation. Before the plugin is called: MCP must be on (MCP_ENABLED) and a
plugin that provides it installed and running, else the address does not exist (404); the request must carry an API
token that was allowed for MCP, or any token with its usual signature; it must not come from a page of another site;
and the token's rate limit applies. The plugin gets the request without its credentials and a caller that stands for
the token (plugin_callers.py), and does everything through its services, which check the token's scope, its owner's
rights and the plugin's permissions again. A token cannot confirm a change to production, so such a change is refused.

Every request is in the audit log as MCP, with the method and the tool's name, never the arguments. An answer is JSON,
or a stream of events that ends after MCP_STREAM_SECONDS; no other header or content of the plugin leaves.
"""

from __future__ import annotations

import json
import queue
import re
import threading
import time
from collections.abc import Iterator, Mapping
from functools import cache
from typing import Any

from flask import Blueprint, Response, abort, jsonify, request
from sudoo_plugin_sdk import ServiceError
from sudoo_plugin_sdk.plugins import ApiRequest, ApiResponse

from sudoo import accounts, api_tokens, limits, plugin_callers, plugin_guard, plugin_manager, plugins
from sudoo.config import settings
from sudoo.core import audit

from . import security

blueprint = Blueprint("mcp", __name__)

PASSED_ON = (
    "accept",
    "content-type",
    "last-event-id",
    "mcp-method",
    "mcp-name",
    "mcp-protocol-version",
    "mcp-session-id",
)
"""The request's headers the plugin sees: never the token, a cookie or a signature."""
HEADER_MAX = 300  # a longer one is refused: cut, it would no longer match the body
SENT_BACK = ("allow", "mcp-protocol-version", "mcp-session-id")
NAMES_SHOWN = 5
_SAFE = re.compile(r"[^A-Za-z0-9_./:-]")
_HEADER = re.compile(r"[\x20-\x7e]{1,200}")
_STREAMS = [0]
_STREAMS_LOCK = threading.Lock()


@cache
def _load(entry: str) -> Any:
    return plugin_guard.load_safely(plugins.MCP_GROUP, entry, settings, passthrough=(ServiceError,))


plugin_guard.on_reset(plugins.MCP_GROUP, _load.cache_clear)


def server() -> tuple[str, Any] | None:
    """(plugin id, the plugin) that serves /mcp, or None: MCP is off, or no plugin for it runs. MCP_PLUGIN names the
    one that answers, and no other takes its place; empty: the first by name."""
    if not settings.mcp_enabled:
        return None
    chosen = settings.mcp_plugin
    for plugin_id, entry in plugin_manager.providers(plugins.MCP_GROUP):
        if chosen and plugin_id != chosen:
            continue
        if not plugin_guard.disabled(plugins.MCP_GROUP, entry) and (made := _load(entry)) is not None:
            return plugin_id, made
    return None


def _refuse(status: int, message: str, headers: Mapping[str, str] | None = None) -> Response:
    response = jsonify(error=message)
    response.status_code = status
    response.headers.update(headers or {})
    return response


def _token(ip: str) -> dict[str, Any]:
    """The record of the token behind the request; PermissionError(message, status) when it is refused. A refusal
    counts like a wrong sign-in, so tokens cannot be guessed."""
    if accounts.THROTTLE.seconds_to_wait(ip, "api-token"):
        raise PermissionError("Too many refused calls from this address. Try again in 15 minutes.", 429)
    try:
        if "X-Sudoo-Signature" in request.headers:
            token = api_tokens.verify(
                request.headers.get("Authorization", ""),
                request.headers.get("X-Sudoo-Timestamp", ""),
                request.headers.get("X-Sudoo-Nonce", ""),
                request.headers.get("X-Sudoo-Signature", ""),
                request.method,
                security.MCP_PATH,
                request.get_data(),
            )
        else:
            token = api_tokens.verify_for_mcp(request.headers.get("Authorization", ""))
    except PermissionError as error:
        accounts.THROTTLE.failed(ip, "api-token")
        raise PermissionError(str(error), 401) from error
    owner = accounts.get(str(token.get("created_by") or ""))
    if owner is None or accounts.is_disabled(owner):
        raise PermissionError("The account that owns this API token is disabled or gone.", 403)
    return token


def _named(body: bytes) -> str:
    """What the request asks for, for the audit log: "tools/call restart", at most a few of a batch. Raises ValueError
    when the body is not JSON."""
    found = json.loads(body)
    shown = []
    for message in (found if isinstance(found, list) else [found])[:NAMES_SHOWN]:
        if not isinstance(message, dict):
            raise ValueError("not a message")
        method, params = message.get("method"), message.get("params")
        tool = params.get("name") if isinstance(params, dict) and method == "tools/call" else None
        shown.append(" ".join(_SAFE.sub("", str(part))[:80] for part in (method or "answer", tool) if part))
    return ", ".join(shown)


@blueprint.route(security.MCP_PATH, methods=["GET", "POST", "DELETE"], provide_automatic_options=False)
def endpoint() -> Response:
    found = server()
    if found is None:
        abort(404)
    plugin_id, plugin = found
    ip = security.client_ip()
    if not security._same_origin():
        audit.record("api", ip, "MCP request refused", ok=False, detail="it came from another site")
        return _refuse(403, "This request came from another site.")
    try:
        token = _token(ip)
    except PermissionError as error:
        message, status = error.args
        audit.record("api", ip, "MCP request refused", ok=False, detail=message)
        extra = {"WWW-Authenticate": "Bearer"} if status == 401 else {"Retry-After": "900"} if status == 429 else {}
        return _refuse(status, message, extra)
    name = f"api:{token['name']}"
    decision = limits.limiter().hit(f"mcp:{token['id']}", settings.mcp_requests_per_minute)
    if not decision.allowed:
        wait = str(decision.reset_seconds)
        return _refuse(429, f"Too many requests. Try again in {wait} seconds.", {"Retry-After": wait})
    if any(len(request.headers.get(key, "")) > HEADER_MAX for key in PASSED_ON):
        return _refuse(400, "A header of the request is too long.")
    asked = request.method
    if request.method == "POST":
        if request.mimetype != "application/json":
            return _refuse(415, "Send the request as JSON.")
        try:
            asked = _named(request.get_data())
        except (ValueError, RecursionError):
            return _refuse(400, "The request body is not valid JSON.")
    return _answer(plugin_id, plugin, token, name, ip, asked)


def _answer(plugin_id: str, plugin: Any, token: dict[str, Any], name: str, ip: str, asked: str) -> Response:
    issued = plugin_callers.issue(
        plugin_id, security.user_of_token(token, name), via="mcp", ip=ip, scope=str(token["scope"])
    )
    caller = issued.__enter__()
    streaming = False

    def end() -> None:
        issued.__exit__(None, None, None)

    def log(ok: bool, detail: str) -> None:
        audit.record(name, ip, "MCP request", ok=ok, detail=f"{detail} [{plugin_id}, MCP]")

    given = ApiRequest(
        method=request.method,
        path=security.MCP_PATH,
        headers={key: request.headers[key] for key in PASSED_ON if key in request.headers},
        body=request.get_data(),
        client_ip=ip,
    )
    try:
        result = plugin.handle(given, caller)
        if isinstance(result, ApiResponse):
            response = _response(result)
        elif isinstance(result, Iterator):
            if (streamed := _stream(result, end)) is None:
                log(False, f"{asked}: too many open streams")
                return _refuse(503, "Too many answers are open. Try again in a moment.", {"Retry-After": "5"})
            response, streaming = streamed, True
        else:
            raise TypeError("an MCP plugin answers an ApiResponse or an iterator of bytes")
    except ServiceError as error:
        log(False, f"{asked}: {error.status}")
        return _refuse(error.status if 400 <= error.status < 600 else 500, error.detail or error.title)
    except Exception:  # noqa: BLE001 - counted and logged by plugin_guard; the program gets a sentence, no details
        log(False, f"{asked}: the plugin failed")
        return _refuse(502, "The MCP plugin failed. An administrator can see why in the panel's health page.")
    finally:
        if not streaming:
            end()
    log(response.status_code < 400, asked)
    return response


def _response(result: ApiResponse) -> Response:
    status = result.status if isinstance(result.status, int) and 200 <= result.status < 600 else 502
    body = b"" if result.body is None else json.dumps(result.body, ensure_ascii=False).encode()
    response = Response(body, status=status, mimetype="application/json")
    given = {str(key).lower(): str(value) for key, value in dict(result.headers).items()}
    for key in SENT_BACK:
        if key in given and _HEADER.fullmatch(given[key]):
            response.headers[key] = given[key]
    response.headers["Cache-Control"] = "no-store"
    return response


def _stream(chunks: Iterator[bytes], end: Any) -> Response | None:
    """The plugin's events, read on a thread of their own so that a plugin that waits forever cannot hold the request:
    the stream ends at MCP_STREAM_SECONDS, and the caller ends with it. None when too many are open already."""
    with _STREAMS_LOCK:
        if _STREAMS[0] >= settings.mcp_max_streams:
            return None
        _STREAMS[0] += 1
    waiting: queue.Queue[bytes | None] = queue.Queue(maxsize=16)
    stopped = threading.Event()
    until = time.monotonic() + settings.mcp_stream_seconds

    def put(chunk: bytes | None) -> None:
        while not stopped.is_set():
            try:
                return waiting.put(chunk, timeout=0.5)
            except queue.Full:
                continue

    def read() -> None:
        try:
            for chunk in chunks:
                if stopped.is_set():
                    break
                put(bytes(chunk))
        except Exception as error:  # noqa: BLE001 - the answer has begun: it ends here, and the failure is counted
            plugin_guard.log.warning("plugins: an MCP stream failed: %s", type(error).__name__)
        finally:
            put(None)

    def send() -> Iterator[bytes]:
        threading.Thread(target=read, daemon=True, name="mcp-stream").start()
        while (left := until - time.monotonic()) > 0:
            try:
                chunk = waiting.get(timeout=left)
            except queue.Empty:
                return
            if chunk is None:
                return
            yield chunk

    done = threading.Lock()

    def close() -> None:
        if done.acquire(blocking=False):  # once, also when the program went away before the first event
            stopped.set()
            with _STREAMS_LOCK:
                _STREAMS[0] -= 1
            end()

    response = Response(send(), mimetype="text/event-stream")
    response.call_on_close(close)
    response.headers["Cache-Control"] = "no-store"
    return response
