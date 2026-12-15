"""The containers code checks run in (checks/isolation.py): the exact docker arguments, and every way a setup is
refused before anything starts. Docker never runs here."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from sudoo.checks import isolation
from sudoo.checks.isolation import CheckRefused, Workspace
from sudoo.config import settings

RUN = "a1b2c3d4e5f6"


@pytest.fixture()
def workspace(tmp_path: Path) -> Iterator[Workspace]:
    base = tmp_path / "checks"
    for folder in ("code", "input", "config"):
        (base / RUN / folder).mkdir(parents=True)
    yield Workspace(base=str(base), code=str(base / RUN / "code"), inputs=str(base / RUN / "input"),
                    config=str(base / RUN / "config"))  # fmt: skip


def _value(args: list[str], flag: str) -> list[str]:
    return [args[i + 1] for i, arg in enumerate(args) if arg == flag]


def test_a_check_runs_without_network_privileges_secrets_or_host_folders(workspace: Workspace) -> None:
    args = isolation.run_args(RUN, "lint-ruff", "sudoo-checks:abc", ["ruff", "check", "."], workspace)
    assert args[:3] == ["docker", "run", "--rm"]
    assert _value(args, "--network") == ["none"]
    assert "--read-only" in args and _value(args, "--cap-drop") == ["ALL"]
    assert _value(args, "--security-opt") == ["no-new-privileges"]
    assert _value(args, "--user") == ["65534:65534"]
    assert _value(args, "--memory") == ["1024m"] and _value(args, "--memory-swap") == ["1024m"]
    assert _value(args, "--cpus") == ["1.0"] and _value(args, "--pids-limit") == ["256"]
    assert _value(args, "--tmpfs") == ["/tmp:rw,noexec,nosuid,nodev,size=512m"]
    assert _value(args, "--mount") == [
        f"type=bind,source={workspace.code},target=/code,readonly",
        f"type=bind,source={workspace.inputs},target=/input,readonly",
    ]
    assert _value(args, "--env") == ["HOME=/tmp"]  # nothing of the panel's environment
    assert "--cap-add" not in args and "--privileged" not in args and "--volume" not in args
    assert not any("docker.sock" in a for a in args)
    assert _value(args, "--workdir") == ["/code"]
    assert _value(args, "--name") == [f"sudoo-check-{RUN}-lint-ruff"]
    assert args[-4:] == ["sudoo-checks:abc", "ruff", "check", "."]


def test_the_limits_follow_the_settings(workspace: Workspace, monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {"checks_cpus": 2.5, "checks_memory_mb": 2048, "checks_pids": 64, "checks_tmp_mb": 32}.items():
        monkeypatch.setattr(settings, key, value)
    args = isolation.run_args(RUN, "x", "img", ["true"], workspace)
    assert _value(args, "--cpus") == ["2.5"] and _value(args, "--memory") == ["2048m"]
    assert _value(args, "--pids-limit") == ["64"] and "size=32m" in _value(args, "--tmpfs")[0]


@pytest.mark.parametrize(
    "change",
    [
        {"code": "/etc"},
        {"inputs": "/var/run"},
        {"code": "{base}/../outside"},
        {"code": "{base}/x,readonly=false"},
        {"code": "{base}/x:y"},
        {"code": ""},
    ],
)
def test_a_folder_outside_the_checks_folder_is_refused(workspace: Workspace, change: dict[str, str]) -> None:
    values = {key: value.replace("{base}", workspace.base) for key, value in change.items()}
    bad = Workspace(**{**workspace.__dict__, **values})
    with pytest.raises(CheckRefused):
        isolation.run_args(RUN, "x", "img", ["true"], bad)


def test_the_base_itself_cannot_be_the_host_root(tmp_path: Path) -> None:
    with pytest.raises(CheckRefused):
        isolation.run_args(RUN, "x", "img", ["true"], Workspace(base="/", code="/etc", inputs="/tmp"))


@pytest.mark.parametrize(
    ("run_id", "step", "image", "argv", "env"),
    [
        ("bad id!", "x", "img", ["true"], None),
        (RUN, "x y", "img", ["true"], None),
        (RUN, "x", "", ["true"], None),
        (RUN, "x", "-v", ["true"], None),
        (RUN, "x", "img with space", ["true"], None),
        (RUN, "x", "img", [], None),
        (RUN, "x", "img", "true", None),
        (RUN, "x", "img", ["true", 1], None),
        (RUN, "x", "img", ["a\x00b"], None),
        (RUN, "x", "img", ["true"], {"SECRET_KEY": "x"}),
        (RUN, "x", "img", ["true"], {"HOME": "/tmp\n"}),
    ],
)
def test_bad_setups_are_refused(
    workspace: Workspace, run_id: str, step: str, image: str, argv: object, env: dict[str, str] | None
) -> None:
    with pytest.raises(CheckRefused):
        isolation.run_args(run_id, step, image, argv, workspace, env=env)  # type: ignore[arg-type]


def test_only_known_variables_and_the_hooks_cache_read_only(workspace: Workspace) -> None:
    args = isolation.run_args(RUN, "repository", "img", ["true"], workspace, env={"PRE_COMMIT_HOME": "/cache"},
                              cache="sudoo-checks-hooks-acme")  # fmt: skip
    assert _value(args, "--env") == ["HOME=/tmp", "PRE_COMMIT_HOME=/cache"]
    assert "type=volume,source=sudoo-checks-hooks-acme,target=/cache,readonly" in _value(args, "--mount")
    with pytest.raises(CheckRefused):
        isolation.run_args(RUN, "x", "img", ["true"], workspace, cache="/var/run/docker.sock")


def test_the_hooks_are_fetched_in_a_separate_step_without_the_code(workspace: Workspace) -> None:
    args = isolation.fetch_args(RUN, "img", workspace, "sudoo-checks-hooks-acme")
    mounts = _value(args, "--mount")
    assert f"type=bind,source={workspace.config},target=/config,readonly" in mounts
    assert "type=volume,source=sudoo-checks-hooks-acme,target=/cache" in mounts
    assert not any(workspace.code in m for m in mounts)
    assert _value(args, "--network") == ["bridge"]
    assert "--read-only" in args and _value(args, "--cap-drop") == ["ALL"] and _value(args, "--user") == ["65534:65534"]
    assert args[-1].endswith("pre-commit install-hooks")


def test_the_odoo_tests_get_their_own_internal_network_and_throwaway_database(workspace: Workspace) -> None:
    network = isolation.network_args(RUN)
    assert network[:4] == ["docker", "network", "create", "--internal"] and network[-1] == f"sudoo-checks-{RUN}"
    db = isolation.db_args(RUN, "postgres:16")
    assert _value(db, "--network") == [f"sudoo-checks-{RUN}"] and _value(db, "--network-alias") == ["db"]
    assert "--read-only" in db and _value(db, "--cap-drop") == ["ALL"]
    assert set(_value(db, "--cap-add")) == {"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"}
    assert any(t.startswith("/var/lib/postgresql/data:") for t in _value(db, "--tmpfs"))  # nothing kept on disk
    assert "--publish" not in db and "-p" not in db
    assert "POSTGRES_HOST_AUTH_METHOD=trust" in _value(db, "--env")
    odoo = isolation.odoo_args(
        RUN, "odoo:19.0", workspace, None, ["-d", "checks", "-i", "sale_custom", "--test-enable"]
    )
    assert _value(odoo, "--network") == [f"sudoo-checks-{RUN}"]
    assert "--read-only" in odoo and _value(odoo, "--cap-drop") == ["ALL"] and "--cap-add" not in odoo
    assert _value(odoo, "--security-opt") == ["no-new-privileges"] and _value(odoo, "--user") == ["odoo"]
    assert _value(odoo, "--mount") == [f"type=bind,source={workspace.code},target=/mnt/checked-addons,readonly"]
    assert _value(odoo, "--env") == ["HOME=/tmp"]
    assert odoo[-7:] == ["odoo:19.0", "odoo", "-d", "checks", "-i", "sale_custom", "--test-enable"]
    assert _value(odoo, "--name") == [f"sudoo-check-{RUN}-odoo"]


def test_enterprise_is_mounted_read_only_and_must_be_a_plain_folder(workspace: Workspace, tmp_path: Path) -> None:
    enterprise = tmp_path / "enterprise" / "19.0"
    enterprise.mkdir(parents=True)
    odoo = isolation.odoo_args(RUN, "odoo:19.0", workspace, str(enterprise), ["-d", "checks"])
    assert f"type=bind,source={enterprise},target=/mnt/enterprise-addons,readonly" in _value(odoo, "--mount")
    for bad in ("relative", str(tmp_path / "missing"), "/", f"{enterprise},readonly=false"):
        with pytest.raises(CheckRefused):
            isolation.odoo_args(RUN, "odoo:19.0", workspace, bad, ["-d", "checks"])


def test_everything_of_a_run_is_removed(workspace: Workspace) -> None:
    assert isolation.cleanup_args(RUN) == [
        ["docker", "rm", "--force", f"sudoo-check-{RUN}-odoo", f"sudoo-check-{RUN}-db"],
        ["docker", "network", "rm", f"sudoo-checks-{RUN}"],
    ]


def test_the_exact_arguments_of_the_support_containers(workspace: Workspace) -> None:
    label = f"sh.sudoo.checks={RUN}"
    assert isolation.db_args(RUN, "postgres:16") == [
        "docker", "run", "--detach", "--rm", "--init", "--name", f"sudoo-check-{RUN}-db",
        "--network", f"sudoo-checks-{RUN}", "--network-alias", "db",
        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--cap-add", "CHOWN", "--cap-add", "DAC_OVERRIDE", "--cap-add", "FOWNER", "--cap-add", "SETGID",
        "--cap-add", "SETUID", "--cap-add", "KILL",
        "--memory", "1024m", "--memory-swap", "1024m", "--cpus", "1.0", "--pids-limit", "256",
        "--tmpfs", "/var/lib/postgresql/data:rw,nosuid,nodev,size=1024m",
        "--tmpfs", "/var/run/postgresql:rw,nosuid,nodev",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev",
        "--env", "POSTGRES_USER=odoo", "--env", "POSTGRES_DB=postgres", "--env", "POSTGRES_HOST_AUTH_METHOD=trust",
        "--label", label, "postgres:16",
    ]  # fmt: skip
    assert isolation.fetch_args(RUN, "img", workspace, "sudoo-checks-hooks-acme") == [
        "docker", "run", "--rm", "--init", "--name", f"sudoo-check-{RUN}-fetch", "--network", "bridge",
        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534",
        "--memory", "1024m", "--memory-swap", "1024m", "--cpus", "1.0", "--pids-limit", "256",
        "--tmpfs", "/tmp:rw,nosuid,nodev,size=512m",
        "--mount", f"type=bind,source={workspace.config},target=/config,readonly",
        "--mount", "type=volume,source=sudoo-checks-hooks-acme,target=/cache",
        "--env", "HOME=/tmp", "--env", "PRE_COMMIT_HOME=/cache", "--workdir", "/tmp", "--label", label,
        "img", "sh", "-c", isolation.FETCH_SCRIPT,
    ]  # fmt: skip
    assert isolation.odoo_args(RUN, "odoo:19.0", workspace, None, ["-d", "checks"]) == [
        "docker", "run", "--rm", "--init", "--name", f"sudoo-check-{RUN}-odoo", "--network", f"sudoo-checks-{RUN}",
        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "odoo",
        "--memory", "1024m", "--memory-swap", "1024m", "--cpus", "1.0", "--pids-limit", "256",
        "--tmpfs", "/var/lib/odoo:rw,nosuid,nodev,size=512m,mode=1777",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=512m",
        "--mount", f"type=bind,source={workspace.code},target=/mnt/checked-addons,readonly",
        "--env", "HOME=/tmp", "--label", label, "odoo:19.0", "odoo", "-d", "checks",
    ]  # fmt: skip
    assert isolation.network_args(RUN) == ["docker", "network", "create", "--internal", "--label", label,
                                           f"sudoo-checks-{RUN}"]  # fmt: skip
    for bad in ("BAD", "a b", ""):
        with pytest.raises(CheckRefused):
            isolation.network_name(bad)
    for bad in ("sudoo-checks-hooks-", "other", "sudoo-checks-hooks-UP"):
        with pytest.raises(CheckRefused):
            isolation.fetch_args(RUN, "img", workspace, bad)


def test_the_boundaries_of_the_checks_folder_and_the_variables(tmp_path: Path) -> None:
    # a work folder two levels below the root is still a folder of the panel (/srv/checks); one level is not
    shallow = Workspace(base="/srv", code="/srv/a", inputs="/srv/b")
    with pytest.raises(CheckRefused):
        shallow.validate(shallow.code)
    Workspace(base="/srv/checks", code="/srv/checks/a", inputs="/srv/checks/b").validate("/srv/checks/a")
    base = tmp_path / "w"
    (base / "c").mkdir(parents=True)
    (base / "i").mkdir()
    workspace = Workspace(base=str(base), code=str(base / "c"), inputs=str(base / "i"))
    args = isolation.run_args(RUN, "x", "img", ["true"], workspace, env={"XDG_CACHE_HOME": "/tmp/a b"},
                              cache="sudoo-checks-hooks-acme")  # fmt: skip
    assert "XDG_CACHE_HOME=/tmp/a b" in args  # a space is not a control character
    assert f"type=bind,source={workspace.code},target=/code,readonly" in args  # the cache adds to the mounts
