"""The merge review (projects/merge_review.py, GET/POST /api/v1/projects/<id>/merge-review...): what merging one branch
into another brings, read only; the pre-filled GitHub page and the git commands; and the two writes, each off by
default and each only where GitHub reports the right is real: open a pull request (Pull requests: write) and merge the
reviewed commit (Contents: write), never into production unless BRANCH_MERGE_PRODUCTION_ALLOWED. GitHub is never
called: its REST calls, the comparison and git are replaced by a fake."""

from __future__ import annotations

import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.config import Settings, live, settings
from sudoo.instances import stages
from sudoo.projects import branch_create, compare, merge_review, promotion
from sudoo.repos import github, github_app, mirror
from sudoo.repos.github_app import GitHubError
from sudoo.storage import storage

REPOSITORY = "Acme/erp"
MAIN, DEV = "a" * 40, "b" * 40
Client = tuple[FlaskClient, dict[str, str]]


class FakeGitHub:
    def __init__(self) -> None:
        self.permissions: dict[str, str] = {"contents": "write", "pull_requests": "write", "metadata": "read"}
        self.heads: dict[str, str] = {"main": MAIN, "dev": DEV, "staging": "c" * 40}
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []
        self.tokens: list[dict[str, Any]] = []
        self.refusal: GitHubError | None = None
        self.merge_answer: Any = {"sha": "d" * 40}

    def request(self, method: str, path: str, *, bearer: str | None = None, body: dict[str, Any] | None = None,
                timeout: float = 20) -> Any:  # fmt: skip
        self.calls.append((method, path, body))
        if path == "/app/installations/7":
            return {"id": 7, "permissions": dict(self.permissions), "repository_selection": "all"}
        if path == "/app/installations/7/access_tokens":
            self.tokens.append(body or {})
            return {"token": "ghs_secret"}
        if path == f"/repos/{REPOSITORY}/pulls" and method == "POST":
            if self.refusal:
                raise self.refusal
            return {"number": 42, "html_url": f"https://github.com/{REPOSITORY}/pull/42"}
        if path == f"/repos/{REPOSITORY}/merges" and method == "POST":
            if self.refusal:
                raise self.refusal
            return self.merge_answer
        raise GitHubError("not faked: " + path, 404)

    def read_heads(self, address: str) -> tuple[dict[str, str], str | None, str | None]:
        return dict(self.heads), "main", None

    def writes(self) -> list[tuple[str, str, dict[str, Any] | None]]:
        return [c for c in self.calls if c[0] == "POST" and "access_tokens" not in c[1]]


COMPARED = {
    "ahead": 3, "behind": 1, "files_changed": 5, "source": "git",
    "commits": [{"sha": "bbbbbbb", "full_sha": DEV, "subject": "Add invoices", "author": "Ada", "when": ""}],
    "modules": {"added": [{"name": "acme_new", "version": "18.0.1.0.0"}], "removed": [], "known": True,
                "changed": [{"name": "acme_sale", "from": "18.0.1.0", "to": "18.0.1.1", "bump": "up"}]},
    "migrations": [],
}  # fmt: skip


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeGitHub]:
    gh = FakeGitHub()
    record = {"id": 7, "account": "Acme", "permissions": gh.permissions}
    monkeypatch.setattr(github_app, "connected", lambda: True)
    monkeypatch.setattr(github_app, "request", gh.request)
    monkeypatch.setattr(github_app, "app_jwt", lambda: "jwt")
    monkeypatch.setattr(github_app, "installation_for", lambda owner: 7 if owner.lower() == "acme" else None)
    monkeypatch.setattr(github_app, "installations", lambda: [record])
    monkeypatch.setattr(github, "heads", gh.read_heads)
    compared: list[tuple[str, str]] = []

    def fake_compare(project: Any, base: str, head: str, refresh: bool = False) -> dict[str, Any]:
        compared.append((base, head))
        if head not in gh.heads or base not in gh.heads:
            raise compare.CompareError(f"{REPOSITORY} has no branch {head} on GitHub.", 404)
        return {**COMPARED, "base": {"branch": base, "sha": gh.heads[base]}, "head": {"branch": head,
                "sha": gh.heads[head]}, "github_url": compare.github_url(project, base, head)}  # fmt: skip

    monkeypatch.setattr(compare, "compare", fake_compare)
    monkeypatch.setattr(mirror, "merge_check", lambda path, base, head: {"clean": True, "conflicts": []})
    monkeypatch.setattr(mirror, "folder", lambda address: Path("/nonexistent"))
    gh.compared = compared  # type: ignore[attr-defined]
    branch_create.forget()
    found = projects.create(repository=REPOSITORY, odoo_version="18.0", edition="community", origin="linked", user="t")
    projects.record_branch(found["id"], "main", stage=stages.PRODUCTION)
    projects.record_branch(found["id"], "staging", stage=stages.STAGING)
    gh.project_id = found["id"]  # type: ignore[attr-defined]
    yield gh
    for key in list(storage().all(projects.COLLECTION)):
        projects.remove(key)
    live.change(dict.fromkeys(live.overrides()))
    branch_create.forget()


