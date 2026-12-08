"""Where the instance of a store order goes (ORDERS_PLACEMENT_*): the person who gives the approval chooses the
server, is shown each server's use now and after this instance, and is warned before choosing one that is full.

    mode        approver_chooses (default): the choice is in the approval step, with the server the usual rules would
                pick marked suggested. automatic: nothing is shown, the usual rules pick. suggest_only: the servers
                and their figures are shown, the suggested one is used.
    who         the final approval layer (default) or any technical layer.
    warning     a resource that would be above ORDERS_PLACEMENT_WARN_PERCENT (or its own percent) after the instance.
                warn: the server can still be chosen with an explicit "place it anyway", audited with the figures
                at that moment. block: a server above ORDERS_PLACEMENT_HARD_PERCENT cannot be chosen.
    pin         a project's option `pinned_servers` (server ids): only those servers are offered, and the others are
                listed with the reason.

The figures of this server are worked out from the same estimate the capacity checks use (instances/capacity.py), so
the warning and a real refusal read the same numbers. The figures of another server come from the servers package
(premium/servers.py capacity_of); without them the server is shown with "figures not available" and no warning,
never an invented number. The choice is stored on the order (`placement`) and provision.start uses it instead of
picking; a chosen server that cannot take the instance at that time sends the order to "waiting for capacity" with
the server named, and Try again may name another server.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from sudoo import projects
from sudoo.config import settings
from sudoo.core import audit
from sudoo.premium import servers

RESOURCES = ("memory", "cpu", "disk", "instances")


class PlacementError(Exception):
    """A choice that cannot be kept: (sentence for people, HTTP status)."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def threshold(resource: str) -> int:
    """The warning percent of `resource`: its own setting, else ORDERS_PLACEMENT_WARN_PERCENT."""
    own = int(getattr(settings, f"orders_placement_warn_{resource}_percent"))
    return own or int(settings.orders_placement_warn_percent)


# ---------------------------------------------------------------- figures


def main_figures() -> dict[str, Any] | None:
    """This server's figures from the capacity estimate: memory (running instances at the measured size, of the
    memory usable for instances), processor (the panel plus the instances, of the whole), disk (used, plus an
    average instance) and the running-instances limit. None before the first measurement."""
    from sudoo.instances import capacity, metrics

    found = capacity.current()
    if not found:
        return None
    running = int(found["running"])
    memory = found["memory"]
    usable, each = int(memory["usable_bytes"]), int(memory["per_instance_bytes"])
    out: dict[str, Any] = {"reserve_bytes": int(memory["reserve_bytes"])}
    out["memory"] = (
        {"now": running * each * 100 / usable, "after": (running + 1) * each * 100 / usable}
        if usable and each
        else None
    )
    cpu_each = found["processor"].get("per_instance_percent")
    panel = float(found["processor"].get("panel_percent") or 0)
    out["cpu"] = (
        {"now": panel + running * cpu_each, "after": panel + (running + 1) * cpu_each} if cpu_each is not None else None
    )
    total, used = int(metrics.SERVER.get("disk_total_bytes") or 0), int(metrics.SERVER.get("disk_used_bytes") or 0)
    size = found["disk"].get("instance_average_bytes")
    out["disk"] = {"now": used * 100 / total, "after": (used + size) * 100 / total} if total and size else None
    limit = found.get("hard_limit")
    out["instances"] = {"now": running * 100 / limit, "after": (running + 1) * 100 / limit} if limit else None
    return out


def figures_of(server_id: str) -> dict[str, Any] | None:
    return main_figures() if server_id == servers.MAIN else servers.capacity_of(server_id)


def judge(figures: Mapping[str, Any] | None) -> dict[str, Any]:
    """Each resource with its percent now and after, the warning percent, and whether it is above it (`warn`) or above
    the hard percent (`over`). A resource without a figure is not judged. `available` False: no figures at all."""
    rows: list[dict[str, Any]] = []
    hard = int(settings.orders_placement_hard_percent)
    for resource in RESOURCES:
        figure = (figures or {}).get(resource)
        if not figure or figure.get("after") is None:
            continue
        after = round(float(figure["after"]), 1)
        limit = threshold(resource)
        rows.append(
            {"resource": resource, "now": None if figure.get("now") is None else round(float(figure["now"]), 1),
             "after": after, "threshold": limit, "warn": after > limit, "over": after > hard}  # fmt: skip
        )
    return {
        "available": bool(rows),
        "resources": rows,
        "warn": any(row["warn"] for row in rows),
        "over": any(row["over"] for row in rows),
        "reserve_bytes": (figures or {}).get("reserve_bytes"),
    }


# ---------------------------------------------------------------- which servers


