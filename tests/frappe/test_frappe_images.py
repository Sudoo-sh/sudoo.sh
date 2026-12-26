"""Building the image of an instance's apps, with git and Docker replaced by a record of what they were asked."""

from __future__ import annotations

import ipaddress
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sudoo.config import Settings, settings
from sudoo.core.jobs import Job, JobError
from sudoo.engines import build_network, docker_build
from sudoo.engines.docker_build import BuiltImage
from sudoo.frameworks.base import NoRoom
from sudoo.frameworks.frappe import build_errors, difference, images
from sudoo.frameworks.frappe.apps import App, Recipe, image_ref
from sudoo.instances import integrity, restore_preview
from sudoo.repos import guarded_git

RECIPE = Recipe("v5.0.0+f16")
FRAPPE = App("frappe", "https://github.com/frappe/frappe", "v16.68.0", "a" * 40)
SHOP = App("shop", "https://git.example.com/team/shop", "main", "c" * 40)
CODE = {
    "frappe": {"frappe/hooks.py": "", "frappe/__init__.py": '__version__ = "16.68.0"'},
    "shop": {"shop/hooks.py": 'required_apps = ["frappe"]', "shop/__init__.py": '__version__ = "1.0"'},
}


@pytest.fixture(autouse=True)
def public_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    """No host name is looked up here."""
    monkeypatch.setattr(guarded_git, "_addresses", lambda host, port: [ipaddress.ip_address("93.184.216.34")])


