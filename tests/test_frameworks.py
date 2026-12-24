"""The registry of engines and frameworks (registry.py, engines/, frameworks/): what an instance names in its .env,
where the plugins come from, and what happens when one cannot be loaded."""

from __future__ import annotations

import importlib
import importlib.util
import re
import shutil
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from tests.instance_helpers import clear, make_instance

from sudoo import engines, frameworks, plugin_guard, plugins
from sudoo.config import settings
from sudoo.core import jobs
from sudoo.engines.base import Engine
from sudoo.engines.docker import DockerEngine
from sudoo.engines.kubernetes import KubernetesEngine
from sudoo.frameworks.base import CAPABILITIES, Manifest
from sudoo.frameworks.odoo import OdooFramework
from sudoo.instances import odoo, store

NAME = "fwdemo"
GROUPS = (plugins.ENGINE_GROUP, plugins.FRAMEWORK_GROUP)
REGISTRIES = {plugins.ENGINE_GROUP: engines._REGISTRY, plugins.FRAMEWORK_GROUP: frameworks._REGISTRY}


@pytest.fixture
def made() -> Iterator[list[str]]:
    names: list[str] = []
    yield names
    clear(names)


@pytest.fixture(autouse=True)
def fresh() -> Iterator[None]:
    """Every test creates the plugins itself and leaves no failure behind."""

    def reset() -> None:
        plugin_guard.forget_all()
        for registry in REGISTRIES.values():
            registry.forget()

    reset()
    yield
    for group, name in [(s["group"], s["name"]) for s in plugin_guard.failures()]:
        plugin_guard.enable(group, name, "tests")
    reset()


