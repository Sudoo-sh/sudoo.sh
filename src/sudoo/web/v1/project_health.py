"""A project's health score (projects/health.py).

    GET /api/v1/projects/<id>/health   the score, its colour, each production branch the caller sees with its
                                       signals, the three things to fix first, the history and the weights

instances.view in the project; what is hidden from the caller, a branch or a single instance, is left out: its signals,
its fixes, and its score wherever it would be the worst, in the history too. 404 when
HEALTH_SCORE is off.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from flask import Blueprint, Response, abort, g

from sudoo.config import settings
from sudoo.projects import framework_of, health

from .responses import iso, ok


def view(project: Mapping[str, Any], user: Mapping[str, Any]) -> dict[str, Any]:
    """The project's health as the caller may see it (recorded as a point of its history when one is due)."""
    found = health.record(project)
    shows = health.shown_to(user, project)
    branches = [b for b in found["branches"] if shows(b["instance"], b["branch"])]
    scored = [b["score"] for b in branches if b["score"] is not None]
    value = min(scored) if scored else None
    points = [(point["at"], *health.seen(point, shows)) for point in health.history(str(project["id"]))]
    return {
        "score": value,
        "colour": health.colour(value),
        "coverage": min((b["coverage"] for b in branches), default=0),
        "branches": branches,
        "fixes": health.top_fixes(branches),
        "history": [{"at": iso(at), "score": score} for at, visible, score in points if visible],
        "weights": {key: health.weight(key) for key in health.signals_of(framework_of(project))},
        "thresholds": {"green": int(settings.health_green), "amber": int(settings.health_amber)},
    }


def register(blueprint: Blueprint, _project: Callable[[str], Mapping[str, Any]]) -> None:
    @blueprint.get("/projects/<project_id>/health")
    def project_health(project_id: str) -> Response:
        found = _project(project_id)
        if not settings.health_score:
            abort(404, "The project health score is off on this panel.")
        return ok(view(found, g.user))