class Server:
    """Runs nothing: `git checkout` writes the files of CODE, and an image is there once it was built."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.commands: list[list[str]] = []
        self.definition: dict[str, Any] = {}
        self.secret = ""
        self.images: set[str] = set()
        self.apps = "frappe\nshop\n"
        self.fails = False
        self.fetches_that_fail = 0
        self.reach: list[build_network.Filter] = []
        self.free = {"memory": 8 * 1024**3, "disk": 100 * 1024**3}  # not those of the computer the tests run on
        monkeypatch.setattr(restore_preview, "free_memory", lambda: self.free["memory"])
        monkeypatch.setattr(restore_preview, "free_disk", lambda: self.free["disk"])
        monkeypatch.setattr(integrity, "isolated_networks", lambda: True)
        monkeypatch.setattr(build_network, "shut_in", self.shut_in)
        monkeypatch.setattr(images, "RETRY_SECONDS", 0)
        monkeypatch.setattr(Job, "run", lambda job, cmd, timeout=None, input=None: self.run(cmd, input))
        monkeypatch.setattr(Job, "run_unchecked", lambda job, cmd, timeout=None, input=None: self.run(cmd, input))
        monkeypatch.setattr(docker_build, "docker", self.docker)

    def shut_in(self, job: Job, wanted: build_network.Filter, *_: object) -> nullcontext[None]:
        self.reach.append(wanted)
        return nullcontext()

    def run(self, cmd: list[str], text: str | None) -> int:
        self.commands.append(cmd)
        if cmd[0] == "git" and "checkout" in cmd:
            folder = Path(cmd[2])
            (folder / ".git").mkdir()
            for path, content in CODE.get(folder.name, {}).items():
                (folder / path).parent.mkdir(exist_ok=True)
                (folder / path).write_text(content)
        if "fetch" in cmd and self.fetches_that_fail:
            self.fetches_that_fail -= 1
            return 128
        if "bake" in cmd:
            if self.fails:
                raise JobError("command failed: docker buildx bake")
            self.definition = json.loads(text or "")
            targets = self.definition["target"]
            recipe = targets.get("releases") or targets["image"]
            self.secret = Path(recipe["secret"][0].split("src=")[1]).read_text()
            self.images |= set(targets["image"]["tags"])
        return 0

    def docker(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
        out, code = "", 0
        if args[:2] == ("image", "inspect"):
            code = 0 if args[-1] in self.images else 1
        elif args[:2] == ("image", "rm"):
            self.images.discard(args[-1])
        elif args[0] == "run":
            out = self.apps
        return subprocess.CompletedProcess(args, code, out, "")

    def did(self, *words: str) -> int:
        return sum(all(word in cmd for word in words) for cmd in self.commands)


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    return Server(monkeypatch)


def ensure(*apps: App, **settings: Any) -> str:
    return images.ensure(Job("shop-main", "Build", "build", "system"), RECIPE, apps, Settings(**settings))


def test_an_image_is_built_once_for_the_same_commits(server: Server) -> None:
    reference = ensure(FRAPPE, SHOP)
    assert reference == image_ref(RECIPE, [FRAPPE, SHOP])
    assert server.did("bake") == 1
    before = len(server.commands)
    assert ensure(SHOP, FRAPPE) == reference
    assert len(server.commands) == before  # nothing is fetched either


def test_the_exact_commits_are_fetched_wherever_the_branch_points(server: Server) -> None:
    ensure(FRAPPE, SHOP)
    assert server.did("fetch", SHOP.url, SHOP.commit) == 1
    assert server.did("fetch", FRAPPE.url, FRAPPE.commit) == 1


def test_the_build_gets_local_copies_and_no_address_of_a_repository(server: Server) -> None:
    ensure(FRAPPE, SHOP)
    text = json.dumps(server.definition) + server.secret
    assert "https://" not in text and "git@" not in text
    assert json.loads(server.secret) == [{"url": "/opt/sudoo-apps/shop", "branch": "main"}]
    target = server.definition["target"]["image"]
    assert target["args"]["FRAPPE_PATH"] == "/opt/sudoo-apps/frappe"
    assert target["contexts"] == {"frappe/build:v16.68.0": "target:sources"}
    # the copies are in the first stage, which is no part of the image
    assert images.SOURCES in server.definition["target"]["sources"]["dockerfile-inline"]


def test_the_build_has_a_memory_limit_and_reads_its_own_folder_only(server: Server) -> None:
    ensure(FRAPPE, SHOP, frappe_build_memory="4GB")
    create = next(cmd for cmd in server.commands if "create" in cmd)
    assert "memory=4g" in create and "memory-swap=4g" in create and "restart-policy=no" in create
    bake = next(cmd for cmd in server.commands if "bake" in cmd)
    allowed = [word for word in bake if word.startswith("fs.")]
    assert len(allowed) == 1
    folder = Path(allowed[0].removeprefix("fs.read="))
    assert folder.name.startswith("sudoo-frappe-") and not folder.exists()  # removed after the build


def test_the_builder_is_removed_also_when_a_build_fails(server: Server) -> None:
    server.fails = True
    with pytest.raises(JobError):
        ensure(FRAPPE, SHOP)
    assert server.commands[-1][:3] == ["docker", "buildx", "rm"] and "--keep-state" in server.commands[-1]
    assert server.did("prune", "10gb") == 1
    assert server.images == set()


def test_a_download_that_breaks_off_is_tried_again(server: Server) -> None:
    server.fetches_that_fail = 2
    ensure(FRAPPE, SHOP, frappe_download_timeout_seconds=30, frappe_download_retries=2)
    assert server.did("fetch", FRAPPE.url, "http.lowSpeedTime=30") == 3
    server.images.clear()
    server.fetches_that_fail = 3
    with pytest.raises(JobError, match="the code of frappe could not be downloaded"):
        ensure(FRAPPE, SHOP, frappe_download_retries=2)


@pytest.mark.parametrize("said", ["fatal: write error: No space left on device\n", "Disk quota exceeded\n"])
def test_a_full_disk_is_named_and_not_tried_again(
    server: Server, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, said: str
) -> None:
    job = Job("shop", "create", "Create", "admin")
    tries = []

    def full(self: Job, cmd: list[str], timeout: float | None = None, input: str | None = None) -> int:
        tries.append(cmd)
        self.write(said)
        return 128

    monkeypatch.setattr(Job, "run_unchecked", full)
    with pytest.raises(JobError, match="the code of frappe could not be stored") as raised:
        images.fetch_commit(job, FRAPPE.url, "a" * 40, tmp_path / "frappe", Settings())
    assert "disk" in raised.value.hint and "connection" not in raised.value.hint and len(tries) == 1


def test_the_tools_in_the_build_give_up_on_a_download_that_stands_still(server: Server) -> None:
    ensure(FRAPPE, SHOP, frappe_download_timeout_seconds=30, frappe_download_retries=7)
    stage = server.definition["target"]["sources"]["dockerfile-inline"]
    assert "UV_HTTP_TIMEOUT=30 UV_HTTP_RETRIES=7 " in stage and "YARN_NETWORK_TIMEOUT=30000" in stage


def test_the_tools_in_the_build_take_no_more_than_the_settings_say(server: Server) -> None:
    ensure(FRAPPE, SHOP, frappe_build_node_memory_mb=2048, frappe_build_threads=3)
    stage = server.definition["target"]["sources"]["dockerfile-inline"]
    assert "NODE_OPTIONS=--max-old-space-size=2048 " in stage
    assert all(f"{name}=3 " in stage for name in ("RAYON_NUM_THREADS", "TOKIO_WORKER_THREADS", "GOMAXPROCS"))


def test_how_much_node_takes_follows_the_memory_of_the_build(server: Server) -> None:
    def node(**settings: object) -> str:
        return images.build_limits(Settings(**settings))["NODE_OPTIONS"]  # type: ignore[arg-type]

    assert node() == "--max-old-space-size=1638"  # two fifths of 4g
    assert node(frappe_build_memory="5g") == "--max-old-space-size=2048"
    assert node(frappe_build_memory="1g") == "--max-old-space-size=512"
    assert node(frappe_build_memory="5g", frappe_build_node_memory_mb=1000) == "--max-old-space-size=1000"
    assert images.build_limits(Settings())["GOMAXPROCS"] == "1"


def test_which_setting_a_build_without_enough_memory_names(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    named: list[str] = []
    build = images.docker_build.build

    def spied(*given: object, memory_setting: str, **more: object) -> None:
        named.append(memory_setting)
        build(*given, memory_setting=memory_setting, **more)  # type: ignore[arg-type]

    monkeypatch.setattr(images.docker_build, "build", spied)
    ensure(FRAPPE, SHOP)
    server.images.clear()
    ensure(FRAPPE, SHOP, frappe_build_node_memory_mb=1000)
    assert named == ["FRAPPE_BUILD_MEMORY", "FRAPPE_BUILD_MEMORY, and FRAPPE_BUILD_NODE_MEMORY_MB with it"]


@pytest.mark.parametrize("name", ["frappe", "erpnext"])
@pytest.mark.parametrize("ref", ["version-16", "develop", "v16.68.0-beta.1", "v16"])
def test_frappe_and_erpnext_come_from_a_release(server: Server, name: str, ref: str) -> None:
    app = App(name, f"https://github.com/frappe/{name}", ref, "b" * 40)
    others = [] if name == "frappe" else [FRAPPE]
    with pytest.raises(JobError, match="is not a release"):
        ensure(app, *others)
    assert server.commands == []
    images.check_refs([app, *others], Settings(frappe_releases_only=False))


def test_apps_that_do_not_fit_are_refused_before_the_build(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(CODE, "shop", {"shop/hooks.py": 'required_apps = ["frappe/erpnext"]'})
    with pytest.raises(JobError) as raised:
        ensure(FRAPPE, SHOP)
    assert raised.value.hint == "shop needs the app erpnext, which is not in the list."
    monkeypatch.setitem(CODE, "shop", {"README.md": ""})
    with pytest.raises(JobError) as raised:
        ensure(FRAPPE, SHOP)
    assert "shop is not a Frappe app" in str(raised.value.hint)
    assert server.did("bake") == 0


# what the installer of the build says, word for word: the first from a real build (its lines are repeated with the time in
# front), the others from the same program asked for a small app
_PAYMENTS = """#39 1.139 error: No solution found when resolving dependencies
1.139 error: No solution found when resolving dependencies
1.139   cause: Because sudoo-no-such-package was not found in the package registry and payments==16.0.1 depends on sudoo-no-such-package==9.9, we can conclude that payments==16.0.1 cannot be used.
1.139          And because only payments==16.0.1 is available and you require payments, we can conclude that your requirements are unsatisfiable.
1.142 Error occured during app install: uv pip install --quiet -e /home/frappe/frappe-bench/apps/payments  --python /home/frappe/frappe-bench/env/bin/python
"""  # noqa: E501
_END = "\n         And because only my-shop==1.0 is available and you require my-shop, we can conclude that your requirements are unsatisfiable.\n"  # noqa: E501


@pytest.mark.parametrize(
    ("log", "found"),
    [
        (_PAYMENTS, {"code": "package_missing", "app": "payments (develop)", "package": "sudoo-no-such-package 9.9"}),
        (
            "error: No solution found when resolving dependencies\n  cause: Because there is no version of "
            "requests==9.9 and my-shop==1.0 depends on requests==9.9, we can conclude that my-shop==1.0 cannot be used."
            + _END,
            {"code": "package_version", "app": "my_shop (main)", "package": "requests 9.9"},
        ),
        (
            "error: No solution found when resolving dependencies\n  cause: Because only requests<=2.34.2 is available "
            "and my-shop==1.0 depends on requests>=9.9, we can conclude that my-shop==1.0 cannot be used." + _END,
            {"code": "package_version", "app": "my_shop (main)", "package": "requests >=9.9"},
        ),
        (
            "error: No solution found when resolving dependencies\n  cause: Because the current Python version (3.14.4) "
            "does not satisfy Python>=3.20 and my-shop==1.0 depends on Python>=3.20, we can conclude that "
            "my-shop==1.0 cannot be used." + _END,
            {"code": "python_version", "app": "my_shop (main)", "needed": ">=3.20", "found": "3.14.4"},
        ),
        (
            "error: No solution found when resolving dependencies\n  cause: Because requests==2.31.0 depends on "
            "urllib3>=1.21.1,<3 and my-shop==1.0 depends on requests==2.31.0, we can conclude that my-shop==1.0 "
            "depends on urllib3>=1.21.1,<3.\n         And because my-shop==1.0 depends on urllib3==1.20, we can "
            "conclude that my-shop==1.0 cannot be used." + _END,
            {"code": "package_conflict", "app": "my_shop (main)", "package": "urllib3 1.20"},
        ),
        (
            "error: Failed to parse metadata from built wheel\n1.2 Error occured during app install: uv pip install "
            "--quiet -e /home/frappe/frappe-bench/apps/my_shop  --python /x\n",
            {"code": "app_failed", "app": "my_shop (main)"},
        ),
    ],
)
def test_what_was_missing_is_read_from_the_build(log: str, found: dict[str, str]) -> None:
    apps = [FRAPPE, replace(SHOP, name="my_shop"), replace(SHOP, name="payments", ref="develop")]
    error = build_errors.explain(log, apps)
    assert error is not None and error.info is not None
    (one,) = error.info["reasons"]
    assert one.pop("urls") == SHOP.url and one == found


@pytest.mark.parametrize(
    "log",
    [
        "SyntaxError: invalid syntax\n",
        "No solution found when resolving dependencies\n",
        # an app nobody chose, and names no package has: nothing of them is repeated
        "Because <b>x</b> was not found in the package registry and other==1 depends on <b>x</b>\n" + _END,
    ],
)
def test_what_is_not_recognised_is_not_guessed(log: str) -> None:
    assert build_errors.explain(log, [FRAPPE, SHOP]) is None


def test_the_reasons_before_a_build_are_there_as_data(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    def reasons() -> list[dict[str, str]]:
        with pytest.raises(JobError) as raised:
            ensure(FRAPPE, SHOP)
        given = (raised.value.info or {})["reasons"]
        assert all(one["urls"] for one in given)  # whose apps they are, for instances/built_code.py
        return [{key: value for key, value in one.items() if key != "urls"} for one in given]

    monkeypatch.setitem(CODE, "shop", {"shop/hooks.py": 'required_apps = ["frappe/erpnext"]'})
    assert reasons() == [{"code": "app_needed", "app": "shop (main)", "other": "erpnext"}]
    monkeypatch.setitem(CODE, "shop", {"README.md": ""})
    assert reasons() == [{"code": "not_an_app", "app": "shop (main)", "file": "shop/hooks.py"}]
    needs = '[tool.bench.frappe-dependencies]\nfrappe = ">=99"\n'
    monkeypatch.setitem(CODE, "shop", {"shop/hooks.py": "", "pyproject.toml": needs})
    (one,) = reasons()
    assert (one["code"], one["app"], one["other"], one["needed"]) == ("app_version", "shop (main)", "frappe", ">=99")
    server.fetches_that_fail = 99
    assert reasons() == [{"code": "app_download", "app": "frappe (v16.68.0)"}]


def test_an_image_with_other_apps_is_not_kept(server: Server) -> None:
    server.apps = "frappe\nshop\nerpnext\n"
    with pytest.raises(JobError, match="does not have the apps"):
        ensure(FRAPPE, SHOP)
    assert server.images == set()


def test_a_build_reaches_public_addresses_only(server: Server) -> None:
    ensure(FRAPPE, SHOP)
    assert server.reach == [build_network.Filter("443,80", "", "", "", "FRAPPE_BUILD_NETWORK")]
    server.images.clear()
    ensure(FRAPPE, SHOP, frappe_build_only_hosts="github.com", frappe_build_ports=" 443 ")
    assert (server.reach[1].only, server.reach[1].ports) == ("github.com", "443")
    server.images.clear()
    ensure(FRAPPE, SHOP, frappe_build_network="open")
    assert len(server.reach) == 2


def test_a_server_that_cannot_shut_a_build_in_builds_nothing(
    server: Server, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(integrity, "isolated_networks", lambda: False)
    with pytest.raises(JobError) as raised:
        ensure(FRAPPE, SHOP)
    said = f"{raised.value} {raised.value.hint}"
    assert "too old" in said and "FRAPPE_BUILD_NETWORK" in said
    assert not any(word in said.lower() for word in ("docker", "container"))
    assert "Docker 28" in caplog.text
    assert server.commands == []  # not even the code was downloaded
    ensure(FRAPPE, SHOP, frappe_build_network="open")


@pytest.mark.parametrize("ports", ["", "https", "0", "70000"])
def test_ports_that_are_none(ports: str) -> None:
    with pytest.raises(ValidationError):
        Settings(frappe_build_ports=ports)


def test_required_apps() -> None:
    assert images.required_apps('required_apps = ["erpnext", "frappe/hrms@version-16"]') == ("erpnext", "hrms")
    assert images.required_apps('required_apps = ["https://github.com/a/till.git"]') == ("till",)
    assert images.required_apps("app_name = 'x'") == () == images.required_apps("broken (")


def test_a_link_out_of_the_repository_is_not_read(tmp_path: Path) -> None:
    (tmp_path / "secret").write_text("x")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "hooks.py").symlink_to(tmp_path / "secret")
    assert images.read_file(tmp_path / "app", "hooks.py") is None
    assert images.read_file(tmp_path / "app", "../secret") is None


def test_a_file_larger_than_the_limit_is_not_read(tmp_path: Path) -> None:
    (tmp_path / "hooks.py").write_text("#" * (settings.code_check_max_file_kb * 1024 + 1))
    assert images.read_file(tmp_path, "hooks.py") is None
    (tmp_path / "hooks.py").write_text("app_name = 'shop'\n")
    assert images.read_file(tmp_path, "hooks.py") == "app_name = 'shop'\n"
    assert images.required_apps("required_apps = " + "-" * 100_000 + "1") == ()


# ------------------------------------------------------------------ cleaning up

HOUR = 3600.0
IMAGES = [BuiltImage(f"i:{age}", 1000 * HOUR - age * HOUR) for age in (1, 30, 50, 70, 90)]


def test_only_old_unused_images_are_removed() -> None:
    def gone(used: set[str], **settings: Any) -> list[str]:
        return images.removable(IMAGES, used, Settings(**settings), 1000 * HOUR)

    assert gone(set()) == ["i:50", "i:70", "i:90"]  # the two newest are kept
    assert gone({"i:90", "i:1"}) == ["i:70"]  # one in use does not take the place of an unused one
    assert gone(set(), frappe_images_keep_unused=0) == ["i:30", "i:50", "i:70", "i:90"]  # i:1 is too new
    assert gone(set(), frappe_images_keep_unused=0, frappe_images_keep_hours=80) == ["i:90"]
    assert gone({image.reference for image in IMAGES}, frappe_images_keep_unused=0) == []


def test_images_of_stopped_instances_count_as_used(monkeypatch: pytest.MonkeyPatch) -> None:
    removed: list[str] = []
    monkeypatch.setattr(docker_build, "built", lambda framework: IMAGES if framework == "frappe" else [])
    monkeypatch.setattr(docker_build, "remove", lambda reference: not removed.append(reference))
    monkeypatch.setattr(docker_build, "layers", lambda reference: ((reference, 1),))
    monkeypatch.setattr(images.time, "time", lambda: 1000 * HOUR)
    assert (
        images.clean_up([{"FRAPPE_IMAGE": "i:70"}, {"ODOO_VERSION": "19.0"}], Settings()) == ["i:50", "i:90"] == removed
    )


GB = 1000**3


@pytest.fixture
def shelf(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Five images, i:1 the newest, each 10 GB of its own on 5 GB that all share: 55 GB. Which were removed."""
    removed: list[str] = []
    monkeypatch.setattr(docker_build, "built", lambda framework: IMAGES)
    monkeypatch.setattr(docker_build, "layers", lambda reference: (("base", 5 * GB), (reference, 10 * GB)))
    monkeypatch.setattr(docker_build, "remove", lambda reference: not removed.append(reference))
    monkeypatch.setattr(images.time, "time", lambda: 1000 * HOUR)
    return removed