def pinned(project: Mapping[str, Any] | None) -> list[str]:
    """The servers the project is pinned to ([] : not pinned)."""
    value = (project or {}).get("pinned_servers")
    return [str(item) for item in value] if isinstance(value, list) else []


def _project_of(order: Mapping[str, Any]) -> dict[str, Any] | None:
    return projects.get(str(order.get("project") or ""))


def _product_of(order: Mapping[str, Any]) -> dict[str, Any] | None:
    from sudoo import products

    return products.get(str(order.get("product") or "")) if order.get("product") else None


def clean_pin(raw: Any, known: list[str]) -> list[str]:
    """A pin as sent: a list of server ids, each one the panel knows (`known`) or that the list already holds. None
    or [] means not pinned. Raises PlacementError (400)."""
    if raw is None:
        return []
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        raise PlacementError('servers: a list of server ids, such as ["main"]; an empty list means any server.')
    out: list[str] = []
    for item in raw:
        if item not in known:
            raise PlacementError(f"servers: {item[:40]!r} is not a server of this panel.")
        if item not in out:
            out.append(item)
    return out


def allowed(order: Mapping[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the servers the instance may go on, the servers hidden with why). The package's choices() says which servers
    can take a new instance now; a pin narrows them."""
    every = [dict(item) for item in servers.choices()]
    by_project = pinned(_project_of(order))
    by_product = pinned(_product_of(order))
    if not by_project and not by_product:
        return every, []
    shown: list[dict[str, Any]] = []
    hidden: list[dict[str, Any]] = []
    for item in every:
        if by_project and item["id"] not in by_project:
            hidden.append({**item, "why": "The project is pinned to other servers."})
        elif by_product and item["id"] not in by_product:
            hidden.append({**item, "why": "The Product is pinned to other servers."})
        else:
            shown.append(item)
    return shown, hidden


NO_FIT = "No server is in both the project's pin and the Product's pin, so none is offered. Change a pin."


def suggested(order: Mapping[str, Any], shown: list[dict[str, Any]]) -> str | None:
    """The server the usual rules would pick (the project's default server, else the main one), if it is among
    `shown`; else the first of them."""
    if not shown:
        return None
    project = _project_of(order)
    try:
        usual = servers.choose(None, project)
    except servers.Refused:
        usual = ""
    ids = [item["id"] for item in shown]
    return usual if usual in ids else ids[0]


def may_choose(user: Mapping[str, Any], order: Mapping[str, Any], layer: Mapping[str, Any] | None) -> bool:
    """Whether `user`, answering for `layer`, may choose the server: the final layer, or any technical layer."""
    from . import team

    if settings.orders_placement_mode != "approver_chooses" or layer is None:
        return False
    if settings.orders_placement_who == "any_technical":
        return layer.get("kind") == "technical"
    chain = team.layers()
    return bool(chain) and layer.get("id") == chain[-1].get("id")


def options(order: Mapping[str, Any], user: Mapping[str, Any]) -> dict[str, Any]:
    """What the approval step shows: the mode, whether this person may choose, the servers with figures and warnings,
    the suggested one and, when pinned, why the others are hidden."""
    from . import orders

    mode = str(settings.orders_placement_mode)
    layer = orders.waiting_for(user, order)
    base: dict[str, Any] = {
        "mode": mode,
        "can_choose": may_choose(user, order, layer),
        "chosen": order.get("placement"),
    }
    if mode == "automatic":
        return base
    shown, hidden = allowed(order)
    sug = suggested(order, shown)
    rows = []
    for item in shown:
        verdict = judge(figures_of(str(item["id"])))
        rows.append({"id": item["id"], "name": item.get("name") or item["id"], "region": item.get("region") or "",
                     "suggested": item["id"] == sug, **verdict})  # fmt: skip
    return {
        **base,
        "message": NO_FIT if not shown and hidden else None,
        "full_action": str(settings.orders_placement_full_action),
        "hard_percent": int(settings.orders_placement_hard_percent),
        "servers": rows,
        "suggested": sug,
        "hidden": [{"id": item["id"], "name": item.get("name") or item["id"], "why": item["why"]} for item in hidden],
        "roomier": _roomier(rows),
    }


def _roomier(rows: list[dict[str, Any]]) -> str | None:
    """The server with the most room (lowest highest-percent after) among those with figures and no warning."""
    free = [row for row in rows if row["available"] and not row["warn"]]
    if not free:
        return None
    return str(min(free, key=lambda row: max(item["after"] for item in row["resources"]))["id"])


# ---------------------------------------------------------------- choosing


def _words(verdict: Mapping[str, Any], resource_names: Mapping[str, str] | None = None) -> str:
    names = {"memory": "memory", "cpu": "processor", "disk": "disk", "instances": "running instances"}
    worst = max(verdict["resources"], key=lambda row: row["after"] - row["threshold"])
    return f"{names[worst['resource']]} would be at {worst['after']:g}% (warning from {worst['threshold']}%)"


def choose(
    order: Mapping[str, Any], user: Mapping[str, Any], layer: Mapping[str, Any] | None, server: str, override: bool
) -> dict[str, Any]:
    """Checks the choice of `server` by `user` and returns what is stored on the order (`placement`). Raises
    PlacementError: 403 when the person may not choose, 400 for a server that is not offered, 409 for a server that is
    blocked (block) or that needs the explicit "place it anyway" (warn)."""
    if not may_choose(user, order, layer):
        raise PlacementError("You may not choose the server for this order.", 403)
    shown, _ = allowed(order)
    found = next((item for item in shown if item["id"] == server), None)
    if found is None:
        raise PlacementError("This server is not one the order may go on.", 400)
    return _record(order, found, str(user.get("name")), override, shown)


def _record(
    order: Mapping[str, Any], found: Mapping[str, Any], by: str, override: bool, shown: list[dict[str, Any]]
) -> dict[str, Any]:
    verdict = judge(figures_of(str(found["id"])))
    name = str(found.get("name") or found["id"])
    if verdict["over"] and settings.orders_placement_full_action == "block":
        raise PlacementError(
            f"{name} cannot take it: its {_words(verdict)}. Choose a server with room"
            + (f" ({_roomier_name(order, shown)})." if _roomier_name(order, shown) else "."),
            409,
        )
    overridden = False
    if verdict["warn"]:
        if not override:
            raise PlacementError(
                f'{name} is nearly full: its {_words(verdict)}. Tick "place it anyway" to use it, or choose '
                "another server.",
                409,
            )
        overridden = True
    sug = suggested(order, shown)
    return {"server": found["id"], "name": name, "by": by, "at": time.time(), "suggested": sug == found["id"],
            "overridden": overridden, "figures": verdict["resources"]}  # fmt: skip


def audit_override(order_id: str, chosen: Mapping[str, Any]) -> None:
    """Records a choice made above the warning, with the figures at that moment. Called once the order is saved (the
    audit log is written outside the order's own change)."""
    if not chosen.get("overridden"):
        return
    figures = ", ".join(f"{r['resource']} {r['now']}->{r['after']}%" for r in chosen.get("figures") or [])
    audit.record(str(chosen.get("by")), None, "order placed on a server above its warning", str(chosen.get("name")),
                 detail=f"{order_id}: figures {figures}")  # fmt: skip


def _roomier_name(order: Mapping[str, Any], shown: list[dict[str, Any]]) -> str:
    rows = [{"id": item["id"], **judge(figures_of(str(item["id"])))} for item in shown]
    roomy = _roomier(rows)
    return next((str(item.get("name") or item["id"]) for item in shown if item["id"] == roomy), "")


def rechoose(order: Mapping[str, Any], by: str, server: str, override: bool) -> dict[str, Any]:
    """Staff press Try again and name another server: the same checks as a first choice, for a person with
    orders.manage (the route checks that)."""
    shown, _ = allowed(order)
    found = next((item for item in shown if item["id"] == server), None)
    if found is None:
        raise PlacementError("This server is not one the order may go on.", 400)
    return _record(order, found, by, override, shown)


# ---------------------------------------------------------------- at creation


def at_creation(order: Mapping[str, Any]) -> tuple[str, str | None]:
    """(the server for the instance, why it cannot go now). Without a stored choice: ("", None), and the usual
    rules pick. A chosen server that is gone, offline or pinned away, or that is above the hard percent with
    ORDERS_PLACEMENT_FULL_ACTION=block, answers with the reason naming it."""
    chosen = order.get("placement") or {}
    server = str(chosen.get("server") or "")
    if not server:
        if pinned(_project_of(order)) or pinned(_product_of(order)):  # a pin binds the usual pick too
            shown, _ = allowed(order)
            if not shown:
                return "", NO_FIT
            return str(suggested(order, shown)), None
        return "", None
    name = str(chosen.get("name") or server)
    shown, _ = allowed(order)
    if server not in [item["id"] for item in shown]:
        return (
            server,
            f"The server {name} chosen for this order cannot take an instance now. Try again and choose another.",
        )
    verdict = judge(figures_of(server))
    if verdict["over"] and settings.orders_placement_full_action == "block":
        return (
            server,
            f"The server {name} chosen for this order is full: its {_words(verdict)}. Try again and choose another.",
        )
    return server, None
