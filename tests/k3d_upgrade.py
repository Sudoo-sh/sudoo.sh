"""Instances made by the last release, applied by the changed code: on a real cluster the pods, and with Docker the
containers, must go on as they are.

Not a test file: .github/workflows/kubernetes.yml runs the first command with the last release's code and the second with
the changed one, both on the same ODOO_ROOT, so it uses only what both have.

    export ODOO_ROOT=<empty folder> KUBERNETES_KUBECONFIG=<the panel's kubeconfig.json>
    (cd <last release> && uv run python <this file> make <state.json>)
    uv run python tests/k3d_upgrade.py apply <state.json>

With Docker, three instances are written by the release (development, staging, and production with workers and limits);
the last one runs. The changed code reads the release's own state and .env and applies each twice: the Compose file, the
configuration, .env and the panel's record must stay as they are to the byte, and the containers must be the same ones.

`apply` deletes the instances at the end. A release that changes an instance's objects on purpose restarts its pods and
fails here: say so in the pull request.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import sudoo
from sudoo import engines
from sudoo.config import live, settings
from sudoo.core import jobs
from sudoo.engines.kubernetes import engine, manifests
from sudoo.instances import integrity, odoo, store

NAME, DATABASE = "k3dupgrade", "k3dupgrade"


class Job:
    def write(self, text: str) -> None:
        print(text, end="", flush=True)

    def step(self, text: str) -> None:
        print(f"step: {text}", flush=True)


def what_runs() -> dict[str, Any]:
    """The pods (identity, start, restarts) and the generation of each workload, which Kubernetes raises whenever the
    specification changes."""
    client, namespace = engine.api(), manifests.namespace_of(NAME)
    pods = {
        pod["metadata"]["name"]: {
            "uid": pod["metadata"]["uid"],
            "started": pod["status"].get("startTime"),
            "containers": [[c["containerID"], c["restartCount"]] for c in pod["status"].get("containerStatuses") or []],
        }
        for pod in client.list("Pod", namespace, "sudoo.sh/component=server")
    }
    workloads = {
        f"{kind}/{found['metadata']['name']}": found["metadata"]["generation"]
        for kind in ("Deployment", "StatefulSet")
        for found in client.list(kind, namespace)
    }
    return {"pods": pods, "workloads": workloads}


# ---------------------------------------------------------------- Docker

LIMITS = {
    "production_odoo_workers": 2, "production_odoo_memory_limit": "1g", "production_odoo_cpu_limit": 1.5,
    "production_db_memory_limit": "512m", "production_db_max_connections": 80,
}  # fmt: skip
DOCKER = {"dockerdev": "development", "dockerstage": "staging", "dockerlive": "production"}
RUNS = "dockerlive"


def written(name: str) -> dict[str, Any]:
    """What the panel wrote for the instance, and what it remembers of it."""
    files = {
        path: (store.folder(name) / path).read_text() for path in ("docker-compose.yml", "config/odoo.conf", ".env")
    }
    record = dict(integrity.record(name) or {})
    record.pop("applied_at", None)
    return {"files": files, "record": record}


def containers() -> dict[str, Any]:
    """The containers of the instance that runs, with when they started: a changed one is another container."""
    label = f"label=com.docker.compose.project=odoo-{RUNS}"
    found = subprocess.run(["docker", "ps", "-q", "--no-trunc", "--filter", label], capture_output=True, text=True)
    shown = subprocess.run(["docker", "inspect", *found.stdout.split()], check=True, capture_output=True, text=True)
    return {c["Name"]: [c["Id"], c["State"]["StartedAt"], c["RestartCount"]] for c in json.loads(shown.stdout)}


def drift() -> list[list[str]]:
    """What the integrity check reports of the instance that runs."""
    return sorted([found.part, found.text] for found in integrity.findings(RUNS))


def docker_job(name: str) -> jobs.Job:
    return jobs.Job(name, "Upgrade check", "test", "ci")


def make_docker() -> dict[str, Any]:
    live.change(LIMITS)
    for number, (name, stage) in enumerate(DOCKER.items()):
        folder = store.folder(name)
        (folder / "config").mkdir(parents=True)
        (folder / "addons").mkdir()
        store.write_env(
            name,
            {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": name, "DB_PASSWORD": "s3cret$pw",
             "ODOO_PORT": 28620 + number, "GATEWAY_PORT": 8620 + number, "STAGE": stage, "INSTANCE_ID": f"{number}" * 32,
             "GIT_BRANCH": "main", "CREATED_AT": 1_800_000_000},
        )  # fmt: skip
        store.config_file(name).write_text("[options]\ndb_host = db\ndb_user = odoo\ndb_password = s3cret$pw\n")
        engines.of(name).apply(docker_job(name), name)
    engines.of(RUNS).up(docker_job(RUNS), RUNS, timeout=600)
    found = {"written": {name: written(name) for name in DOCKER}, "containers": containers(), "drift": drift()}
    assert len(found["containers"]) == 2, found["containers"]
    return found


def apply_docker(before: dict[str, Any]) -> None:
    try:
        for _ in range(2):
            for name in DOCKER:
                engines.of(name).apply(docker_job(name), name)
            engines.of(RUNS).up(docker_job(RUNS), RUNS, timeout=600)  # Compose makes a changed container anew
        for name in DOCKER:
            now = written(name)
            for part, was in (before["written"][name]["files"] | before["written"][name]["record"]).items():
                found = (now["files"] | now["record"]).get(part)
                if found != was:
                    sys.exit(f"Applying changed {part} of {name}.\nbefore: {was}\nafter:  {found}")
        if containers() != before["containers"]:
            sys.exit(f"Applying changed the containers.\nbefore: {before['containers']}\nafter:  {containers()}")
        if drift() != before["drift"]:
            sys.exit(f"The integrity check found {before['drift']} before and {drift()} now.")
        print("The changed code applied the Docker instances twice: the same files, the same containers.")
    finally:
        for name in DOCKER:
            engines.of(name).remove(docker_job(name), name, checked=False)


# ---------------------------------------------------------------- Kubernetes


def make(state: Path) -> None:
    folder = store.folder(NAME)
    (folder / "config").mkdir(parents=True)
    (folder / "addons").mkdir()
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": DATABASE, "DB_PASSWORD": "pw", "ODOO_PORT": 28610,
         "GATEWAY_PORT": 8610, "STAGE": "development", "ENGINE": "kubernetes"},
    )  # fmt: skip
    store.config_file(NAME).write_text("[options]\ndb_host = db\ndb_user = odoo\ndb_password = pw\n")
    kube, job = engines.named("kubernetes"), Job()
    kube.apply(job, NAME)  # type: ignore[arg-type]
    kube.up(job, NAME, "db", timeout=600)  # type: ignore[arg-type]
    subprocess.run(
        odoo.run_cmd(NAME, "-d", DATABASE, "-i", "base", "--stop-after-init", "--no-http"), check=True, timeout=900
    )
    kube.up(job, NAME, "odoo", timeout=600)  # type: ignore[arg-type]

    def answers() -> bool:
        pod = engine.running_pod(engine.api(), NAME, "odoo")
        return pod is not None and engine.ready(pod)

    engine.wait("Odoo's port", answers, 300, 2)
    found = what_runs()
    assert len(found["pods"]) == 2, found
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({**found, "docker": make_docker()}, indent=2))


def apply(state: Path) -> None:
    kube, job = engines.named("kubernetes"), Job()
    before = json.loads(state.read_text())
    apply_docker(before.pop("docker"))
    try:
        assert what_runs() == before, "the pods changed before anything was applied"
        for _ in range(2):
            kube.apply(job, NAME)  # type: ignore[arg-type]
        time.sleep(30)  # a changed pod template would have started its new pod by now
        after = what_runs()
        if after != before:
            sys.exit(f"Applying changed what runs.\nbefore: {json.dumps(before)}\nafter:  {json.dumps(after)}")
        print("The changed code applied the instance twice: the same pods, never restarted.")
    finally:
        kube.remove(job, NAME, checked=False)  # type: ignore[arg-type]


if __name__ == "__main__":
    print(f"{sys.argv[1]} with {Path(sudoo.__file__).parent}", flush=True)
    {"make": make, "apply": apply}[sys.argv[1]](Path(sys.argv[2]))