def made_room(used: str, most: int, **more: Any) -> list[str]:
    settings = Settings(frappe_images_max_gb=most, frappe_images_keep_unused=5)
    return images.clean_up([{"FRAPPE_IMAGE": one} for one in used.split()], settings, **more)


def test_the_oldest_unused_images_go_until_the_rest_fits(shelf: list[str]) -> None:
    assert made_room("", 55) == []
    assert made_room("", 40) == ["i:90", "i:70"] == shelf  # 35 GB are left


def test_an_image_somebody_needs_stays_whatever_the_limit(shelf: list[str]) -> None:
    # the .env of an instance and the code of a kept backup are given in the same way (instances/built_code.py)
    assert made_room("i:90 i:50", 20) == ["i:70", "i:30", "i:1"] == shelf


def test_without_a_limit_nothing_is_removed_for_the_space(shelf: list[str]) -> None:
    assert Settings().frappe_images_max_gb == 0  # as before there was a limit
    assert made_room("", 0) == shelf == []


def test_nothing_is_removed_from_the_moment_another_job_is_at_work(shelf: list[str]) -> None:
    assert made_room("", 1, busy=lambda: bool(shelf)) == ["i:90"] == shelf


def test_nothing_is_removed_to_make_room_when_a_size_is_not_known(
    shelf: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(docker_build, "layers", lambda reference: None if reference == "i:1" else ((reference, 1),))
    assert made_room("", 1) == shelf == []


def test_an_image_in_use_by_a_container_still_counts(shelf: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docker_build, "remove", lambda reference: reference != "i:90" and not shelf.append(reference))
    assert made_room("", 40) == ["i:70", "i:50"]


def test_the_layers_of_an_image_are_read_lowest_first(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [{"CreatedAt": "2026-12-23", "CreatedBy": by, "Size": size} for by, size in (("COPY", "7"), ("FROM", "5"))]

    def answers(text: str, code: int = 0) -> None:
        monkeypatch.setattr(docker_build, "docker", lambda *a, **k: subprocess.CompletedProcess(a, code, text, ""))

    answers("\n".join(map(json.dumps, rows)))
    assert docker_build.layers("i:1") == (("2026-12-23 FROM", 5), ("2026-12-23 COPY", 7))
    for text, code in (("", 1), ("", 0), ("not json", 0), (json.dumps({**rows[0], "Size": "7MB"}), 0)):
        answers(text, code)
        assert docker_build.layers("i:1") is None


def test_only_what_images_start_with_is_shared() -> None:
    base = ("base", 5)
    assert docker_build.disk_space([(base, ("a", 1)), (base, ("b", 2))]) == 8
    assert docker_build.disk_space([(base, ("a", 1), ("c", 3)), (base, ("b", 2), ("c", 3))]) == 14
    assert docker_build.disk_space([]) == 0


def test_an_image_docker_refuses_to_remove_is_not_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, ...]] = []

    def docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
        asked.append(args)
        return subprocess.CompletedProcess(args, 1, "", "image is being used by stopped container")

    monkeypatch.setattr(docker_build, "docker", docker)
    assert docker_build.remove("i:1") is False
    assert asked == [("image", "rm", "i:1")]


