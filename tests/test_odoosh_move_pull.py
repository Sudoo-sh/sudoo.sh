"""The pull over SSH as a step of the guided move (projects/odoosh_move.py "pull"): the step is pulling while the
background pull runs, takes its upload when it is done, goes back to waiting with the reason when it failed, and the
route is refused while ODOOSH_SSH_ENABLED is off. The pull itself is tested in test_odoosh_ssh.py."""

# ruff: noqa: F811
from __future__ import annotations

from typing import Any

import pytest

from sudoo.projects import odoosh_move as om
from test_odoosh_move_api import ApiFake, Client, project  # noqa: F401


class PullFake(ApiFake):
    def __init__(self) -> None:
        super().__init__()
        self.pulls: list[tuple[str, str, str, str]] = []
        self.status: dict[str, Any] | None = None

    def start_pull(self, project_id: str, branch: str, holder_name: str, user: str) -> None:
        self.pulls.append((project_id, branch, holder_name, user))
        self.status = {"state": "running", "lines": [], "upload": None, "error": None}

    def pull_status(self, project_id: str, branch: str) -> dict[str, Any] | None:
        return self.status


def _plan(client: Any, headers: dict[str, str], project: str) -> tuple[str, str]:
    base = f"/api/v1/projects/{project}/odoosh-move"
    doc = client.post(base, json={}, headers=headers).get_json()["data"]
    return base, f"{base}/{doc['id']}"


def _step(client: Any, headers: dict[str, str], url: str, branch: str, action: str) -> Any:
    return client.post(f"{url}/step", json={"branch": branch, "action": action}, headers=headers)


def _state(client: Any, url: str, branch: str) -> dict[str, Any]:
    data = client.get(url).get_json()["data"]
    return next(s for s in data["steps"] if s["branch"] == branch)


def test_a_pull_runs_then_its_upload_is_attached(admin: Client, project: str, monkeypatch: pytest.MonkeyPatch) -> None:
    client, headers = admin
    fake = PullFake()
    monkeypatch.setattr(om, "driver", fake)
    _base, url = _plan(client, headers, project)
    started = _step(client, headers, url, "qa", "pull")
    assert started.status_code == 200, started.get_json()
    assert fake.pulls == [(project, "qa", "om-qa", "admin1")]
    assert _state(client, url, "qa")["state"] == "pulling"
    assert _state(client, url, "qa")["state"] == "pulling"  # still running: nothing changes
    fake.status = {"state": "done", "lines": [], "upload": {"id": "up-pulled"}, "error": None}
    done = _state(client, url, "qa")
    assert done["state"] == "file_ready" and done["file"]["upload"] == "up-pulled"
    assert _step(client, headers, url, "qa", "pull").status_code == 200  # may pull again before importing


def test_a_failed_pull_puts_the_step_back_to_waiting_with_the_reason(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    fake = PullFake()
    monkeypatch.setattr(om, "driver", fake)
    _base, url = _plan(client, headers, project)
    assert _step(client, headers, url, "qa", "pull").status_code == 200
    fake.status = {"state": "failed", "lines": [], "upload": None, "error": "The connection was refused."}
    step = _state(client, url, "qa")
    assert step["state"] == "waiting" and step["error"] == "The connection was refused." and step["file"] is None


def test_a_branch_being_pulled_cannot_be_skipped_or_changed_meanwhile(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin
    monkeypatch.setattr(om, "driver", PullFake())
    _base, url = _plan(client, headers, project)
    assert _step(client, headers, url, "qa", "pull").status_code == 200
    assert _step(client, headers, url, "qa", "skip").status_code == 409
    changed = client.post(
        f"{url}/step", json={"branch": "qa", "action": "stage", "stage": "development"}, headers=headers
    )
    assert changed.status_code == 409


def test_the_pull_is_refused_while_the_ssh_setting_is_off(
    admin: Client, project: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, headers = admin

    class Real(ApiFake):
        start_pull = om.Driver.start_pull

    monkeypatch.setattr(om, "driver", Real())
    _base, url = _plan(client, headers, project)
    refused = _step(client, headers, url, "qa", "pull")
    assert refused.status_code == 403 and "is off" in refused.get_json()["detail"]
    assert _state(client, url, "qa")["state"] == "waiting"
