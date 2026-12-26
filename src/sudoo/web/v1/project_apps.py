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

from collections.abc import Callable, Mapping
from typing import Any, NoReturn

from flask import Blueprint, Response, abort, g, request
from werkzeug.exceptions import HTTPException

from sudoo import projects
from sudoo.core import events, jobs
from sudoo.frameworks.base import Framework, RepositoryApp
from sudoo.instances import stages
from sudoo.limits import quotas
from sudoo.projects import access, app_instances, branches, builds, repository_app, staging
from sudoo.projects import connect as repository_connect
from sudoo.repos import access_check, github

from .. import validation as check
from ..security import log, unseen_repository
from . import instances as instances_api
from .responses import PREFIX, created, ok, problem

blueprint = Blueprint("project_apps", __name__)


def _refuse(error: projects.ProjectError) -> NoReturn:
    if isinstance(error, repository_app.Refused) and error.code:
        abort(problem(error.status, str(error), {"code": error.code, "values": error.values}))
    abort(error.status, str(error))


def _framework(framework_id: str) -> Framework:
    framework = instances_api._for_new(framework_id)
    if repository_app.framework_for(framework_id) is None:
        abort(400, f"A project of {framework.manifest.name} has no repository of its own.")
    return framework


def _refuse_unseen(data: Mapping[str, Any], repository: str, project: dict[str, Any] | None = None) -> None:
    """The repository of a project the caller does not see is answered as one that does not exist, and is not read
    (repos/access_check.py stand_in)."""
    if not unseen_repository(repository):
        return
    named = github.repo_name(check.text(data, "repository", max_length=200)) or repository  # as it was written
    other, said = access_check.stand_in(f"https://github.com/{named}")
    if project is not None:
        try:
            repository_connect.check(project, github.repo_name(other) or "")
        except projects.ProjectError as refused:
            _refuse(refused)
    _, _, error = github.heads(other)
    abort(400, said(error)) if error else abort(*access.NO_SUCH_REPOSITORY)


def _chosen(
    data: Mapping[str, Any], framework: Framework, found: RepositoryApp, repository: str, project_id: str = ""
) -> dict[str, Any]:
    """What the project keeps, from what was sent; the suggested version and apps for what was left out."""
    version, sent = check.text(data, "version", max_length=10), data.get("apps") is not None

    def refuse_invalid(apps: list[dict[str, str]]) -> None:
        repository_app.checked(framework, found, repository, version, apps)

    if not version or not sent:
        start = repository_app.suggested(framework, found, repository, project_id)
        if version and version != start["version"] and not sent:
            abort(400, "Send the apps for this version too, each with its release.")
        version = version or start["version"]
        apps = instances_api._apps(data, refuse_invalid) if sent else start["apps"]
    else:
        apps = instances_api._apps(data, refuse_invalid)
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
    _refuse_unseen(request.args, repository, project)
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
    _refuse_unseen(data, repository)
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

        def refuse_invalid(apps: list[dict[str, str]]) -> None:
            repository_app.checked(framework, found, repository, version, apps)

        apps = _apps_kept(project, raw, refuse_invalid) if raw.get("apps") is not None else now["apps"]
        return repository_app.checked(framework, found, repository, version, apps)
    except projects.ProjectError as error:
        _refuse(error)


def _apps_kept(
    project: Mapping[str, Any], raw: Mapping[str, Any], refuse_invalid: Callable[[list[dict[str, str]]], None]
) -> list[dict[str, str]]:
    """The apps sent. One the project has already at that very place is kept without asking for access to it again."""
    known = [{key: one[key] for key in ("name", "url", "ref")} for one in repository_app.code_of(project)["apps"]]
    sent = raw["apps"]
    if isinstance(sent, list) and sent and all(isinstance(one, dict) for one in sent):
        fresh = [one for one in sent if {key: one.get(key) for key in ("name", "url", "ref")} not in known]
        if fresh:
            kept = [one for one in sent if one not in fresh]
            instances_api._apps({"apps": fresh}, lambda apps: refuse_invalid([*kept, *apps]))
        return [{key: check.text(one, key, max_length=200) for key in ("name", "url", "ref")} for one in sent]
    return instances_api._apps(raw, refuse_invalid)


# ---------------------------------------------------------------- instances of a branch

GIVEN = frozenset({"name", "another"})
"""What a request for one may say. Everything else of the endpoint is for an instance with a folder of modules."""