def _project(gh: FakeGitHub) -> dict[str, Any]:
    found = projects.get(gh.project_id)  # type: ignore[attr-defined]
    assert found is not None
    return found


# --------------------------------------------------------------------------------------------- the settings


def test_the_writes_are_off_by_default_and_the_review_on() -> None:
    fresh = Settings()
    assert fresh.branch_merge_review is True
    assert fresh.branch_merge_pr_by_panel is False and fresh.branch_merge_by_panel is False
    assert fresh.branch_merge_production_allowed is False


# --------------------------------------------------------------------------------------------- the review


def test_the_review_says_what_merging_brings(fake: FakeGitHub) -> None:
    found = merge_review.review(_project(fake), "dev", "staging")
    assert fake.compared == [("staging", "dev")]  # what merging dev (head) into staging (base) brings
    assert found["ahead"] == 3 and found["behind"] == 1 and found["files_changed"] == 5
    assert found["modules"]["added"][0]["name"] == "acme_new" and found["commits"][0]["subject"] == "Add invoices"
    assert found["mergeable"] == {"state": "clean", "conflicts": []}
    assert found["source"] == {"branch": "dev", "sha": DEV}
    assert found["target"] == {"branch": "staging", "sha": "c" * 40, "stage": "staging"}
    assert found["production"] is False and found["checklist"] is None
    assert fake.writes() == []  # the review only reads


def test_the_review_gives_the_prefilled_github_page_and_the_commands(fake: FakeGitHub) -> None:
    found = merge_review.review(_project(fake), "dev", "staging")
    assert found["links"]["pull_request"].startswith(f"https://github.com/{REPOSITORY}/compare/staging...dev?expand=1")
    assert "title=Merge+dev+into+staging" in found["links"]["pull_request"]
    assert found["links"]["compare"] == f"https://github.com/{REPOSITORY}/compare/staging...dev"
    assert found["commands"] == (
        "git fetch origin && git checkout staging && git pull --ff-only origin staging && "
        "git merge --no-ff origin/dev && git push origin staging"
    )


def test_branch_names_with_slashes_are_quoted_in_the_github_page() -> None:
    project = {"repository": REPOSITORY}
    links = merge_review.links(project, "feature/a b", "main")
    assert links["pull_request"].startswith(f"https://github.com/{REPOSITORY}/compare/main...feature%2Fa%20b?expand=1")


def test_conflicts_are_listed(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mirror, "merge_check", lambda path, base, head: {"clean": False, "conflicts": ["a.py"]})
    assert merge_review.review(_project(fake), "dev", "staging")["mergeable"] == {
        "state": "conflicts", "conflicts": ["a.py"]
    }  # fmt: skip