@pytest.mark.parametrize("memory", ["512m", "much", ""])
def test_too_little_memory_for_a_build_is_refused(memory: str) -> None:
    with pytest.raises(ValidationError):
        Settings(frappe_build_memory=memory)


# ------------------------------------------------------------------ in two parts (FRAPPE_BUILD_IN_PARTS)

ERPNEXT = App("erpnext", "https://github.com/frappe/erpnext", "v16.64.0", "b" * 40)


@pytest.fixture
def parts(server: Server, monkeypatch: pytest.MonkeyPatch) -> Server:
    monkeypatch.setitem(CODE, "erpnext", {"erpnext/hooks.py": "", "erpnext/__init__.py": '__version__ = "16.64.0"'})
    server.apps = "frappe\nerpnext\nshop\n"
    return server


def in_parts(*apps: App, **settings: Any) -> str:
    return ensure(*apps, frappe_build_in_parts=True, **settings)


def test_a_new_commit_of_a_branch_leaves_the_part_with_the_releases_as_it_was(parts: Server) -> None:
    in_parts(FRAPPE, ERPNEXT, SHOP)
    first = parts.definition["target"]
    in_parts(FRAPPE, ERPNEXT, replace(SHOP, commit="d" * 40))
    second = parts.definition["target"]
    # what Docker finds in its cache: the arguments, the recipe and the first stage's text are the same
    assert first["releases"]["args"] == second["releases"]["args"]
    assert first["sources"]["dockerfile-inline"] == second["sources"]["dockerfile-inline"]
    assert first["image"]["tags"] != second["image"]["tags"]
    in_parts(FRAPPE, replace(ERPNEXT, ref="v16.65.0", commit="e" * 40), SHOP)
    assert parts.definition["target"]["releases"]["args"] != first["releases"]["args"]


