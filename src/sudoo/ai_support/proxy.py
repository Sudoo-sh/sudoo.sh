"""The AI proxy of AI support: the one place where a request leaves the panel for the AI provider.

The loop that talks to the model runs on the panel side; the sandbox never calls the provider and never sees the key.
Every model call of a ticket goes through `call()`, which

    - needs a running ticket and refuses (and stops the ticket with its partial findings) once a cap is reached:
      the time of the ticket, its input tokens, its output tokens, its tool calls, or the month's token cap;
    - lets only the fields of ALLOWED_FIELDS through. The model is always the panel's AI_SUPPORT_MODEL and
      max_tokens is cut to what the ticket may still spend; a request cannot name another model, ask for a stream or
      add a header;
    - sends to a destination listed exactly in AI_SUPPORT_ALLOWED_DESTINATIONS (https, public addresses only, no
      redirect, the address checked at the time of the call; explain/destination.py), with the key added here, read
      from the encrypted AI_SUPPORT_API_KEY setting at the moment of the call and kept nowhere else;
    - counts the tokens the provider reports and adds them to the ticket, so the next call is checked against them;
    - never puts the key, the address or the provider's answer in an error text.

The key is write-only: no function of this package returns it. Nothing here sets a price or a credit value.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from typing import Any

from sudoo.config import settings
from sudoo.explain import destination
from sudoo.explain.destination import Refused
from sudoo.notifications.guard import DeliveryError
from sudoo.storage import Document

from . import limits, tickets

PROVIDERS = {"anthropic": "https://api.anthropic.com/v1/messages"}
# no sampling fields (temperature, top_p, top_k): API version 2026-10-21 refuses them, and the adapter never sends them
ALLOWED_FIELDS = frozenset({"messages", "system", "tools", "max_tokens", "tool_choice"})
MAX_REQUEST = 512 * 1024
MAX_ANSWER = 256 * 1024
TIMEOUT = 120.0
Transport = Callable[[str, dict[str, Any], dict[str, str], float], bytes]


class ProxyError(Exception):
    """The call was not made, or failed. `limit` is set when a cap stopped the ticket (the reason, as a ticket's
    "reason"); `retry` says whether the same call may be tried again."""

    def __init__(self, message: str, status: int = 502, limit: str | None = None, retry: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.limit = limit
        self.retry = retry


def _entries() -> set[str]:
    return {p.strip().lower() for p in settings.ai_support_allowed_destinations.split(",") if p.strip()}


def reached(ticket: Mapping[str, Any], now: float | None = None) -> str | None:
    """The reason a ticket may not make another model call ("time", "input_tokens", "output_tokens", "tool_calls",
    "monthly_cap"), or None."""
    now = time.time() if now is None else now
    usage = ticket.get("usage") or {}
    started = float(ticket.get("started_at") or now)
    if now - started >= settings.ai_support_ticket_minutes * 60:
        return "time"
    if int(usage.get("input_tokens", 0)) >= settings.ai_support_ticket_input_tokens:
        return "input_tokens"
    if int(usage.get("output_tokens", 0)) >= settings.ai_support_ticket_output_tokens:
        return "output_tokens"
    if int(usage.get("tool_calls", 0)) >= settings.ai_support_ticket_tool_calls:
        return "tool_calls"
    if limits.monthly_state(tickets.all_tickets(), now)["waits"]:
        return "monthly_cap"
    return None


_WORDS = {
    "time": "the time one ticket may take",
    "input_tokens": "the input tokens one ticket may use",
    "output_tokens": "the output tokens one ticket may use",
    "tool_calls": "the tool calls one ticket may make",
    "monthly_cap": "this month's token cap",
}


def stop_at_limit(ticket_id: str, reason: str, partial: str = "") -> Document:
    """End the ticket as stopped at a limit, keeping what was found so far."""
    summary = f"Stopped at a limit: {_WORDS.get(reason, reason)}. Partial findings are in the details."
    return tickets.finish(ticket_id, "stopped", reason, summary, partial or "Nothing was found before the limit.")


def _payload(request: Mapping[str, Any], ticket: Mapping[str, Any]) -> dict[str, Any]:
    unknown = sorted(set(request) - ALLOWED_FIELDS)
    if unknown:
        raise ProxyError(f"The request has fields the proxy does not pass on: {', '.join(unknown)}.", 400)
    if not isinstance(request.get("messages"), list) or not request["messages"]:
        raise ProxyError("The request has no messages.", 400)
    usage = ticket.get("usage") or {}
    left = settings.ai_support_ticket_output_tokens - int(usage.get("output_tokens", 0))
    wanted = request.get("max_tokens")
    if wanted is not None and (not isinstance(wanted, int) or isinstance(wanted, bool) or wanted < 1):
        raise ProxyError("max_tokens must be a positive whole number.", 400)
    payload = {k: v for k, v in request.items() if k != "max_tokens"}
    payload["model"] = settings.ai_support_model
    payload["max_tokens"] = max(1, min(int(wanted or left), left))
    return payload


def _default_transport(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> bytes:
    return destination.post_json(
        url, payload, headers, timeout, entries=_entries(), max_payload=MAX_REQUEST, max_answer=MAX_ANSWER
    )


def call(
    ticket_id: str,
    request: Mapping[str, Any],
    transport: Transport | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """One model call for a running ticket; the provider's answer as a dict (text, tool calls, stop reason, usage).

    `transport` replaces the network for tests; it receives (url, payload, headers, timeout) and returns the body."""
    if not settings.ai_support_enabled:
        raise ProxyError("AI support is off on this panel.", 404)
    ticket = tickets.get(ticket_id)
    if ticket is None:
        raise ProxyError("There is no such ticket.", 404)
    if ticket.get("status") != "running":
        raise ProxyError("This ticket is not running.", 409)
    why = reached(ticket, now)
    if why:
        stop_at_limit(ticket_id, why)
        raise ProxyError(f"The ticket reached a limit: {_WORDS[why]}.", 429, limit=why)
    url = PROVIDERS.get(settings.ai_support_provider)
    key = settings.ai_support_api_key
    if not url or not key or not settings.ai_support_model:
        raise ProxyError("AI support has no provider, model or key yet.", 409)
    payload = _payload(request, ticket)
    headers = {
        "x-api-key": key,
        "anthropic-version": settings.ai_support_api_version,
        "User-Agent": "Sudoo.sh-ai-support",
    }
    send = transport or _default_transport
    try:
        data = send(url, payload, headers, TIMEOUT)
    except Refused:
        raise ProxyError("The AI provider's address is not allowed. An administrator checks the list.") from None
    except DeliveryError as error:
        raise ProxyError("The AI provider could not be reached or refused the request.", retry=error.retry) from None
    except (
        Exception
    ):  # noqa: BLE001 - e.g. a header the connection cannot encode: never its text (it could hold the key)
        raise ProxyError("The AI provider could not be reached.") from None
    try:
        answer = json.loads(data)
    except ValueError:
        raise ProxyError("The AI provider's answer could not be read.") from None
    if not isinstance(answer, dict):
        raise ProxyError("The AI provider's answer could not be read.")
    used = answer.get("usage")
    if not isinstance(used, dict):
        used = {}
    try:
        tokens = (int(used.get("input_tokens", 0)), int(used.get("output_tokens", 0)))
    except (TypeError, ValueError):
        raise ProxyError("The AI provider's answer could not be read.") from None
    tickets.add_usage(ticket_id, input_tokens=tokens[0], output_tokens=tokens[1])
    return answer
