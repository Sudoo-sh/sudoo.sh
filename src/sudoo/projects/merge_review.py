"""The merge review: what merging one branch of a project into another brings, before anyone merges it.

A branch dropped onto another in the project's workspace (or Merge into... in its menu) opens the review. It only
reads: the commits ahead and behind, the changed files and Odoo modules (projects/compare.py, the panel's own copy of
the repository, else GitHub's compare API), whether it merges cleanly (git computes the merge in memory,
mirror.merge_check; unknown when only GitHub's compare answered), the target branch's latest build, and for a
production target the pre-promotion checklist (projects/promotion.py, mode "merge"). With it come the git commands
and a pre-filled pull request page on github.com, where the person merges with their own rights: no GitHub App
permission is needed for any of that. BRANCH_MERGE_REVIEW switches the review off (the git commands remain).

Two writes can be offered, each off by default and each only where GitHub reports the right is real (read from the
installation before the button is drawn, and again, uncached, before the write; branch_create.access):

    Open a pull request  BRANCH_MERGE_PR_BY_PANEL; the App needs Pull requests: write. POST /repos/{repo}/pulls with a
                         token minted for this one call, limited to the one repository and to Pull requests: write.
                         GitHub's reviews, checks and branch protection then decide; the panel never merges it.
    Merge                BRANCH_MERGE_BY_PANEL; the App needs Contents: write. POST /repos/{repo}/merges of the
                         reviewed commit (the source's head when the review was made: a source that moved since is
                         refused, so nothing unreviewed is merged), with a token limited to Contents: write on the one
                         repository. Branch protection and rulesets can still refuse it, which is correct. Never into
                         a production branch unless BRANCH_MERGE_PRODUCTION_ALLOWED (off): production changes through
                         a pull request or the panel's production flow. A merge is not undone by the panel (no force
                         push, no ref moved back); the target builds as on any push.

The routes (web/v1/promotion.py) check the rights: reading needs instances.view in both branches; a write needs the
target stage's update right (instances.update in the target branch), and a production target also projects.manage
there, "confirm_production" and the "Confirm it's you" window. Every write and refusal is audit-logged.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urlencode

from sudoo import projects
from sudoo.config import settings
from sudoo.instances import stages
from sudoo.projects import branch_create, branches, compare, promotion
from sudoo.repo_guard import github as guard
from sudoo.repos import github_app, mirror
from sudoo.repos.github_app import GitHubError

PULL_REQUESTS, CONTENTS = "pull_requests", "contents"
OFF, NO_RIGHT, PRODUCTION = "off", "no_right", "production"
CLEAN, CONFLICTS, UNKNOWN, UP_TO_DATE = "clean", "conflicts", "unknown", "up_to_date"
ROLLBACK = (
    "A pull request can be closed on GitHub without merging. A merge cannot be undone by the panel: it never force "
    "pushes or moves a branch back. The target builds as on any push; production keeps its backup and its rollback."
)


class MergeError(Exception):
    """A refusal or a failure, in a sentence for people. `status`: the HTTP status; `extra`: e.g. the access state."""

    def __init__(self, message: str, status: int = 409, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.extra = extra


# ------------------------------------------------------------------------------------------------ links and commands


def links(project: Mapping[str, Any], source: str, target: str) -> dict[str, str]:
    """The GitHub compare page, and the pre-filled "new pull request" page of `source` into `target`."""
    repository = str(project["repository"])
    path = f"https://github.com/{repository}/compare/{quote(target, safe='')}...{quote(source, safe='')}"
    query = urlencode({"expand": "1", "title": f"Merge {source} into {target}"})
    return {"compare": path, "pull_request": f"{path}?{query}"}


def commands(source: str, target: str) -> str:
    """The git commands that merge `source` into `target` on a person's own computer."""
    return (
        f"git fetch origin && git checkout {target} && git pull --ff-only origin {target} && "
        f"git merge --no-ff origin/{source} && git push origin {target}"
    )


# ------------------------------------------------------------------------------------------------ what is offered


def _offer(project: Mapping[str, Any], switched_on: bool, may: bool, permission: str) -> dict[str, Any]:
    if not switched_on:
        return {"available": False, "state": OFF, "message": ""}
    if not may:
        return {"available": False, "state": NO_RIGHT, "message": ""}
    found = branch_create.access(project, permission=permission)
    shown = found["state"] in (branch_create.READ_ONLY, branch_create.NOT_IN_INSTALLATION)
    return {
        "available": found["state"] == branch_create.WRITE,
        "state": found["state"],
        "message": found["message"] if shown else "",
    }