def test_each_part_has_its_own_apps(parts: Server) -> None:
    in_parts(FRAPPE, SHOP, ERPNEXT)
    target = parts.definition["target"]
    assert json.loads(parts.secret) == [{"url": "/opt/sudoo-apps/erpnext", "branch": "v16.64.0"}]
    assert target["releases"]["contexts"] == {"frappe/build:v16.68.0": "target:sources"}
    assert "shop" not in target["sources"]["dockerfile-inline"]
    added = target["image"]["dockerfile-inline"]
    assert "bench get-app --branch main /opt/sudoo-apps/shop" in added
    assert "get-app --branch v16" not in added
    assert target["image"]["contexts"] == {"releases": "target:releases"}
    assert "tags" not in target["releases"] and target["image"]["tags"] == [image_ref(RECIPE, [FRAPPE, ERPNEXT, SHOP])]
    assert target["image"]["labels"][docker_build.LABEL_FRAMEWORK] == "frappe"


def test_the_files_of_the_second_part_get_the_rights_the_recipe_gives(parts: Server, tmp_path: Path) -> None:
    """The recipe lets the group write to the bench and then copies the assets, whose copies do not get that right."""
    in_parts(FRAPPE, ERPNEXT, SHOP)
    step = parts.definition["target"]["image"]["dockerfile-inline"].split("find apps")[1].split("python3")[0]
    commands = ("find apps" + step).replace("\\\n", " ").rstrip().removesuffix("&&")
    put(tmp_path / "bench", {"apps/shop/a.py": "", "sites/assets/assets.json": "{}", "assets/assets.json": "{}"})
    for file in (tmp_path / "bench").rglob("*.*"):
        file.chmod(0o644)
    before = tmp_path / "before"
    before.touch()
    time.sleep(0.02)
    (tmp_path / "bench/sites/assets/assets.json").write_text('{"shop.js": "x"}')
    (tmp_path / "bench/apps/shop/a.py").write_text("x")
    commands = commands.replace("/tmp/before", str(before))
    subprocess.run(["sh", "-c", f"umask 022 && {commands}"], cwd=tmp_path / "bench", check=True, timeout=60)
    assert (tmp_path / "bench/assets/assets.json").stat().st_mode & 0o777 == 0o644
    assert (tmp_path / "bench/assets/assets.json").read_text() == '{"shop.js": "x"}'
    assert (tmp_path / "bench/apps/shop/a.py").stat().st_mode & 0o777 == 0o664