def _package(root: Path, module: str, source: str, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """A Python package in `root`, on the path, that provides `name` in both groups."""
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{module}.py").write_text(source)
    meta = root / f"{module}-1.0.dist-info"
    meta.mkdir()
    (meta / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {module}\nVersion: 1.0\n")
    (meta / "entry_points.txt").write_text("".join(f"[{group}]\n{name} = {module}:Plugin\n" for group in GROUPS))
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.delitem(sys.modules, module, raising=False)
    importlib.invalidate_caches()


# ---------------------------------------------------------------- what an instance names


def test_an_instance_without_the_key_is_odoo_and_its_env_is_not_written(made: list[str]) -> None:
    make_instance(made, NAME, "production")
    path = store.folder(NAME) / ".env"
    before = path.read_bytes(), path.stat().st_mtime_ns
    assert "FRAMEWORK" not in store.read_env(NAME)
    found = frameworks.of(NAME)
    assert isinstance(found, OdooFramework) and found.manifest.id == "odoo"
    assert found is frameworks.named("odoo")  # created once
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


@pytest.mark.parametrize("env", [{}, {"FRAMEWORK": ""}, {"FRAMEWORK": "odoo"}])
def test_absent_empty_and_odoo_mean_odoo(env: dict[str, str]) -> None:
    assert frameworks.id_of(env) == "odoo"


def test_a_framework_this_panel_does_not_have_is_an_error_and_never_odoo(made: list[str]) -> None:
    make_instance(made, NAME, "development", FRAMEWORK="nowhere")
    with pytest.raises(frameworks.UnknownFramework, match="unknown framework 'nowhere'"):
        frameworks.of(NAME)
    with pytest.raises(engines.UnknownEngine, match="unknown engine 'nomad'"):
        engines.named("nomad")
    assert plugin_guard.failures() == []  # a wrong name in an .env is not a plugin that failed


def test_a_new_odoo_instance_gets_no_framework_key(monkeypatch: pytest.MonkeyPatch, made: list[str]) -> None:
    from tests.test_creating import PLAN

    from sudoo.instances import operations

    seen: dict[str, str] = {}

    class Stop(Exception):
        pass

    def at_apply(job: jobs.Job, name: str, pull: bool = False) -> None:
        seen.update(store.read_env(name))
        raise Stop

    monkeypatch.setattr(operations, "_download_images", lambda job, images: None)
    monkeypatch.setattr(operations, "_remove_leftovers", lambda job, name: None)
    monkeypatch.setattr(operations.integrity, "apply", at_apply)
    monkeypatch.setattr(operations.mail_catcher, "detach", lambda name: True)
    monkeypatch.setattr(operations.engines.named("docker"), "remove", lambda *args, **options: None)
    monkeypatch.setattr(jobs.Job, "run_unchecked", lambda self, cmd, timeout=None, input=None: 0)
    plan = {**PLAN, "name": NAME, "ports": store.reserve_ports({}), "install_modules": False, "demo": False,
            "from_backup": None, "stage": "production"}  # fmt: skip
    with pytest.raises(Stop):
        operations.create(jobs.Job(NAME, "Create instance", "create", "admin1"), plan)
    assert seen["ODOO_VERSION"] == "18.0"
    assert "FRAMEWORK" not in seen and "ENGINE" not in seen
    assert not store.folder(NAME).exists()


# ---------------------------------------------------------------- the Odoo framework


def test_the_odoo_framework_points_at_todays_code(monkeypatch: pytest.MonkeyPatch) -> None:
    found = frameworks.named("odoo")
    monkeypatch.setattr(odoo, "versions", lambda: ["18.0", "19.0"])
    assert found.versions() == ["18.0", "19.0"]
    images = [(image.reference, str(image)) for image in found.images("18.0")]
    assert images == [("odoo:18.0", "Odoo 18.0"), (settings.postgres_image, "the database server")]
    env = {"ODOO_VERSION": "19.0", "EDITION": "enterprise"}
    assert (found.version_of(env), found.edition_of(env)) == ("19.0", "enterprise")
    assert found.edition_of({"ODOO_VERSION": "16.0"}) == "community"  # as every reader of EDITION takes it
    assert found.manifest.services == ("odoo", "db")
    for module in found.manifest.code:
        assert importlib.util.find_spec(module) is not None, module


def test_capabilities_are_a_closed_list() -> None:
    found = frameworks.named("odoo")
    assert found.supports("upgrades")
    with pytest.raises(ValueError, match="unknown capability"):
        found.supports("upgrade")
    with pytest.raises(ValueError, match="unknown capabilities: teleport"):
        Manifest(id="x", name="X", services=("web",), capabilities=frozenset({"teleport"}))
    with pytest.raises(ValueError, match="no services"):
        Manifest(id="x", name="X", services=())


DESIGN = Path(__file__).parent.parent / "docs" / "FRAMEWORKS.md"


@pytest.mark.skipif(not DESIGN.exists(), reason="the design document is not in this checkout")
def test_every_capability_is_in_the_design_document() -> None:
    listed = set(
        re.findall(r"^\| `([a-z_]+)` \|", DESIGN.read_text().split("## 6. Capabilities")[1].split("\n## ")[0], re.M)
    )
    assert listed == CAPABILITIES


# ---------------------------------------------------------------- where the plugins come from


def test_the_built_in_ones_come_from_their_entry_points() -> None:
    assert engines.kinds() == ["docker", "kubernetes"]
    assert frameworks.installed() == ["odoo", "frappe"]
    assert type(engines.named("docker")) is DockerEngine
    assert type(engines.named("kubernetes")) is KubernetesEngine
    assert all(isinstance(engines.named(kind), Engine) for kind in engines.kinds())


def test_a_package_of_the_panels_environment_is_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = "class Plugin:\n    def __init__(self, settings):\n        self.settings = settings\n"
    _package(tmp_path / "site", "fw_extra", source, "extra", monkeypatch)
    assert frameworks.installed() == ["odoo", "extra", "frappe"] and engines.kinds() == [
        "docker",
        "extra",
        "kubernetes",
    ]
    found: Any = frameworks.named("extra")
    assert found.settings is settings and frameworks.named("extra") is found


@pytest.mark.parametrize("folder", ["plugins", "premium"])
def test_a_package_the_panel_installed_for_itself_is_never_used(folder: str, monkeypatch: pytest.MonkeyPatch) -> None:
    root = settings.manager_dir / folder / "com.example.engine"
    try:
        _package(root, "fw_market", "raise SystemExit('must not be imported')\n", "docker", monkeypatch)
        assert engines.kinds() == ["docker", "kubernetes"] and frameworks.installed() == ["odoo", "frappe"]
        assert type(engines.named("docker")) is DockerEngine  # nor does it make the name ambiguous
        with pytest.raises(frameworks.UnknownFramework):
            frameworks.named("docker")
        with pytest.raises(plugins.PluginError):
            plugins.load(plugins.FRAMEWORK_GROUP, "docker", settings)
    finally:
        shutil.rmtree(root, ignore_errors=True)


# ---------------------------------------------------------------- failures


def test_one_that_cannot_be_loaded_is_reported_and_has_no_stand_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _package(tmp_path / "site", "fw_broken", "raise ImportError('a library is missing')\n", "broken", monkeypatch)
    with pytest.raises(engines.UnknownEngine, match="engine 'broken' cannot be loaded"):
        engines.named("broken")
    with pytest.raises(frameworks.UnknownFramework, match="framework 'broken' cannot be loaded"):
        frameworks.named("broken")
    assert {(s["group"], s["name"], s["stage"]) for s in plugin_guard.failures()} == {
        (group, "broken", "load") for group in GROUPS
    }
    assert type(engines.named("docker")) is DockerEngine  # the others go on


def test_docker_and_odoo_are_used_even_after_they_were_switched_off() -> None:
    for group, name in ((plugins.ENGINE_GROUP, "docker"), (plugins.FRAMEWORK_GROUP, "odoo")):
        for _ in range(int(settings.plugin_failure_limit)):
            plugin_guard.failed(group, name, "load", RuntimeError("for a moment"))
        assert plugin_guard.disabled(group, name)
    assert type(engines.named("docker")) is DockerEngine
    assert type(frameworks.named("odoo")) is OdooFramework


def test_the_pages_about_all_frameworks_go_on_without_one_that_cannot_be_loaded(
    admin: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A panel that runs only Odoo keeps its Settings when the code of another application is broken."""
    named = frameworks.named

    def broken(framework_id: str) -> Any:
        if framework_id == "frappe":
            raise frameworks.UnknownFramework("the framework 'frappe' cannot be loaded")
        return named(framework_id)

    monkeypatch.setattr(frameworks, "named", broken)
    assert "frappe" in frameworks.installed()
    assert [one.manifest.id for one in frameworks.loaded()] == ["odoo"]
    for path in ("/api/v1/frameworks", "/api/v1/settings"):
        answer = admin[0].get(path)
        assert answer.status_code == 200, (path, answer.json)


def test_the_panels_own_are_found_without_opening_the_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every exec and logs command on Kubernetes is a new process that asks for both."""
    _package(tmp_path / "site", "fw_added", "class Plugin:\n    def __init__(self, settings):\n        pass\n", "added",
             monkeypatch)  # fmt: skip
    asked: list[str] = []
    monkeypatch.setattr(plugin_guard, "_persisted", lambda: asked.append("storage") or {})
    for group, name in ((plugins.ENGINE_GROUP, "kubernetes"), (plugins.FRAMEWORK_GROUP, "frappe")):
        assert plugins.of_the_panel(group, name)
        assert plugin_guard.load_safely(group, name, settings) is not None
    assert not asked
    for group in GROUPS:  # one that was added to the panel's environment is no part of it
        assert not plugins.of_the_panel(group, "added") and not plugin_guard.disabled(group, "added")
    assert len(asked) == len(GROUPS)
    assert not plugins.of_the_panel(plugins.MAILER_GROUP, "smtp")
