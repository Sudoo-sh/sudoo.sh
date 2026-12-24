"""Shells in an instance of another framework than the default one: the framework names what can be opened, the rules
(webshell/policy.py) are the same."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from flask.testing import FlaskClient
from tests.test_framework_lifecycle import NAME, World
from tests.test_framework_lifecycle import world as world
from tests.test_shell_welcome import ESCAPES, _terminal

from sudoo.config import Settings, live
from sudoo.frameworks.frappe import FrappeFramework
from sudoo.instances import store
from sudoo.webshell import policy, welcome
from sudoo.webshell.policy import Refused

Client = tuple[FlaskClient, dict[str, str]]
OWNER = {"name": "root1", "role": "super_admin"}


@pytest.fixture(autouse=True)
def rules(world: World) -> Iterator[None]:
    live.change({"shell_enabled": True, "shell_root": True})
    yield
    live.change(dict.fromkeys(live.overrides()))


def refusal(*args: Any, **options: Any) -> Refused:
    with pytest.raises(Refused) as caught:
        policy.plan(*args, **options)
    return caught.value


def test_what_each_shell_runs() -> None:
    terminal = policy.plan(OWNER, NAME, "shell")
    assert (terminal.container, terminal.container_user) == (store.container(NAME, "web"), "sample")
    assert terminal.argv[-3:] == ("sh", "-c", welcome.START) and terminal.workdir == "/srv"
    env = dict(terminal.env)
    assert env["SUDOO_INSTANCE"] == env["HOSTNAME"] == NAME and "sample check\tLook at it" in env["SUDOO_HELP"]
    assert not [key for key in env if "ODOO" in key or key.startswith("PG")]
    console = policy.plan(OWNER, NAME, "console")
    assert console.argv[-2:] == ("sample", "console") and console.service == "web" and console.env == ()


def test_only_what_the_framework_names() -> None:
    for target in ("odoo-shell", "psql", "database", "other"):
        assert refusal(OWNER, NAME, target).status == 400
    assert str(refusal(OWNER, NAME, "psql")) == 'Choose "shell" or "console".'


def test_no_shell_as_root() -> None:
    assert refusal(OWNER, NAME, "shell", as_root=True).code == "root-off"


def test_production_is_confirmed_every_time_and_the_database_has_its_own_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import frameworks

    store.update_env(NAME, STAGE="production")
    assert refusal(OWNER, NAME, "console").code == "confirm-production"
    assert policy.plan(OWNER, NAME, "console", confirmed=True).production
    monkeypatch.setattr(type(frameworks.of(NAME)), "shells", FrappeFramework(Settings()).shells)
    monkeypatch.setattr(policy, "_psql_in_production", lambda user, name: False)
    assert refusal(OWNER, NAME, "database", confirmed=True).code == "production-psql"


def test_the_terminal_names_the_database_only_to_who_may_open_it(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import frameworks

    monkeypatch.setattr(type(frameworks.of(NAME)), "shells", FrappeFramework(Settings()).shells)

    def shown(user: dict[str, str], **options: Any) -> str:
        return dict(policy.plan(user, NAME, "shell", **options).env)["SUDOO_HELP"]

    assert "mariadb" in shown(OWNER) and "list-apps" in shown(OWNER)
    live.change({"shell_roles": "maintainers"})  # SHELL_PSQL_ROLES stays with administrators
    found = shown({"name": "maria", "role": "maintainer"})
    assert "mariadb" not in found and "list-apps" in found
    store.update_env(NAME, STAGE="production")
    assert "mariadb" in shown(OWNER, confirmed=True)
    monkeypatch.setattr(policy, "_psql_in_production", lambda user, name: False)
    assert "mariadb" not in shown(OWNER, confirmed=True)


def test_the_panel_says_what_can_be_opened(admin: Client) -> None:
    answer: Any = admin[0].get(f"/api/v1/instances/{NAME}/shell").json
    assert list(answer["data"]["targets"]) == ["shell", "console"]
    assert answer["data"]["targets"]["console"]["allowed"] and not answer["data"]["root"]["allowed"]


def test_the_shells_of_frappe() -> None:
    shells = {shell.target: shell for shell in FrappeFramework(Settings()).shells}
    assert list(shells) == ["shell", "console", "database"]
    assert all((shell.service, shell.user) == ("web", "frappe") for shell in shells.values())
    assert shells["console"].command[-1] == "console" and shells["database"].command[-1] == "mariadb"


def test_the_welcome(tmp_path: Path) -> None:
    given = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TERM": "xterm", "NO_COLOR": "1"}
    env = welcome.other_environment(NAME, {"STAGE": "staging"}, "Sample 1.0", "/", (("sample check", "Look at it"),))
    shown = ESCAPES.sub("", _terminal(given | env, tmp_path, ["cd /tmp", "cd", "echo at $PWD; hostname"])).replace(
        "\r", ""
    )
    assert f"You are connected to the staging instance {NAME}\nrunning Sample 1.0\n" in shown
    assert "  sample check\n      Look at it\n" in shown and f"at /\n{NAME}\n" in shown
    assert "Odoo" not in shown and f"{NAME} [staging]:~$ echo" in shown


def test_a_terminal_does_not_ask_nvm_to_write_into_the_image(tmp_path: Path) -> None:
    """The image switches it on, and the rm it then runs fails with "Read-only file system" in front of the person."""
    (tmp_path / ".bashrc").write_text('echo "a link anew: $NVM_SYMLINK_CURRENT"\n')
    given = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "TERM": "xterm", "NVM_SYMLINK_CURRENT": "true"}
    env = welcome.other_environment(NAME, {"STAGE": "staging"}, "Sample 1.0", "/", ())
    assert "a link anew: false" in _terminal(given | env, tmp_path, [])