def test_what_git_writes_about_a_download_is_no_reason_to_build_again(parts: Server) -> None:
    seen: list[str] = []
    run = parts.run

    def spied(cmd: list[str], text: str | None) -> int:
        if "bake" in cmd:
            folder = Path(next(word for word in cmd if word.startswith("fs.read=")).removeprefix("fs.read="))
            seen.append((folder / "apps" / ".dockerignore").read_text())
        return run(cmd, text)

    parts.run = spied  # type: ignore[method-assign]
    in_parts(FRAPPE, ERPNEXT, SHOP)
    assert seen == ["**/.git\n"]  # also those of submodules
    for one in ("sources", "image"):  # bench clones the copies, so each is made a repository again
        assert "git commit" in parts.definition["target"][one]["dockerfile-inline"]


def test_the_name_of_a_branch_is_one_word_for_the_shell(parts: Server) -> None:
    in_parts(FRAPPE, ERPNEXT, replace(SHOP, ref="team/a+b"))
    assert "--branch team/a+b /opt" in parts.definition["target"]["image"]["dockerfile-inline"]
    assert images._word("a;b") == "'a;b'"


@pytest.mark.parametrize("settings", [{}, {"frappe_build_in_parts": True}])
def test_apps_at_releases_only_are_built_in_one_part(parts: Server, settings: dict[str, Any]) -> None:
    parts.apps = "frappe\nerpnext\n"
    ensure(FRAPPE, ERPNEXT, **settings)
    assert set(parts.definition["target"]) == {"sources", "image"}


