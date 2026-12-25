"""Projects whose repository is one app (the framework's capability "repository_app", docs/ERPNEXT_BRANCHES.md): the
instances of a branch run the framework, other apps at the versions the project chooses, and this app at the branch's
commit.

What the project keeps, beside its repository, is project["code"]:

    app        the app in the repository, by name
    supports   the versions it says it works with; [] when it does not say
    version    the version new instances get
    apps       the other apps of new instances, each {"name", "url", "ref"}

An instance of a branch has GIT_BRANCH in its .env like every other. What it runs exactly is the framework's
(Framework.apps_of). What a repository says is somebody's text: the framework checks it before any of it is kept.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sudoo import frameworks, projects
from sudoo.core.jobs import JobError
from sudoo.frameworks.base import Framework, RepositoryApp
from sudoo.instances import stages, store
from sudoo.repos import github, mirror

KEY = "code"
KEEP_ADDRESS = "ADDRESS_WITHOUT_BRANCH"
"""In the .env of an instance that got its branch later: its public address stays the one from before."""


class Refused(projects.ProjectError):
    """The repository, or what was chosen for it, cannot be used; the message is for people. `code` and `values` are the
    same for the web app, which says it in the reader's language."""

    def __init__(self, message: str, status: int = 409, code: str = "", **values: str) -> None:
        super().__init__(message, status)
        self.code, self.values = code, values


def _sentence(error: JobError) -> str:
    text = str(error)
    return " ".join(filter(None, (f"{text[:1].upper()}{text[1:].rstrip('.')}.", error.hint)))


def framework_for(framework_id: str) -> Framework | None:
    """The framework when its projects can have one app as their repository, else None."""
    try:
        found = frameworks.named(framework_id)
    except frameworks.UnknownFramework:
        return None
    return found if found.supports("repository_app") else None


def framework_of(project: Mapping[str, Any]) -> Framework | None:
    """The framework of a project whose repository is one app; None for every other project."""
    if projects.no_repository(project) or not code_of(project):
        return None
    return framework_for(projects.framework_of(project))


def code_of(project: Mapping[str, Any]) -> dict[str, Any]:
    return dict(project.get(KEY) or {})


def of_instance(name: str) -> tuple[dict[str, Any], Framework, str] | None:
    """(project, framework, app) of an instance that runs a branch of such a project; None for every other."""
    env = store.read_env(name) if store.exists(name) else {}
    if not env.get("GIT_BRANCH") or not env.get(frameworks.ENV_KEY):
        return None
    project = projects.get(env.get("PROJECT", ""))
    framework = framework_of(project) if project else None
    if project is None or framework is None or frameworks.id_of(env) != framework.manifest.id:
        return None
    return project, framework, str(code_of(project)["app"])


def commit_of(name: str) -> str:
    """The commit of the project's app that instance `name` runs; "" when it is no instance of a branch."""
    found = of_instance(name)
    if found is None:
        return ""
    _, framework, app = found
    return next((one["commit"] for one in framework.apps_of(store.read_env(name)) if one["name"] == app), "")


# ---------------------------------------------------------------- reading a repository


def address(repository: str) -> str:
    return f"https://github.com/{repository}"


def read(framework: Framework, repository: str, commit: str) -> RepositoryApp:
    """The app of `repository` ("Owner/Repo") at a commit, read from the panel's own copy. Raises Refused."""
    try:
        path = mirror.refresh(address(repository))
        try:
            files = mirror.files_at(path, commit)
        except mirror.GitError:  # pushed since the copy was made
            path = mirror.refresh(address(repository), force=True)
            files = mirror.files_at(path, commit)
        return framework.repository_app(files, mirror.reader(path, commit))
    except mirror.GitError as error:
        raise Refused(str(error), 502) from None
    except JobError as error:
        info = error.info or {}
        raise Refused(_sentence(error), 409, str(info.get("code") or ""), **(info.get("values") or {})) from None


def look(framework: Framework, repository: str) -> tuple[RepositoryApp, dict[str, str], str]:
    """(the app on the default branch, the branches with their commits, the default branch). Raises Refused."""
    heads, default, error = github.heads(address(repository))
    if error:
        raise Refused(error, 400)
    if not heads:
        raise Refused("This repository is empty. Push the app to it first.", 409, "repository_empty")
    branch = default if default in heads else sorted(heads)[0]
    return read(framework, repository, heads[str(branch)]), heads, str(branch)


# ---------------------------------------------------------------- the version and the other apps


def versions(framework: Framework, found: RepositoryApp) -> list[str]:
    """The versions offered for this app: those of the framework, without the ones it says it does not work with."""
    return [one for one in framework.versions() if not found.supports or one in found.supports]


