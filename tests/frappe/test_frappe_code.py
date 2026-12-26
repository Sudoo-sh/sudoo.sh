"""The apps of a Frappe instance and what newer commits of them need, with real repositories."""

from __future__ import annotations

import ipaddress
import subprocess
from pathlib import Path
from typing import Any

import pytest

from sudoo.config import Settings, settings
from sudoo.core import build_reasons
from sudoo.core.hints import friendly_hint
from sudoo.core.jobs import Job, JobError
from sudoo.frameworks.frappe import FrappeFramework, build_errors, code, images
from sudoo.frameworks.frappe.apps import App
from sudoo.frameworks.frappe.manifest import SITE
from sudoo.frameworks.update import Answer
from sudoo.repos import github, guarded_git

FRAPPE = App("frappe", "https://github.com/frappe/frappe", "v16.68.0", "a" * 40)
URL = "https://git.example.com/team/shop"


@pytest.fixture(autouse=True)
def public_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """No host name is looked up here."""
    monkeypatch.setattr(guarded_git, "_addresses", lambda host, port: [ipaddress.ip_address("93.184.216.34")])


def git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    return subprocess.run(
        ["git", "-C", str(folder), *identity, *args], check=True, capture_output=True, text=True
    ).stdout


def commit(folder: Path, **files: str) -> str:
    for name, text in files.items():
        path = folder / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(folder, "add", "-A")
    git(folder, "commit", "-q", "-m", "x")
    return git(folder, "rev-parse", "HEAD").strip()


@pytest.fixture
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "shop"
    folder.mkdir()
    git(folder, "init", "-q", "-b", "main")
    monkeypatch.setattr(images, "fetch_commit", lambda *args: None)  # every commit is there already
    (tmp_path / "frappe" / "frappe").mkdir(parents=True)
    (tmp_path / "frappe" / "frappe" / "hooks.py").write_text("")
    return folder


def needs(shop: Path, old: str, new: str) -> Answer:
    apps = (App("shop", URL, "main", old), App("shop", URL, "main", new))
    found = code.needs_of(Job("t", "t", "t", "t"), [apps], [FRAPPE, apps[1]], shop.parent, Settings())
    return found.migration


def test_what_a_real_change_needs(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="", shop__patches_dot_txt="", README_dot_md="a")
    second = commit(shop, README_dot_md="b")
    third = commit(shop, shop__patches_dot_txt="shop.patches.one")
    assert needs(shop, first, second) is Answer.NO
    assert needs(shop, second, third) is Answer.YES
    assert needs(shop, "b" * 40, third) is Answer.UNSURE  # the old commit is gone, after a forced push


def test_a_moved_file_counts_with_both_names(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="", shop__patches_dot_txt="shop.patches.one")
    (shop / "shop" / "patches.txt").rename(shop / "notes.txt")
    assert set(code.changed_paths(shop, first, commit(shop)) or ()) == {"shop/patches.txt", "notes.txt"}


def test_an_app_whose_hooks_cannot_be_read_is_unsure(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="broken (", README_dot_md="a")
    assert needs(shop, first, commit(shop, README_dot_md="b")) is Answer.UNSURE


def test_a_link_and_a_very_large_python_file_need_a_migration(shop: Path) -> None:
    first = commit(shop, shop__hooks_dot_py="", shop__orders_dot_py="")
    second = commit(shop, shop__orders_dot_py="x = 1\n")
    assert needs(shop, first, second) is Answer.NO
    third = commit(shop, shop__orders_dot_py="#" * (settings.code_check_max_file_kb * 1024 + 1))
    assert needs(shop, second, third) is Answer.UNSURE
    (shop / "shop" / "orders.py").unlink()
    (shop / "shop" / "orders.py").symlink_to("/etc/hostname")
    assert needs(shop, second, commit(shop)) is Answer.UNSURE


def test_a_branch_is_followed_and_a_release_is_not(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github, "heads", lambda url, options=(): ({"main": "c" * 40}, "main", None))
    old = App("shop", URL, "main", "b" * 40)
    assert [app.commit[0] for app in code.newest([FRAPPE, old], Settings())] == ["a", "c"]
    monkeypatch.setattr(github, "heads", lambda url, options=(): ({}, None, "The panel has no access to it."))
    with pytest.raises(JobError, match="code of shop could not be read"):
        code.newest([FRAPPE, old], Settings())


