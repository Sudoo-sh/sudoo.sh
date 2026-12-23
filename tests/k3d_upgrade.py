"""An instance made by the last release, applied by the changed code, on a real cluster: its pods must go on as they are.

Not a test file: .github/workflows/kubernetes.yml runs the first command with the last release's code and the second with
the changed one, both on the same ODOO_ROOT, so it uses only what both have.

    export ODOO_ROOT=<empty folder> KUBERNETES_KUBECONFIG=<the panel's kubeconfig.json>
    (cd <last release> && uv run python <this file> make <state.json>)
    uv run python tests/k3d_upgrade.py apply <state.json>

`apply` deletes the instance at the end. A release that changes an instance's objects on purpose restarts its pods and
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
from sudoo.engines.kubernetes import engine, manifests
from sudoo.instances import odoo, store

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
    state.write_text(json.dumps(found, indent=2))


def apply(state: Path) -> None:
    kube, job = engines.named("kubernetes"), Job()
    before = json.loads(state.read_text())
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