def suggested(framework: Framework, found: RepositoryApp, repository: str, project_id: str = "") -> dict[str, Any]:
    """{"version", "apps"} to begin with: as the project's production instance has them, else its first one, else the
    newest releases of the apps that are offered. Raises Refused."""
    offered = versions(framework, found)
    if not offered:
        raise Refused(
            f"{found.name} works with version {', '.join(found.supports)}, and this panel offers "
            f"{', '.join(framework.versions())}.",
            409,
            "app_not_offered",
            app=found.name,
            supports=", ".join(found.supports),
            offered=", ".join(framework.versions()),
        )
    names = [name for name in projects.instances(project_id) if store.exists(name)] if project_id else []
    envs = [env for env in map(store.read_env, names) if frameworks.id_of(env) == framework.manifest.id]
    for env in sorted(envs, key=lambda env: not stages.is_production(env)):
        version, apps = framework.version_of(env), _others(framework.apps_of(env), found.name)
        if version in offered and apps:
            return {"version": version, "apps": apps}
    version = offered[-1]
    chosen = []
    for one in framework.offered_apps(version):
        if one.get("releases"):
            chosen.append({"name": one["name"], "url": one["url"], "ref": one["releases"][0]})
        elif one.get("required"):
            raise Refused(f"The releases of {one['name']} could not be read. {one.get('problem') or ''}".strip(), 502)
    return {"version": version, "apps": chosen}


def _others(apps: Iterable[Mapping[str, str]], app: str) -> list[dict[str, str]]:
    return [{key: one[key] for key in ("name", "url", "ref")} for one in apps if one["name"] != app]


def checked(
    framework: Framework, found: RepositoryApp, repository: str, version: str, apps: Iterable[Mapping[str, str]]
) -> dict[str, Any]:
    """What the project keeps for these choices. Raises Refused when they do not go together."""
    others = list(apps)
    title = framework.manifest.name
    if version not in framework.versions():
        raise Refused(f"Choose a version of {title} from the list.", 400)
    if found.supports and version not in found.supports:
        raise Refused(
            f"{found.name} works with version {', '.join(found.supports)}, not with {version}.", 409,
            "app_version", app=found.name, supports=", ".join(found.supports), version=version,
        )  # fmt: skip
    names = {one["name"] for one in others}
    if found.name in names:
        raise Refused(f"{found.name} comes from the project's repository: leave it out of the other apps.", 400)
    missing = [name for name in found.requires if name not in names]
    if missing:
        raise Refused(
            f"{found.name} needs the app {', '.join(missing)}, which is not among the project's apps.", 409,
            "app_needs", app=found.name, missing=", ".join(missing),
        )  # fmt: skip
    ours = {"name": found.name, "url": address(repository), "ref": "main"}  # stands for any branch
    problem = framework.apps_problem([*others, ours], version)
    if problem:
        raise Refused(problem, 400)
    return {
        "app": found.name,
        "supports": list(found.supports),
        "version": version,
        "apps": _others(others, found.name),
    }


def describe(project: Mapping[str, Any]) -> dict[str, Any] | None:
    """project["code"] as the API shows it."""
    code = code_of(project)
    if not code:
        return None
    return {key: code.get(key) for key in ("app", "supports", "version", "apps")}


# ---------------------------------------------------------------- instances that are there already


def adoptable(project_id: str, framework: Framework, app: str, repository: str, heads: Iterable[str]) -> dict[str, str]:
    """{instance: branch} for the project's instances that already run `app` from a branch of `repository`. Where those
    of one branch are in different stages, only the ones of the highest: a branch has one stage."""
    there, wanted = set(heads), repository.lower()
    found: dict[str, tuple[str, str]] = {}
    for name in projects.instances(project_id):
        env = store.read_env(name) if store.exists(name) else {}
        if frameworks.id_of(env) != framework.manifest.id or env.get("GIT_BRANCH"):
            continue
        for one in framework.apps_of(env):
            ours = one["name"] == app and github.repo_id(one["url"]) == wanted
            if ours and one["ref"] in there and framework.branch_problem(one["ref"]) is None:
                found[name] = (one["ref"], stages.of(env))
    highest: dict[str, int] = {}
    for branch, stage in found.values():
        highest[branch] = max(highest.get(branch, 0), projects.STAGE_RANK[stage])
    return {name: branch for name, (branch, stage) in found.items() if projects.STAGE_RANK[stage] == highest[branch]}


def adopt(project_id: str, instances: Mapping[str, str], user: str) -> None:
    """These instances become those of their branch. Only their .env and the project's records change: nothing is
    restarted, and their public address stays."""
    for name, branch in instances.items():
        stage = stages.of(store.read_env(name))
        store.update_env(name, GIT_BRANCH=branch, **{KEEP_ADDRESS: "true"})
        projects.record_branch(project_id, branch, stage=stage, changed_by=user)