@pytest.mark.parametrize(
    ("answer", "found"),
    [
        (({"other": "c" * 40}, "other", None), {"code": "branch_missing", "app": "shop (main)", "branch": "main"}),
        (({}, None, "The panel has no access to it."), {"code": "no_access", "app": "shop (main)"}),
        (({}, None, "Connection timed out"), {"code": "app_download", "app": "shop (main)"}),
    ],
)
def test_why_a_branch_cannot_be_followed_is_there_as_data(
    monkeypatch: pytest.MonkeyPatch, answer: Any, found: dict[str, str]
) -> None:
    monkeypatch.setattr(code.images, "RETRY_SECONDS", 0)
    monkeypatch.setattr(github, "heads", lambda url, options=(): answer)
    with pytest.raises(JobError) as raised:
        code.newest([App("shop", URL, "main", "b" * 40)], Settings())
    assert raised.value.info == {"key": "build", "reasons": [found | {"urls": URL}]}


def test_a_refused_address_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guarded_git, "_addresses", lambda host, port: [ipaddress.ip_address("10.0.0.5")])
    with pytest.raises(JobError) as raised:
        code.newest([App("shop", URL, "main", "b" * 40)], Settings())
    (one,) = (raised.value.info or {})["reasons"]
    assert (one["code"], one["app"]) == ("address", "shop (main)")


