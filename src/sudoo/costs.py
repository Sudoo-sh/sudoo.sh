"""The cost view: what the server costs against how many instances it runs, the cost per project, and the comparison
with per-environment hosting.

The owner enters what the server costs a month (SERVER_MONTHLY_COST; 0, the default: no cost view) in COST_CURRENCY.
The cost is shared between the projects by their instances (each instance the same share; instances outside every
project are counted together). With COST_PER_ENVIRONMENT, what one environment costs a month elsewhere, the view also
shows what the same instances would cost there. Nothing is charged or sent anywhere: it is arithmetic on what the
owner typed.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudoo.config import settings

OUTSIDE = ""  # instances outside every project


def view(counts: Mapping[str, int], names: Mapping[str, str]) -> dict[str, Any]:
    """`counts`: instances per project id (OUTSIDE for none); `names`: the projects' names."""
    cost = float(settings.server_monthly_cost)
    if cost <= 0:
        return {"enabled": False}
    total = sum(counts.values())
    per_instance = round(cost / total, 2) if total else None
    rows = [
        {"project": pid or None, "name": names.get(pid) if pid else None, "instances": n,
         "monthly_cost": round(cost * n / total, 2) if total else 0.0}
        for pid, n in sorted(counts.items(), key=lambda item: (-item[1], item[0])) if n
    ]  # fmt: skip
    per_environment = float(settings.cost_per_environment)
    comparison = None
    if per_environment > 0:
        elsewhere = round(per_environment * total, 2)
        comparison = {"per_environment": per_environment, "monthly_elsewhere": elsewhere,
                      "difference": round(elsewhere - cost, 2)}  # fmt: skip
    return {
        "enabled": True,
        "currency": settings.cost_currency,
        "monthly_cost": cost,
        "instances": total,
        "per_instance": per_instance,
        "projects": rows,
        "comparison": comparison,
    }


def current() -> dict[str, Any]:
    from sudoo import projects
    from sudoo.instances import store

    counts: dict[str, int] = {}
    for name in store.names():
        project = store.read_env(name).get("PROJECT") or OUTSIDE
        counts[project] = counts.get(project, 0) + 1
    names = {str(p["id"]): str(p.get("name") or p["id"]) for p in projects.all_projects()}
    return view(counts, names)
