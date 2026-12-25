"""Projects whose repository is one app (projects/repository_app.py): connecting one, and the version and other apps its new instances get.

    GET    /api/v1/projects/repository-app?framework=&repository=&project=
                                                     the app a repository holds, before a project gets it: {"app",
                                                     "supports", "requires", "versions" (those to choose from),
                                                     "repository", "default_branch", "suggested" {"version", "apps"},
                                                     "adopts" (`project`'s instances that become a branch's)}; 409 with
                                                     the reason when it is no app that can be used    (projects.manage)
    POST   /api/v1/projects                          {"framework", "repository", "name"?, "version"?, "apps"?}: a new
                                                     project (web/v1/projects.py hands it over)
    POST   /api/v1/projects/<id>/connect-repository  {"repository", "version"?, "apps"?}: likewise
    PATCH  /api/v1/projects/<id>                     {"code": {"version", "apps"}}: what new instances get from now on;
                                                     those that exist do not change

The version and the apps left out are the suggested ones. Every app somebody names is checked as for a new instance: an app of
another project needs the caller's access there (instances._apps).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g, request

from sudoo import projects
from sudoo.core import events
from sudoo.frameworks.base import Framework, RepositoryApp
from sudoo.projects import connect as repository_connect
from sudoo.projects import repository_app

from .. import validation as check
from ..security import log, refuse_repository
from . import instances as instances_api
from .responses import PREFIX, created, ok

blueprint = Blueprint("project_apps", __name__)


def _refuse(error: projects.ProjectError) -> NoReturn:
    abort(error.status, str(error))


def _framework(framework_id: str) -> Framework:
    framework = instances_api._for_new(framework_id)
    if repository_app.framework_for(framework_id) is None:
        abort(400, f"A project of {framework.manifest.name} has no repository of its own.")
    return framework


def _chosen(
    data: Mapping[str, Any], framework: Framework, found: RepositoryApp, repository: str, project_id: str = ""
) -> dict[str, Any]:
    """What the project keeps, from what was sent; the suggested version and apps for what was left out."""
    version, sent = check.text(data, "version", max_length=10), data.get("apps") is not None
    if not version or not sent:
        start = repository_app.suggested(framework, found, repository, project_id)
        if version and version != start["version"] and not sent:
            abort(400, "Send the apps for this version too, each with its release.")
        version, apps = version or start["version"], instances_api._apps(data) if sent else start["apps"]
    else:
        apps = instances_api._apps(data)
    return repository_app.checked(framework, found, repository, version, apps)


@blueprint.get("/projects/repository-app")
def read_repository_app() -> Response:
    from .projects import _project, _refuse_unless, _repository_in

    project_id = check.text(request.args, "project", max_length=40)
    project = _project(project_id, "projects.manage") if project_id else None
    if project is None:
        _refuse_unless("projects.manage", None, request.path)
    framework = _framework(
        projects.framework_of(project) if project else check.text(request.args, "framework", max_length=40)
    )
    repository = _repository_in(request.args)
    refuse_repository(repository)
    try:
        if project is not None:
            repository_connect.check(project, repository)
        elif projects.by_repository(repository) is not None:
            abort(409, f"{repository} has a project already.")
        found, heads, branch = repository_app.look(framework, repository)
        start = repository_app.suggested(framework, found, repository, project_id)
    except projects.ProjectError as error:
        _refuse(error)
    adopts = (
        repository_app.adoptable(project_id, framework, found.name, repository, heads) if project is not None else {}
    )
    return ok(
        {
            "app": found.name,
            "supports": list(found.supports),
            "requires": list(found.requires),
            "versions": repository_app.versions(framework, found),
            "repository": repository,
            "default_branch": branch,
            "suggested": start,
            "adopts": [{"instance": name, "branch": on} for name, on in sorted(adopts.items())],
        }
    )


def create_project(framework_id: str, data: Mapping[str, Any]) -> Response:
    """POST /projects for such a framework; the caller may create projects."""
    from .projects import _name, _name_taken, _repository_in, project_resource

    framework = _framework(framework_id)
    if isinstance(data.get("create"), dict):
        abort(400, "Connect a repository that holds the app already: a new, empty one has none.")
    repository = _repository_in(data)
    refuse_repository(repository)
    if projects.by_repository(repository) is not None:
        abort(409, f"{repository} has a project already.")
    try:
        found, heads, branch = repository_app.look(framework, repository)
        code = _chosen(data, framework, found, repository)
        project = projects.create(
            repository=repository, origin="linked", user=g.user["name"], name=_name(data),
            framework=framework_id, code=code,
        )  # fmt: skip
    except projects.NameTaken as error:
        abort(409, _name_taken(error.name))
    except projects.ProjectError as error:
        _refuse(error)
    projects.change(project["id"], lambda p: {**p, "seen": sorted(heads)})  # its branches today are not "new"
    log("project created", detail=f"{project['id']}: linked {repository} ({framework_id} app {found.name})")
    events.publish("project", project["id"])
    project = projects.get(project["id"]) or project
    return created(project_resource(project) | {"default_branch": branch}, f"{PREFIX}/projects/{project['id']}")


def connect(project: Mapping[str, Any], repository: str, data: Mapping[str, Any]) -> Response:
    """POST /projects/<id>/connect-repository for such a project; the caller manages it and may use the repository."""
    from .projects import project_resource

    project_id, framework = str(project["id"]), _framework(projects.framework_of(project))
    try:
        found, heads, branch = repository_app.look(framework, repository)
        code = _chosen(data, framework, found, repository, project_id)
        with projects.LOCK:
            repository_connect.connect(project_id, repository, g.user["name"], code)
            adopts = repository_app.adoptable(project_id, framework, found.name, repository, heads)
            projects.change(project_id, lambda p: {**p, "seen": sorted(heads)})
            repository_app.adopt(project_id, adopts, g.user["name"])
    except projects.ProjectError as error:
        _refuse(error)
    given = "; ".join(f"{name} on {on}" for name, on in sorted(adopts.items()))
    log("repository connected", detail=f"{project_id}: {repository}{f' ({given})' if given else ''}"[:300])
    for name in adopts:
        events.publish("instance", name)
    events.publish("project", project_id)
    changed = projects.get(project_id) or dict(project)
    return ok(
        project_resource(changed, g.user)
        | {"default_branch": branch, "branches_found": sorted(heads), "adopted": sorted(adopts)}
    )


def changed_code(project: Mapping[str, Any], raw: Any) -> dict[str, Any]:
    """project["code"] with the version and the apps of a PATCH; refused when they do not go together."""
    framework = repository_app.framework_of(project)
    if framework is None:
        abort(409, "This project has no version and apps of its own to choose.")
    if not isinstance(raw, dict) or not raw or set(raw) - {"version", "apps"}:
        abort(400, 'Send the version and the apps of new instances: {"code": {"version": "16", "apps": [...]}}.')
    now, repository = repository_app.code_of(project), str(project["repository"])
    try:
        found, _, _ = repository_app.look(framework, repository)
        if found.name != now["app"]:
            abort(409, f"The repository holds another app now ({found.name}) than the project's ({now['app']}).")
        version = check.text(raw, "version", max_length=10) or str(now["version"])
        apps = _apps_kept(project, raw) if raw.get("apps") is not None else now["apps"]
        return repository_app.checked(framework, found, repository, version, apps)
    except projects.ProjectError as error:
        _refuse(error)


def _apps_kept(project: Mapping[str, Any], raw: Mapping[str, Any]) -> list[dict[str, str]]:
    """The apps sent. One the project has already at that very place is kept without asking for access to it again."""
    known = [{key: one[key] for key in ("name", "url", "ref")} for one in repository_app.code_of(project)["apps"]]
    sent = raw["apps"]
    if isinstance(sent, list) and sent and all(isinstance(one, dict) for one in sent):
        fresh = [one for one in sent if {key: one.get(key) for key in ("name", "url", "ref")} not in known]
        if fresh:
            instances_api._apps({"apps": fresh})
        return [{key: check.text(one, key, max_length=200) for key in ("name", "url", "ref")} for one in sent]
    return instances_api._apps(raw)