def test_the_image_is_built_with_the_new_commits(shop: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = commit(shop, shop__hooks_dot_py="", README_dot_md="a")
    second = commit(shop, README_dot_md="b")
    env = {code.APPS: code.to_env([App("shop", URL, "main", first), FRAPPE])}
    monkeypatch.setattr(github, "heads", lambda url, options=(): ({"main": second}, "main", None))
    asked = []

    def ensure(job, recipe, apps, settings, inspect):  # type: ignore[no-untyped-def]
        asked.append([app.commit for app in apps])
        inspect(shop.parent)
        return "sudoo-frappe-apps:1"

    monkeypatch.setattr(images, "ensure", ensure)
    found = code.new_code(Job("t", "t", "t", "t"), env, "16", Settings())
    assert found is not None and found.image == "sudoo-frappe-apps:1" and asked == [["a" * 40, second]]
    assert found.needs.migration is Answer.NO
    assert code.new_code(Job("t", "t", "t", "t"), dict(found.values), "16", Settings()) is None

    git(shop, "checkout", "-q", first)
    conflict = commit(shop, shop__a_dot_py="<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> other\n")
    monkeypatch.setattr(github, "heads", lambda url, options=(): ({"main": conflict}, "main", None))
    with pytest.raises(JobError, match="unresolved merge conflicts"):
        code.new_code(Job("t", "t", "t", "t"), env, "16", Settings())


@pytest.fixture
def ready(shop: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The image with the new code is on this server already, and the code can be downloaded."""

    def fetch(job: Job, url: str, commit: str, folder: Path, branch: str, settings: Settings) -> None:
        subprocess.run(["git", "clone", "-q", str(shop.parent / folder.name), str(folder)], check=True)
        git(folder, "checkout", "-q", commit if folder.name == "shop" else "HEAD")

    frappe = shop.parent / "frappe"
    git(frappe, "init", "-q", "-b", "main")
    commit(frappe)
    monkeypatch.setattr(images, "fetch", fetch)
    monkeypatch.setattr(images.docker_build, "present", lambda reference: True)
    monkeypatch.setattr(images.docker_build, "build", lambda *args, **more: pytest.fail("built again"))
    return shop


def update(monkeypatch: pytest.MonkeyPatch, old: str, new: str, job: Job | None = None) -> code.NewCode:
    monkeypatch.setattr(github, "heads", lambda url, options=(): ({"main": new}, "main", None))
    env = {code.APPS: code.to_env([App("shop", URL, "main", old), FRAPPE])}
    found = code.new_code(job or Job("t", "t", "t", "t"), env, "16", Settings())
    assert found is not None
    return found


def test_the_changes_are_looked_at_when_the_image_is_there_already(
    ready: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = commit(ready, shop__hooks_dot_py="", shop__patches_dot_txt="", README_dot_md="a")
    second = commit(ready, README_dot_md="b")
    third = commit(ready, shop__patches_dot_txt="shop.patches.one")
    assert update(monkeypatch, first, second).needs.migration is Answer.NO
    assert update(monkeypatch, second, third).needs.migration is Answer.YES


@pytest.mark.parametrize("step", ["fetch", "fetch_commit"])
def test_an_image_that_is_there_is_used_when_the_code_cannot_be_downloaded(
    ready: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    first = commit(ready, shop__hooks_dot_py="", README_dot_md="a")
    second = commit(ready, README_dot_md="b")

    def fails(*args: object) -> None:
        raise images.NotDownloaded("the code of shop could not be downloaded")

    monkeypatch.setattr(images, step, fails)
    job = Job("t", "t", "t", "t")
    found = update(monkeypatch, first, second, job)
    assert found.needs.migration is Answer.UNSURE and found.needs.assets and found.needs.restart  # as if all changed
    assert "its data is migrated to be safe" in "".join(job.log)


def test_a_download_that_fails_still_says_which_app_it_was(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It stays what `images` knows as a failed download, with the app and its branch as data."""
    app = App("shop", URL, "main", "c" * 40)
    with pytest.raises(images.NotDownloaded) as raised, build_errors.code_of(app):
        raise images.NotDownloaded("x", info=build_reasons.info(build_reasons.reason("app_download", app="shop")))
    (one,) = (raised.value.info or {})["reasons"]
    assert (one["code"], one["app"]) == ("app_download", "shop (main)")


def test_a_ready_image_does_not_hide_a_merge_conflict(ready: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = commit(ready, shop__hooks_dot_py="")
    second = commit(ready, shop__a_dot_py="<<<<<<< HEAD\nx = 1\n=======\nx = 2\n>>>>>>> other\n")
    with pytest.raises(JobError, match="unresolved merge conflicts"):
        update(monkeypatch, first, second)


def test_a_damaged_list_of_apps_is_said() -> None:
    for text in ("", "[]", '[{"name": "shop"}]', "{"):
        with pytest.raises(JobError, match="cannot be read"):
            code.from_env({code.APPS: text})


LISTED = f"{'c' * 40}\trefs/tags/v16.68.0\n{'d' * 40}\trefs/tags/v16.68.0^{{}}\n"


def choose(monkeypatch: pytest.MonkeyPatch, listed: str = LISTED) -> None:
    done = subprocess.CompletedProcess([], 0, listed, "")
    monkeypatch.setattr(code.subprocess, "run", lambda *args, **more: done)
    monkeypatch.setattr(github, "heads", lambda url, options=(): ({"main": "e" * 40}, "main", None))


def test_a_new_instance_gets_the_commits_its_apps_are_at(monkeypatch: pytest.MonkeyPatch) -> None:
    choose(monkeypatch)
    asked = []
    monkeypatch.setattr(images, "ensure", lambda job, recipe, apps, settings: asked.append((recipe, apps)) or "image:1")
    apps = [
        {"name": "shop", "url": URL, "ref": "main"},
        {"name": "frappe", "url": FRAPPE.url, "ref": "v16.68.0"},
    ]
    found = code.first_code(Job("t", "t", "t", "t"), apps, "16", Settings())
    # an annotated tag is an object of its own: the commit it points at is built
    wanted = (App("frappe", FRAPPE.url, "v16.68.0", "d" * 40), App("shop", URL, "main", "e" * 40))
    assert found.image == "image:1" and code.from_env(found.values) == wanted == asked[0][1]
    assert "shop main (eeeeeee)" in found.summary
    with pytest.raises(JobError, match="not version 15"):
        code.first_code(Job("t", "t", "t", "t"), apps, "15", Settings())


@pytest.mark.parametrize(
    "app",
    [
        {"name": "shop", "url": URL, "ref": "gone"},
        {"name": "shop", "url": URL, "ref": "v9.9.9"},
        {"name": "shop", "url": "ext::sh -c id", "ref": "main"},
        {"name": "shop", "url": URL, "ref": "--upload-pack=id"},
        {"name": "shop", "url": URL},
        {"name": "shop", "url": URL, "ref": "main"},  # alone: there is no Frappe in the list
    ],
)
def test_apps_that_cannot_be_used_are_refused(monkeypatch: pytest.MonkeyPatch, app: dict[str, str]) -> None:
    choose(monkeypatch)
    with pytest.raises(JobError):
        code.chosen([app], "16", Settings())


def test_the_steps_that_make_a_site(tmp_path: Path) -> None:
    from sudoo.frameworks.frappe import FrappeFramework
    from sudoo.frameworks.frappe.layout import ROOT_PASSWORD

    framework = FrappeFramework(Settings(timezone="Africa/Cairo"))
    env = {code.APPS: code.to_env([App("shop", URL, "main", "e" * 40), FRAPPE])}
    found = framework.installation(env, "the-password")
    words = [word for _, step in found.steps for word in step.command]
    assert "the-password" not in words and found.login == "Administrator"
    site = found.steps[1][1]
    assert site.command[-2:] == ("--install-app", "shop") and "frappe" not in site.command
    assert (site.stdin, site.secret) == ("the-password\n" * 2, ROOT_PASSWORD)  # version 15 has it confirmed
    assert '["System Settings", "time_zone", "Africa/Cairo"]' in words
    framework.prepare(tmp_path)
    assert (tmp_path / ROOT_PASSWORD).stat().st_mode & 0o777 == 0o600
    assert framework.address("https://a.example.com")[1].command[-2:] == ("host_name", "https://a.example.com")


def test_the_apps_on_offer_with_their_releases(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def run(command: list[str], **more: object) -> subprocess.CompletedProcess[str]:
        asked.append(command[-1])
        if command[-1].endswith("/gone"):
            return subprocess.CompletedProcess(command, 128, "", "fatal: not found")
        tags = ["v15.1.0", "v16.2.0", "v16.10.0", "v16.9.1", "v16.11.0-beta.1", "nightly"]
        return subprocess.CompletedProcess(command, 0, "".join(f"{'a' * 40}\trefs/tags/{t}\n" for t in tags), "")

    monkeypatch.setattr(code, "_TAGS", {})
    monkeypatch.setattr(code.subprocess, "run", run)
    offered = "frappe=https://example.com/frappe, shop=https://example.com/gone"
    config = Settings(frappe_offered_apps=offered, frappe_releases_shown=2)
    frappe, lost = code.offered("16", config)
    assert (frappe["name"], frappe["url"], frappe["required"]) == ("frappe", "https://example.com/frappe", True)
    assert frappe["releases"] == ["v16.10.0", "v16.9.1"] and frappe["problem"] is None
    assert (lost["required"], lost["releases"], lost["problem"]) == (False, [], "The repository could not be read.")
    assert code.offered("14", config)[0]["problem"] == "There is no release of version 14."
    assert sorted(asked) == ["https://example.com/frappe", "https://example.com/gone", "https://example.com/gone"]


@pytest.mark.parametrize("sign_out", [True, False])
def test_a_new_administrator_password_is_on_no_command_line(sign_out: bool) -> None:
    framework = FrappeFramework(Settings(frappe_password_signs_out=sign_out))
    service, step = framework.admin_password("the-password")
    assert service == "web" and step.stdin == "the-password\n" and "the-password" not in " ".join(step.command)
    assert step.command[:4] == ("bench", "--site", SITE, "set-admin-password")
    assert ("--logout-all-sessions" in step.command) is sign_out


def test_the_newer_releases_of_an_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    tags = ["v15.140.0", "v16.67.0", "v16.68.0", "v16.68.1", "v16.70.0", "v16.69.2", "v17.0.0"]
    monkeypatch.setattr(
        code, "_tags", lambda url, settings: (tags, None) if url == FRAPPE.url else ([], "It did not answer.")
    )
    env = {code.APPS: code.to_env([FRAPPE, App("lost", URL, "v1.0.0", "b" * 40), App("shop", URL, "main", "c" * 40)])}
    frappe, lost = code.newer_releases(env, Settings(frappe_releases_shown=2))  # shop follows a branch
    assert (frappe["ref"], frappe["releases"], frappe["problem"]) == ("v16.68.0", ["v16.70.0", "v16.69.2"], None)
    assert (lost["releases"], lost["problem"]) == ([], "It did not answer.")


@pytest.mark.parametrize(
    ("wanted", "why"),
    [
        ({"frappe": "v16.67.9"}, "cannot go back from v16.68.0 to v16.67.9"),
        ({"frappe": "v15.200.0"}, "cannot go back"),
        ({"frappe": "v17.0.0"}, "another major version"),
        ({"frappe": "v16.68.0"}, "already"),
        ({"frappe": "version-16"}, "has no release called"),
        ({"shop": "v1.0.0"}, "follows the branch main"),
        ({"other": "v1.0.0"}, "no app other"),
    ],
)
def test_releases_an_instance_cannot_go_to(wanted: dict[str, str], why: str) -> None:
    with pytest.raises(JobError, match=why):
        code.moved([FRAPPE, App("shop", URL, "main", "c" * 40)], wanted)


def test_going_to_another_release(shop: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = commit(shop, shop__hooks_dot_py="", shop__patches_dot_txt="")
    second = commit(shop, shop__patches_dot_txt="shop.patches.one")
    env = {code.APPS: code.to_env([FRAPPE, App("shop", URL, "v1.9.0", first)])}
    monkeypatch.setattr(code, "_commit_of", lambda app, settings: {"v1.10.0": second}[app.ref])
    asked = []

    def ensure(job, recipe, apps, settings, inspect):  # type: ignore[no-untyped-def]
        asked.append([(app.ref, app.commit) for app in apps])
        inspect(shop.parent)
        return "image:2"

    monkeypatch.setattr(images, "ensure", ensure)
    found = code.at_releases(Job("t", "t", "t", "t"), env, {"shop": "v1.10.0"}, "16", Settings())
    assert found is not None and asked == [[("v16.68.0", "a" * 40), ("v1.10.0", second)]]
    assert found.needs.migration is Answer.YES and found.summary == "shop v1.9.0 to v1.10.0"
    assert [app.ref for app in code.from_env(found.values)] == ["v16.68.0", "v1.10.0"]


def test_nothing_asks_an_address_inside_the_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Whoever creates an instance types the addresses in: neither the form, the creation, an update nor the build may
    be used to look around in the server's own network."""
    monkeypatch.setattr(guarded_git, "_addresses", lambda host, port: [ipaddress.ip_address("10.1.2.3")])
    asked: list[object] = []
    monkeypatch.setattr(subprocess, "run", lambda command, **_: asked.append(command))
    job = Job("t", "t", "t", "t")
    monkeypatch.setattr(job, "run_unchecked", lambda command, **_: asked.append(command) or 0)
    settings, shop = Settings(), App("shop", URL, "main", "b" * 40)
    chosen = [{"name": "frappe", "url": URL, "ref": "v16.68.0"}]
    for ask in (
        lambda: code.chosen(chosen, "16", settings),
        lambda: code.newest([shop], settings),
        lambda: images.fetch_commit(job, URL, "b" * 40, tmp_path, settings),
        lambda: images.fetch_commit(job, URL, "b" * 40, tmp_path, settings.model_copy(update={"frappe_app_allowed_hosts": "10.9.0.0/16"})),
    ):  # fmt: skip
        with pytest.raises(JobError, match="private or local"):
            ask()
    code._TAGS.pop(URL, None)
    assert (
        code._tags(URL, settings)[1] == "The repository is at a private or local address, which the panel does not ask."
    )
    assert not asked
    listed = settings.model_copy(update={"frappe_app_allowed_hosts": "git.example.com"})
    images.fetch_commit(job, URL, "b" * 40, tmp_path, listed)
    images.fetch_commit(job, settings.frappe_recipe_repository, "v1", tmp_path, settings)  # the administrator's own
    assert "http.curloptResolve=git.example.com:443:10.1.2.3" in asked[0]  # type: ignore[operator]
    assert len(asked) == 2


SILENT = "silent"
CUT = "fatal: unable to access 'https://example.com/': Could not resolve host: example.com"


def network(monkeypatch: pytest.MonkeyPatch, *answers: str | int) -> list[object]:
    """What git says each time it is asked: nothing, an error, or (a number) the tags. The last one stays."""
    asked: list[object] = []

    def run(command: list[str], **more: Any) -> subprocess.CompletedProcess[str]:
        answer = answers[min(len(asked), len(answers) - 1)]
        asked.append(more["timeout"])
        if answer == SILENT:
            raise subprocess.TimeoutExpired(command, more["timeout"])
        if isinstance(answer, int):
            return subprocess.CompletedProcess(command, 0, LISTED, "")
        return subprocess.CompletedProcess(command, 128, "", answer)

    monkeypatch.setattr(code.subprocess, "run", run)
    monkeypatch.setattr(images, "RETRY_SECONDS", 0)
    monkeypatch.setattr(code, "_TAGS", {})
    return asked


TWICE = Settings(frappe_download_retries=2, frappe_download_timeout_seconds=30)


def plain(text: str) -> bool:
    return not any(word in text.lower() for word in ("github", "docker", "no release", "typing"))


@pytest.mark.parametrize("fails", [SILENT, CUT])
def test_a_release_is_asked_for_again_when_the_network_fails(monkeypatch: pytest.MonkeyPatch, fails: str) -> None:
    """Only a repository that answered can say that a release does not exist."""
    app = App("frappe", FRAPPE.url, "v16.68.0", "0" * 40)
    asked = network(monkeypatch, fails, fails, 1)
    assert code._commit_of(app, TWICE) == "d" * 40 and asked == [30, 30, 30]
    asked = network(monkeypatch, fails)
    with pytest.raises(JobError, match="the repository of frappe could not be reached") as raised:
        code._commit_of(app, TWICE)
    assert len(asked) == 3 and "internet connection" in raised.value.hint and plain(raised.value.hint)


def test_a_repository_without_access_is_not_asked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = network(monkeypatch, "fatal: repository 'https://example.com/' not found")
    with pytest.raises(JobError, match="could not be read") as raised:
        code._commit_of(App("frappe", FRAPPE.url, "v16.68.0", "0" * 40), TWICE)
    assert len(asked) == 1 and "no access" in raised.value.hint and plain(raised.value.hint)


@pytest.mark.parametrize("read", [code._commit_of, lambda app, settings: code.newest([app], settings)[0].commit])
def test_a_branch_is_asked_for_again_too(monkeypatch: pytest.MonkeyPatch, read: Any) -> None:
    said = ["GitHub did not answer in time.", friendly_hint(CUT), None]
    asked: list[str] = []

    def heads(url: str, options: object = ()) -> tuple[dict[str, str], str | None, str | None]:
        asked.append(url)
        error = said[min(len(asked), len(said)) - 1]
        return ({}, None, error) if error else ({"main": "e" * 40}, "main", None)

    monkeypatch.setattr(github, "heads", heads)
    monkeypatch.setattr(images, "RETRY_SECONDS", 0)
    app = App("shop", URL, "main", "0" * 40)
    assert read(app, TWICE) == "e" * 40 and len(asked) == 3
    said.pop()
    with pytest.raises(JobError, match="the repository of shop could not be reached") as raised:
        read(app, TWICE)
    assert plain(f"{raised.value} {raised.value.hint}")


def test_the_list_of_releases_does_not_keep_a_page_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = network(monkeypatch, CUT, 1)
    assert code._tags(FRAPPE.url, TWICE) == (["v16.68.0", "v16.68.0^{}"], None) and len(asked) == 2
    asked = network(monkeypatch, SILENT, 1)
    monkeypatch.setattr(code, "_QUICK_SECONDS", -1.0)  # the first try took long
    tags, problem = code._tags(FRAPPE.url, TWICE)
    assert tags == [] and len(asked) == 1
    assert problem is not None and "could not be reached" in problem and plain(problem)


def test_a_download_goes_on_when_the_name_is_found_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    tried: list[int] = []

    def options(url: str, listed: str = "") -> tuple[str, ...]:
        tried.append(1)
        if len(tried) < 3:
            raise guarded_git.NotReached
        return ()

    monkeypatch.setattr(guarded_git, "options", options)
    monkeypatch.setattr(images, "RETRY_SECONDS", 0)
    monkeypatch.setattr(Job, "run_unchecked", lambda *args, **more: 0)
    images.fetch_commit(Job("t", "t", "t", "t"), URL, "b" * 40, tmp_path, TWICE)
    assert len(tried) == 3