def create_instance(
    project: Mapping[str, Any], branch: str, stage: str, commit: str, data: Mapping[str, Any]
) -> Response:
    """POST /projects/<id>/branches/<branch>/instances for such a project; the caller may create one in the branch, which
    is at `commit` now. In staging it is a safe copy of production with the branch's code."""
    given = sorted(str(key)[:40] for key, value in data.items() if value and key not in GIVEN)
    if given:
        abort(400, f"Instances of this project cannot be given: {', '.join(given)}.")
    name = check.custom_name(check.text(data, "name", max_length=40))
    return _create(project, branch, stage, commit, name, check.flag(data, "another") is True)


def _create(
    project: Mapping[str, Any], branch: str, stage: str, commit: str, name: str = "", another: bool = False
) -> Response:
    from .projects import _refuse_locked_production, _refuse_unless

    project_id = str(project["id"])
    framework = instances_api._for_new(projects.framework_of(project))
    source = None
    if stage == stages.STAGING:
        _refuse_unless(
            "instances.restore", project, f"create a staging instance of {project_id} from production data", branch
        )
        source = staging.production_instance(project)
        if source is None:
            abort(409, str(staging.copy_problem(None, "", "")))
        _refuse_locked_production(project, source)
        instances_api.refuse_unfinished_copy(source)
    try:
        version, apps = app_instances.apps_for(project, branch, source)
        app_instances.check_branch(project, commit, version)
    except projects.ProjectError as error:
        _refuse(error)
    if cannot := framework.server_problem():
        log("instance creation refused (this server)", ok=False, detail=cannot.text[:300])
        abort(409, cannot.text)
    pauses = stage != stages.PRODUCTION and bool(stages.defaults(stage)["auto_pause"])
    switches = {"delete_after_days": projects.lifetime_days(project, stage), "auto_pause": pauses}
    with quotas.LOCK, projects.LOCK:  # as for every branch: it gets a second one only when that is asked for
        now = projects.get(project_id)
        if now is None:
            abort(404, "This project was deleted.")
        members = projects.by_branch(project_id).get(branch, [])
        if members and not another:
            log("instance creation refused (the branch has one)", ok=False, detail=f"{project_id} {branch}")
            if jobs.creating(members[0]):
                abort(
                    409, f"An instance of this branch is already being created ({members[0]}). Wait for it, or open it."
                )
            abort(409, f'{branch} has an instance already ({members[0]}). Open it, or send "another": true to create one more.')  # fmt: skip
        instances_api.refuse_unlinked("creating instances", "instance creation refused (panel not linked)")
        waits = instances_api._refuse_over_capacity(
            "instance creation refused (running instances)", stage, g.user["name"]
        )
        instances_api._refuse_over_memory(stage, project_id, "", branch, framework)
        instances_api._refuse_production(switches, stage, project_id, "", branch)
        instances_api._claim_quota()
        try:
            plan = app_instances.plan(now, branch, stage, g.user["name"], switches, name, source)
        except projects.ProjectError as error:
            _refuse(error)
        copied = f", a safe copy of {source}" if source else ""
        used = ", ".join(f"{app['name']} {app['ref']}" for app in apps)
        chosen = f"{framework.manifest.name} {version}, {stage}{copied}: {used}"[:300]
        return instances_api._begin(plan, waits, None, chosen, chosen)


def start_staging(project: Mapping[str, Any], branch: str) -> dict[str, Any]:
    """The instance of a staging branch just made from the panel, as projects._start_staging_instance gives it: a safe copy
    of production, or none with the reason, which Try again starts later."""
    project_id = str(project["id"])
    members = projects.by_branch(project_id).get(branch, [])
    if members:
        return {"instance": members[0], "note": ""}
    heads, _, error = branches.heads(project, refresh=True)
    try:
        if error or branch not in heads:
            abort(502, error or "The branch is not in the repository yet.")
        _create(project, branch, stages.STAGING, heads[branch])
    except HTTPException as refused:
        note = f"No instance was started: {refused.description}"
        log("instance creation refused (new branch from the panel)", ok=False,
            detail=f"{project_id} {branch}: {note}"[:300])  # fmt: skip
        return {"instance": None, "note": note, "retry": True}
    builds.stage_changed(
        project_id, branch, stages.DEVELOPMENT, stages.STAGING, g.user["name"], reason="Created from the panel."
    )
    found = projects.by_branch(project_id).get(branch, [])
    return {"instance": found[0] if found else None, "note": "Started with a safe copy of production's data."}