def actions(project: Mapping[str, Any], target_stage: str, may: bool = True) -> dict[str, dict[str, Any]]:
    """Whether the review may draw Open a pull request and Merge: {"pull_request", "merge"}, each {"available",
    "state" ("off", "no_right", "production", or branch_create's access states), "message"}."""
    merge = _offer(project, bool(settings.branch_merge_by_panel), may, CONTENTS)
    if (
        merge["state"] not in (OFF, NO_RIGHT)
        and target_stage == stages.PRODUCTION
        and not settings.branch_merge_production_allowed
    ):
        merge = {"available": False, "state": PRODUCTION, "message": ""}
    return {
        "pull_request": _offer(project, bool(settings.branch_merge_pr_by_panel), may, PULL_REQUESTS),
        "merge": merge,
    }


# ------------------------------------------------------------------------------------------------ the review


def _mergeable(project: Mapping[str, Any], result: Mapping[str, Any]) -> dict[str, Any]:
    if int(result.get("ahead") or 0) == 0:
        return {"state": UP_TO_DATE, "conflicts": []}
    if result.get("source") != "git":
        return {"state": UNKNOWN, "conflicts": []}
    try:
        found = mirror.merge_check(
            mirror.folder(f"https://github.com/{project['repository']}"),
            str(result["base"]["sha"]),
            str(result["head"]["sha"]),
        )
    except mirror.GitError:
        return {"state": UNKNOWN, "conflicts": []}
    return {"state": CLEAN if found["clean"] else CONFLICTS, "conflicts": list(found["conflicts"])}


def target_stage(project: Mapping[str, Any], branch: str) -> str:
    return projects.branch_stage(project, branch, projects.by_branch(str(project["id"])).get(branch, []))


def review(
    project: Mapping[str, Any],
    source: str,
    target: str,
    user: Mapping[str, Any] | None = None,
    may: bool = True,
    refresh: bool = False,
) -> dict[str, Any]:
    """What merging `source` into `target` brings. Raises MergeError (400 the same branch, 404 a missing one)."""
    if not settings.branch_merge_review:
        raise MergeError("The merge review is switched off (BRANCH_MERGE_REVIEW). Use the git commands.", 409)
    if source == target:
        raise MergeError("Choose two different branches: a branch cannot be merged into itself.", 400)
    try:
        result = compare.compare(project, target, source, refresh=refresh)
    except compare.CompareError as error:
        raise MergeError(str(error), error.status) from None
    stage = target_stage(project, target)
    production = stage == stages.PRODUCTION
    checklist = None
    if production:
        found = promotion.check(project, source, user, merge=True)
        checklist = {k: found[k] for k in ("items", "blocked", "blocking")}
    return {
        "source": {"branch": source, "sha": result["head"]["sha"]},
        "target": {"branch": target, "sha": result["base"]["sha"], "stage": stage},
        "ahead": result["ahead"],
        "behind": result["behind"],
        "commits": result["commits"],
        "files_changed": result["files_changed"],
        "modules": result["modules"],
        "migrations": result["migrations"],
        **({"app": result["app"]} if result.get("app") else {}),
        "mergeable": _mergeable(project, result),
        "target_build": promotion.build_item(str(project["id"]), target),
        "production": production,
        "checklist": checklist,
        "links": links(project, source, target),
        "commands": commands(source, target),
        "actions": actions(project, stage, may),
        "rollback": ROLLBACK,
    }


# ------------------------------------------------------------------------------------------------ the writes


def _refuse_for_access(found: Mapping[str, str], label: str) -> None:
    if found["state"] == branch_create.WRITE:
        return
    if found["state"] == branch_create.UNKNOWN:
        raise MergeError(
            "The panel could not check what the GitHub App may do on this repository, so it changed nothing. Use the "
            "GitHub page or the git commands, or try again in a moment.",
            409,
            state=branch_create.UNKNOWN,
        )
    raise MergeError(
        f"The GitHub App does not have {label}: write on this repository (any more), so the panel changed nothing. "
        f"Use the GitHub page or the git commands, or give the App {label}: write on GitHub.",
        409,
        state=found["state"],
    )


def _heads(project: Mapping[str, Any], *names: str) -> dict[str, str]:
    found, _, error = branches.heads(project, refresh=True)
    if error:
        raise MergeError(f"GitHub's branches could not be read ({error}). Nothing was changed.", 502)
    for name in names:
        if name not in found:
            raise MergeError(f"{project['repository']} has no branch {name} on GitHub.", 404)
    return found


def _token(project: Mapping[str, Any], permission: str) -> str:
    repository = str(project["repository"])
    return guard.token(repository.partition("/")[0], {permission: "write"}, repository)