def test_frappe_on_a_branch_is_built_in_one_part(parts: Server) -> None:
    in_parts(replace(FRAPPE, ref="version-16"), ERPNEXT, SHOP, frappe_releases_only=False)
    assert set(parts.definition["target"]) == {"sources", "image"}


def test_in_one_part_unless_it_is_switched_on(parts: Server) -> None:
    ensure(FRAPPE, ERPNEXT, SHOP)
    assert set(parts.definition["target"]) == {"sources", "image"}


# ------------------------------------------------------------------ what the second part adds (difference.py)


def put(folder: Path, files: Mapping[str, str]) -> None:
    for path, content in files.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(content)


def test_only_what_differs_is_taken(tmp_path: Path) -> None:
    before, after, out = tmp_path / "before", tmp_path / "after", tmp_path / "out"
    put(before, {"apps/frappe/a.py": "a", "env/lib/old/x.py": "x", "sites/apps.txt": "frappe\n", "kind": "file"})
    shutil.copytree(before, after)
    shutil.rmtree(after / "env/lib/old")
    (after / "kind").unlink()
    put(after, {"apps/shop/b.py": "b", "sites/apps.txt": "frappe\nshop\n", "kind/now": "a folder"})
    (after / "assets").mkdir()
    (after / "assets/shop").symlink_to("/nowhere/shop/public")
    (after / "apps/frappe/a.py").touch()  # written again with the same text
    (after / "apps/shop/run.sh").write_text("")
    (after / "apps/shop/run.sh").chmod(0o775)
    (after / "apps/shop/empty").mkdir()

    difference.write(str(before), str(after), str(out))
    files = {str(path.relative_to(out / "files")) for path in (out / "files").rglob("*") if not path.is_dir()}
    assert files == {"apps/shop/b.py", "apps/shop/run.sh", "sites/apps.txt", "kind/now", "assets/shop"}
    assert (out / "files/apps/shop/empty").is_dir()
    assert (out / "files/apps/shop/run.sh").stat().st_mode & 0o777 == 0o775
    assert (out / "files/assets/shop").is_symlink()
    assert (out / "removed").read_text().split("\0") == ["env/lib/old", "kind", ""]