def test_an_unreadable_merge_check_is_unknown_never_a_failure(
    fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(path: Any, base: str, head: str) -> dict[str, Any]:
        raise mirror.GitError("git could not read the repository.")

    monkeypatch.setattr(mirror, "merge_check", broken)
    assert merge_review.review(_project(fake), "dev", "staging")["mergeable"]["state"] == "unknown"


def test_a_comparison_made_through_github_cannot_say_whether_it_merges(
    fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = compare.compare
    monkeypatch.setattr(compare, "compare", lambda *a, **k: {**real(*a, **k), "source": "github"})
    called: list[int] = []
    monkeypatch.setattr(mirror, "merge_check", lambda *a: called.append(1) or {"clean": True, "conflicts": []})
    assert merge_review.review(_project(fake), "dev", "staging")["mergeable"]["state"] == "unknown" and called == []


def test_nothing_ahead_is_up_to_date(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    real = compare.compare
    monkeypatch.setattr(compare, "compare", lambda *a, **k: {**real(*a, **k), "ahead": 0})
    assert merge_review.review(_project(fake), "dev", "staging")["mergeable"]["state"] == "up_to_date"


def test_a_production_target_shows_the_checklist(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    def check(project: Any, branch: str, user: Any = None, **kw: Any) -> dict[str, Any]:
        seen.append({"branch": branch, **kw})
        return {"items": [{"key": "build", "status": "ok", "text": "fine"}], "blocked": [], "blocking": False}

    monkeypatch.setattr(promotion, "check", check)
    found = merge_review.review(_project(fake), "staging", "main")
    assert found["production"] is True and found["target"]["stage"] == "production"
    assert found["checklist"]["items"][0]["key"] == "build" and seen == [{"branch": "staging", "merge": True}]


def test_the_target_build_is_the_latest_one(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(promotion, "build_item", lambda project_id, branch: {"key": "build", "branch": branch})
    assert merge_review.review(_project(fake), "dev", "staging")["target_build"] == {
        "key": "build",
        "branch": "staging",
    }


def test_the_same_branch_twice_is_refused(fake: FakeGitHub) -> None:
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.review(_project(fake), "dev", "dev")
    assert refused.value.status == 400


def test_a_missing_branch_is_404(fake: FakeGitHub) -> None:
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.review(_project(fake), "gone", "staging")
    assert refused.value.status == 404


def test_the_review_switched_off(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_review", False)
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.review(_project(fake), "dev", "staging")
    assert refused.value.status == 409 and "BRANCH_MERGE_REVIEW" in str(refused.value)


# --------------------------------------------------------------------------------------------- what is offered


def test_by_default_neither_write_is_offered(fake: FakeGitHub) -> None:
    found = merge_review.actions(_project(fake), "staging")
    assert found["pull_request"] == {"available": False, "state": "off", "message": ""}
    assert found["merge"] == {"available": False, "state": "off", "message": ""}
    assert fake.calls == []  # nothing is asked of GitHub while both are off


def test_each_write_is_offered_where_github_grants_it(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    found = merge_review.actions(_project(fake), "staging")
    assert found["pull_request"]["available"] is True and found["merge"]["available"] is True
    branch_create.forget()
    fake.permissions.update(pull_requests="read", contents="read")
    found = merge_review.actions(_project(fake), "staging")
    assert found["pull_request"]["state"] == "read_only" and "Pull requests" in found["pull_request"]["message"]
    assert found["merge"]["state"] == "read_only" and "Contents" in found["merge"]["message"]
    assert not found["pull_request"]["available"] and not found["merge"]["available"]


def test_merge_is_never_offered_into_production_by_default(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    found = merge_review.actions(_project(fake), stages.PRODUCTION)["merge"]
    assert found["available"] is False and found["state"] == "production"
    monkeypatch.setattr(settings, "branch_merge_production_allowed", True)
    assert merge_review.actions(_project(fake), stages.PRODUCTION)["merge"]["available"] is True


def test_without_the_right_nothing_is_offered(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    found = merge_review.actions(_project(fake), "staging", may=False)
    assert found["pull_request"]["state"] == "no_right" and found["merge"]["state"] == "no_right"


# --------------------------------------------------------------------------------------------- the pull request


def test_a_pull_request_needs_the_setting(fake: FakeGitHub) -> None:
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.pull_request(_project(fake), "dev", "staging", "ada")
    assert refused.value.status == 409 and "BRANCH_MERGE_PR_BY_PANEL" in str(refused.value) and fake.writes() == []


def test_a_pull_request_is_opened_with_a_narrow_token(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    found = merge_review.pull_request(_project(fake), "dev", "staging", "ada", title="", body="")
    assert found == {"number": 42, "url": f"https://github.com/{REPOSITORY}/pull/42"}
    assert fake.writes() == [("POST", f"/repos/{REPOSITORY}/pulls", {
        "title": "Merge dev into staging", "head": "dev", "base": "staging",
        "body": "Opened from the Sudoo.sh panel by ada after its merge review.", "maintainer_can_modify": False,
    })]  # fmt: skip
    assert fake.tokens == [{"permissions": {"pull_requests": "write", "metadata": "read"}, "repositories": ["erp"]}]


def test_a_pull_request_reads_the_access_again(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    assert merge_review.actions(_project(fake), "staging")["pull_request"]["available"] is True
    fake.permissions["pull_requests"] = "read"  # taken away after the dialog was opened
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.pull_request(_project(fake), "dev", "staging", "ada")
    assert refused.value.status == 409 and refused.value.extra["state"] == "read_only" and fake.writes() == []


def test_an_open_pull_request_is_said_plainly(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    fake.refusal = GitHubError("GitHub answered 422: A pull request already exists for Acme:dev.", 422)
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.pull_request(_project(fake), "dev", "staging", "ada")
    assert refused.value.status == 409 and "open already" in str(refused.value)


def test_github_refusing_the_pull_request_forgets_the_access(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    fake.refusal = GitHubError("GitHub answered 403: Resource not accessible by integration.", 403)
    with pytest.raises(merge_review.MergeError) as refused:
        merge_review.pull_request(_project(fake), "dev", "staging", "ada")
    assert refused.value.status == 409 and refused.value.extra["state"] == "read_only"
    fake.refusal = GitHubError("GitHub cannot be reached (OSError).")
    with pytest.raises(merge_review.MergeError) as failed:
        merge_review.pull_request(_project(fake), "dev", "staging", "ada")
    assert failed.value.status == 502


# --------------------------------------------------------------------------------------------- the merge


def _merge(gh: FakeGitHub, source: str = "dev", target: str = "staging", sha: str = DEV) -> dict[str, Any]:
    return merge_review.merge(_project(gh), source, target, "ada", sha)


def test_a_merge_needs_the_setting(fake: FakeGitHub) -> None:
    with pytest.raises(merge_review.MergeError) as refused:
        _merge(fake)
    assert refused.value.status == 409 and "BRANCH_MERGE_BY_PANEL" in str(refused.value) and fake.writes() == []


def test_the_reviewed_commit_is_merged(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    assert _merge(fake) == {"merged": True, "sha": "d" * 40, "message": "dev was merged into staging."}
    assert fake.writes() == [("POST", f"/repos/{REPOSITORY}/merges", {
        "base": "staging", "head": DEV, "commit_message": "Merge dev into staging (by ada, from the Sudoo.sh panel)",
    })]  # fmt: skip
    assert fake.tokens == [{"permissions": {"contents": "write", "metadata": "read"}, "repositories": ["erp"]}]


def test_nothing_to_merge_is_said(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    fake.merge_answer = None  # GitHub's 204: the target has it already
    assert _merge(fake)["merged"] is False


def test_a_source_that_moved_since_the_review_is_refused(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    with pytest.raises(merge_review.MergeError) as refused:
        _merge(fake, sha="e" * 40)
    assert refused.value.status == 409 and "review it again" in str(refused.value).lower() and fake.writes() == []


def test_never_into_production_unless_allowed(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    with pytest.raises(merge_review.MergeError) as refused:
        _merge(fake, "staging", "main", "c" * 40)
    assert refused.value.status == 409 and "BRANCH_MERGE_PRODUCTION_ALLOWED" in str(refused.value)
    assert fake.writes() == [] and fake.tokens == []
    monkeypatch.setattr(settings, "branch_merge_production_allowed", True)
    assert _merge(fake, "staging", "main", "c" * 40)["merged"] is True


def test_conflicts_and_protection_are_told_apart(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    fake.refusal = GitHubError("GitHub answered 409: Merge conflict.", 409)
    with pytest.raises(merge_review.MergeError) as conflict:
        _merge(fake)
    assert conflict.value.status == 409 and "conflict" in str(conflict.value)
    fake.refusal = GitHubError("GitHub answered 409: Protected branch update failed for refs/heads/staging.", 409)
    with pytest.raises(merge_review.MergeError) as protected:
        _merge(fake)
    assert "protection" in str(protected.value) and "pull request" in str(protected.value)
    fake.refusal = GitHubError("GitHub answered 403: Resource not accessible by integration.", 403)
    with pytest.raises(merge_review.MergeError) as lost:
        _merge(fake)
    assert lost.value.extra["state"] == "read_only"


def test_a_merge_without_write_access_writes_nothing(fake: FakeGitHub, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    fake.permissions["contents"] = "read"
    with pytest.raises(merge_review.MergeError) as refused:
        _merge(fake)
    assert refused.value.extra["state"] == "read_only" and fake.writes() == [] and fake.tokens == []


# --------------------------------------------------------------------------------------------- git's own check


def _git(path: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, text=True).stdout.strip()


def test_merge_check_with_real_git(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "t@example.com")
    _git(tmp_path, "config", "user.name", "T")
    (tmp_path / "a.txt").write_text("one\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "one")
    base = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-qb", "clean")
    (tmp_path / "b.txt").write_text("new\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "b")
    clean = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-q", base)
    _git(tmp_path, "checkout", "-qb", "other")
    (tmp_path / "a.txt").write_text("two\n")
    _git(tmp_path, "commit", "-qam", "two")
    other = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "-q", base)
    _git(tmp_path, "checkout", "-qb", "third")
    (tmp_path / "a.txt").write_text("three\n")
    _git(tmp_path, "commit", "-qam", "three")
    third = _git(tmp_path, "rev-parse", "HEAD")
    assert mirror.merge_check(tmp_path, other, clean) == {"clean": True, "conflicts": []}
    assert mirror.merge_check(tmp_path, other, third) == {"clean": False, "conflicts": ["a.txt"]}
    with pytest.raises(mirror.GitError):
        mirror.merge_check(tmp_path, "not-a-sha", third)


# --------------------------------------------------------------------------------------------- the routes


def test_the_review_route(fake: FakeGitHub, admin: Client) -> None:
    client, _ = admin
    base = f"/api/v1/projects/{fake.project_id}/merge-review"  # type: ignore[attr-defined]
    answer = client.get(base + "?source=dev&target=staging")
    data = answer.get_json()["data"]
    assert answer.status_code == 200 and data["ahead"] == 3 and data["actions"]["merge"]["state"] == "off"
    assert client.get(base + "?source=dev&target=dev").status_code == 400
    assert client.get(base + "?source=gone&target=staging").status_code == 404


def test_the_pull_request_route_logs_it(fake: FakeGitHub, admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.core import audit

    client, headers = admin
    base = f"/api/v1/projects/{fake.project_id}/merge-review"  # type: ignore[attr-defined]
    off = client.post(base + "/pull-request", json={"source": "dev", "target": "staging"}, headers=headers)
    assert off.status_code == 409
    monkeypatch.setattr(settings, "branch_merge_pr_by_panel", True)
    answer = client.post(base + "/pull-request", json={"source": "dev", "target": "staging"}, headers=headers)
    assert answer.status_code == 201 and answer.get_json()["data"]["number"] == 42
    actions = [e["event"] for e in audit.latest(20)]
    assert "pull request opened from the merge review" in actions


def test_the_merge_route_into_production_asks_for_more(
    fake: FakeGitHub, admin: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    monkeypatch.setattr(settings, "branch_merge_production_allowed", True)
    base = f"/api/v1/projects/{fake.project_id}/merge-review"  # type: ignore[attr-defined]
    body = {"source": "staging", "target": "main", "head_sha": "c" * 40}
    unconfirmed = client.post(base + "/merge", json=body, headers=headers)
    assert unconfirmed.status_code == 400 and "confirm_production" in unconfirmed.get_json()["detail"]
    assert client.delete("/api/v1/session/confirm", headers=headers).status_code in (204, 404)  # no fresh check
    not_you = client.post(base + "/merge", json={**body, "confirm_production": True}, headers=headers)
    assert not_you.status_code == 403 and not_you.get_json()["code"] == "confirm_required"
    assert fake.writes() == []


def test_the_merge_route_into_staging(fake: FakeGitHub, admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    base = f"/api/v1/projects/{fake.project_id}/merge-review"  # type: ignore[attr-defined]
    answer = client.post(base + "/merge", json={"source": "dev", "target": "staging", "head_sha": DEV}, headers=headers)
    assert answer.status_code == 200 and answer.get_json()["data"]["merged"] is True
    bad = client.post(base + "/merge", json={"source": "dev", "target": "staging", "head_sha": "zz"}, headers=headers)
    assert bad.status_code == 400


def test_a_developer_cannot_merge_into_production(
    fake: FakeGitHub, operator: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = operator
    monkeypatch.setattr(settings, "branch_merge_by_panel", True)
    monkeypatch.setattr(settings, "branch_merge_production_allowed", True)
    base = f"/api/v1/projects/{fake.project_id}/merge-review"  # type: ignore[attr-defined]
    body = {"source": "staging", "target": "main", "head_sha": "c" * 40, "confirm_production": True}
    answer = client.post(base + "/merge", json=body, headers=headers)
    assert answer.status_code in (403, 404) and fake.writes() == []