def _lost_access(label: str) -> MergeError:
    branch_create.forget()
    return MergeError(
        f"GitHub refused: the App may no longer have {label}: write on this repository. Nothing was changed. Use the "
        "GitHub page or the git commands.",
        409,
        state=branch_create.READ_ONLY,
    )


def pull_request(
    project: Mapping[str, Any], source: str, target: str, user: str, title: str = "", body: str = ""
) -> dict[str, Any]:
    """Open a pull request of `source` into `target` on GitHub: {"number", "url"}. Raises MergeError."""
    if not settings.branch_merge_pr_by_panel:
        raise MergeError("Opening pull requests from the panel is switched off (BRANCH_MERGE_PR_BY_PANEL).", 409)
    if source == target:
        raise MergeError("Choose two different branches.", 400)
    _refuse_for_access(branch_create.access(project, refresh=True, permission=PULL_REQUESTS), "Pull requests")
    _heads(project, source, target)
    repository = str(project["repository"])
    try:
        bearer = _token(project, PULL_REQUESTS)
        made = github_app.request(
            "POST", f"/repos/{repository}/pulls", bearer=bearer,
            body={
                "title": title.strip() or f"Merge {source} into {target}",
                "head": source,
                "base": target,
                "body": body.strip() or f"Opened from the Sudoo.sh panel by {user} after its merge review.",
                "maintainer_can_modify": False,
            },
        )  # fmt: skip
    except GitHubError as error:
        text = str(error).lower()
        if error.status == 422 and "already exists" in text:
            raise MergeError(f"A pull request of {source} into {target} is open already on GitHub.", 409) from None
        if error.status == 422 and "no commits" in text:
            raise MergeError(
                f"{target} has every commit of {source} already: there is nothing to merge.", 409
            ) from None
        if error.status in (401, 403, 404):
            raise _lost_access("Pull requests") from None
        raise MergeError(f"GitHub could not open the pull request ({error}). Nothing was changed.", 502) from None
    return {"number": int(made.get("number") or 0), "url": str(made.get("html_url") or "")}


def merge(project: Mapping[str, Any], source: str, target: str, user: str, head_sha: str) -> dict[str, Any]:
    """Merge the reviewed commit `head_sha` of `source` into `target` on GitHub: {"merged", "sha", "message"}."""
    if not settings.branch_merge_by_panel:
        raise MergeError("Merging from the panel is switched off (BRANCH_MERGE_BY_PANEL). Open a pull request.", 409)
    if source == target:
        raise MergeError("Choose two different branches.", 400)
    if target_stage(project, target) == stages.PRODUCTION and not settings.branch_merge_production_allowed:
        raise MergeError(
            f"{target} is a production branch: the panel never merges into production "
            "(BRANCH_MERGE_PRODUCTION_ALLOWED). Open a pull request, or use the panel's production flow.",
            409,
        )
    _refuse_for_access(branch_create.access(project, refresh=True, permission=CONTENTS), "Contents")
    heads = _heads(project, source, target)
    if heads[source] != head_sha:
        raise MergeError(
            f"{source} has new commits since the review ({heads[source][:7]}, reviewed {head_sha[:7]}). Review it "
            "again before merging: nothing was changed.",
            409,
            moved=True,
        )
    repository = str(project["repository"])
    try:
        bearer = _token(project, CONTENTS)
        done = github_app.request(
            "POST", f"/repos/{repository}/merges", bearer=bearer,
            body={"base": target, "head": head_sha,
                  "commit_message": f"Merge {source} into {target} (by {user}, from the Sudoo.sh panel)"},
        )  # fmt: skip
    except GitHubError as error:
        text = str(error).lower()
        if "protect" in text or "rule" in text:
            raise MergeError(
                f"GitHub refused the merge: {target}'s branch protection or rulesets do not allow it. Open a pull "
                "request instead. Nothing was changed.",
                409,
            ) from None
        if error.status == 409:
            raise MergeError(
                f"GitHub found a merge conflict between {source} and {target}. Nothing was changed: resolve it with "
                "the git commands or in a pull request.",
                409,
            ) from None
        if error.status in (401, 403):
            raise _lost_access("Contents") from None
        if error.status == 404:
            raise MergeError(f"GitHub does not know {target} or {source} any more. Nothing was changed.", 404) from None
        raise MergeError(f"GitHub could not merge ({error}). Nothing was changed.", 502) from None
    branches.forget(str(project["id"]))
    if not done:
        return {"merged": False, "sha": heads[target], "message": f"{target} has every commit of {source} already."}
    return {"merged": True, "sha": str(done.get("sha") or ""), "message": f"{source} was merged into {target}."}