def test_a_changed_mode_or_link_counts(tmp_path: Path) -> None:
    before, after, out = tmp_path / "before", tmp_path / "after", tmp_path / "out"
    put(before, {"run.sh": "x", "same.sh": "x"})
    (before / "link").symlink_to("one")
    shutil.copytree(before, after, symlinks=True)
    (after / "run.sh").chmod(0o755)
    (after / "link").unlink()
    (after / "link").symlink_to("two")
    difference.write(str(before), str(after), str(out))
    assert sorted(path.name for path in (out / "files").iterdir()) == ["link", "run.sh"]
    assert (out / "files/link").readlink() == Path("two")


def test_the_difference_runs_without_the_panel(tmp_path: Path) -> None:
    """It runs in the build, where there is Python and nothing of the panel."""
    put(tmp_path / "before", {"a": "1"})
    put(tmp_path / "after", {"a": "2"})
    done = subprocess.run(
        [sys.executable, "-I", difference.__file__, *(str(tmp_path / one) for one in ("before", "after", "out"))],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "out/files/a").read_text() == "2"


# ------------------------------------------------------------------ room for a build


@pytest.mark.parametrize("missing", ["memory", "disk"])
def test_nothing_is_built_without_room(server: Server, missing: str) -> None:
    server.free[missing] = 1024**3
    with pytest.raises(JobError, match="the new code cannot be built now") as refused:
        ensure(FRAPPE, SHOP)
    assert f"too little free {missing}" in str(refused.value.hint)
    assert server.did("bake") == 0 and server.did("create") == 0
    ensure(FRAPPE, SHOP, frappe_check_server=False)
    assert server.did("bake") == 1


def test_too_little_room_is_told_apart_from_code_that_is_wrong(server: Server) -> None:
    server.free["memory"] = 1024**3
    with pytest.raises(NoRoom) as refused:
        ensure(FRAPPE, SHOP)
    assert refused.value.problem.code == "memory" and refused.value.problem.wait == 6 * 3600
    (one,) = (refused.value.info or {})["reasons"]
    assert one == {"code": "memory_short", "needed": "4.0 GB", "free": "1.0 GB", "setting": "FRAPPE_BUILD_MEMORY"}
    server.free.update(memory=8 * 1024**3, disk=0)
    with pytest.raises(NoRoom) as refused:
        ensure(FRAPPE, SHOP, frappe_update_disk_gb=5)
    (one,) = (refused.value.info or {})["reasons"]
    assert one == {"code": "disk_short", "needed": "5.0 GB", "free": "0.0 GB", "setting": "FRAPPE_UPDATE_DISK_GB"}


def test_instances_that_need_the_same_image_at_once_build_it_once(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second waited for the first one's build: the image is there when its turn comes, without room for another."""
    reference = image_ref(RECIPE, [FRAPPE, SHOP])

    class Lock:
        def acquire(self, blocking: bool = True) -> bool:
            server.images.add(reference)
            server.free.update(memory=0, disk=0)
            return blocking

        def release(self) -> None: ...

    monkeypatch.setattr(docker_build, "_ONE_AT_A_TIME", Lock())
    looked: list[Path] = []
    job = Job("shop-main", "Build", "build", "system")
    assert images.ensure(job, RECIPE, [FRAPPE, SHOP], Settings(), looked.append) == reference
    assert server.did("bake") == 0 and server.did("create") == 0
    assert len(looked) == 1  # what changed is looked at for each instance: they may come from different commits
    assert "built meanwhile" in "".join(job.log)


def test_an_image_that_is_there_needs_no_room(server: Server) -> None:
    reference = ensure(FRAPPE, SHOP)
    server.free.update(memory=0, disk=0)
    assert ensure(FRAPPE, SHOP) == reference


def test_room_is_asked_for_when_it_is_this_builds_turn(server: Server, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another build takes the memory while it runs, so asking before it ended would refuse for nothing."""

    class Lock:
        def acquire(self, blocking: bool = True) -> bool:
            if blocking:
                server.free["memory"] = 8 * 1024**3  # the other build has ended
            return blocking

        def release(self) -> None: ...

    monkeypatch.setattr(docker_build, "_ONE_AT_A_TIME", Lock())
    server.free["memory"] = 0
    job = Job("shop-main", "Build", "build", "system")
    images.ensure(job, RECIPE, [FRAPPE, SHOP], Settings())
    assert server.did("bake") == 1
    assert "starts when that one has ended" in "".join(job.log)
