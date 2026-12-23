"""Odoo on the Kubernetes engine (engines/kubernetes/layout.py):

    Secret odoo-config (odoo.conf)        Secret db (password)       PVCs odoo-data, db-data, addons
    StatefulSet + Service db (PostgreSQL) Deployment + Service odoo  NetworkPolicies between them
    runner Jobs odoo-run-<id> (made on demand)   Jobs odoo-pip-<id> (made when Python libraries are installed: pip_job)

The Odoo pods (server and runners) carry the role label "odoo", the one the database's policy lets in.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sudoo.engines.kubernetes import manifests
from sudoo.engines.kubernetes.layout import ClusterLayout, Workload

ODOO_UID, ODOO_GID = 100, 101  # the official Odoo image's user
POSTGRES_UID = 999  # the official PostgreSQL image's user
ODOO_HTTP, ODOO_GEVENT, POSTGRES_PORT = 8069, 8072, 5432
FILESTORE_ROOT = "/var/lib/odoo"
ADDONS_MOUNT = "/mnt/extra-addons"  # as with Docker (instances/odoo.py CUSTOM_ADDONS_MOUNT)


class OdooLayout(ClusterLayout):
    workloads = {
        "odoo": Workload("Deployment", "odoo", "Odoo", "odoo"),
        "db": Workload("StatefulSet", "db", "the database", "postgres"),
    }
    host_key = "ODOO_HOST"
    code_mount = ADDONS_MOUNT
    program = "odoo"

    def refusal(self, env: Mapping[str, str]) -> str | None:
        if env.get("EDITION") == "enterprise":
            return "Enterprise instances cannot run on the Kubernetes engine yet (beta)."
        return None

    def run_settings(self, name: str) -> list[dict[str, Any]]:
        from sudoo.instances import store

        return [secrets(name, store.config_file(name).read_text(), "")[0]]

    def objects(
        self, name: str, env: Mapping[str, str], settings: Any, replicas: Mapping[str, int], nodes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        from sudoo.instances import resources, store

        conf_text, limits = store.config_file(name).read_text(), resources.effective(name)
        ports = [int(env["ODOO_PORT"])]
        if env.get("ODOO_WORKERS", "0") not in ("", "0") and env.get("ODOO_GEVENT_PORT", "").isdigit():
            ports.append(int(env["ODOO_GEVENT_PORT"]))
        sizes = _sizes(settings)
        return [
            manifests.namespace(name, env),
            manifests.role_binding(name),
            *manifests.quota(name, settings, sum(sizes.values()), len(sizes), len(self.workloads)),
            *network_policies(name, manifests.node_blocks(nodes), ports, manifests.mail_egress(env, settings)),
            *secrets(name, conf_text, env["DB_PASSWORD"]),
            *volumes(name, settings),
            *database(name, settings.postgres_image, limits, replicas["db"]),
            *odoo(name, _image(env, settings), limits, replicas["odoo"], manifests.config_hash(conf_text), ports),
        ]

    def runner(self, name: str, job_name: str, settings: Any) -> dict[str, Any]:
        from sudoo.instances import resources, store

        return runner_job(name, job_name, _image(store.read_env(name), settings), resources.effective(name))

    def pip_runner(self, name: str, job_name: str, settings: Any) -> dict[str, Any]:
        from sudoo.instances import resources, store

        seconds = int(settings.install_python_requirements_timeout_seconds) + 600
        return pip_job(name, job_name, _image(store.read_env(name), settings), resources.effective(name), seconds)


def _image(env: Mapping[str, str], settings: Any) -> str:
    return f"{settings.odoo_image}:{env['ODOO_VERSION']}"


def network_policies(
    name: str, gateway_blocks: list[str], ports: list[int], mail: tuple[list[str], int] | None = None
) -> list[dict[str, Any]]:
    """Default deny in both directions, then only: DNS for every pod; Odoo pods to their own database; the database
    from Odoo pods; Odoo's ports from the nodes (the gateway, on a node's host network). Nothing from or to another
    namespace. With mail = (addresses, port) (the panel's outgoing mail server, settings.kubernetes_mail_egress),
    Odoo pods may also open TCP connections to exactly those addresses on that port, and nowhere else. The policy
    odoo-to-mail is always present: without mail it has no rule, which allows nothing."""

    def policy(policy_name: str, selector: dict[str, str], types: list[str], **rules: Any) -> dict[str, Any]:
        return manifests.network_policy(name, policy_name, selector, types, **rules)

    odoo_pods, db_pods = {"sudoo.sh/role": "odoo"}, {"sudoo.sh/role": "db"}
    found = [
        *manifests.base_policies(name),
        policy("odoo-to-db", odoo_pods, ["Egress"],
               egress=[{"to": [{"podSelector": {"matchLabels": db_pods}}],
                        "ports": [{"protocol": "TCP", "port": POSTGRES_PORT}]}]),
        policy("db-from-odoo", db_pods, ["Ingress"],
               ingress=[{"from": [{"podSelector": {"matchLabels": odoo_pods}}],
                         "ports": [{"protocol": "TCP", "port": POSTGRES_PORT}]}]),
    ]  # fmt: skip
    mail_blocks_found, mail_port = mail or ([], 0)
    found.append(
        policy("odoo-to-mail", odoo_pods, ["Egress"],
               egress=[{"to": [{"ipBlock": {"cidr": block}} for block in mail_blocks_found],
                        "ports": [{"protocol": "TCP", "port": mail_port}]}] if mail_blocks_found else [])
    )  # fmt: skip
    if gateway_blocks:
        found.append(
            policy(
                "odoo-from-gateway",
                {**odoo_pods, "sudoo.sh/component": "server"},
                ["Ingress"],
                ingress=[
                    {
                        "from": [{"ipBlock": {"cidr": block}} for block in gateway_blocks],
                        "ports": [{"protocol": "TCP", "port": port} for port in ports],
                    }
                ],
            )
        )
    return found


def secrets(name: str, conf_text: str, db_password: str) -> list[dict[str, Any]]:
    ns = manifests.namespace_of(name)
    config = manifests.meta("Secret", "odoo-config", ns, name)
    config.update(type="Opaque", stringData={"odoo.conf": conf_text})
    db = manifests.meta("Secret", "db", ns, name)
    db.update(type="Opaque", stringData={"password": db_password})
    return [config, db]


def volumes(name: str, settings: Any) -> list[dict[str, Any]]:
    return [manifests.volume_claim(name, claim, size, settings) for claim, size in _sizes(settings).items()]


def _sizes(settings: Any) -> dict[str, float]:
    return {
        "odoo-data": settings.kubernetes_files_size_gb,
        "db-data": settings.kubernetes_db_size_gb,
        "addons": settings.kubernetes_addons_size_gb,
    }


# ---------------------------------------------------------------- PostgreSQL


def database(name: str, image: str, limits: Mapping[str, Any], replicas: int) -> list[dict[str, Any]]:
    ns = manifests.namespace_of(name)
    args = []
    if int(limits.get("db_max_connections") or 0):
        args = ["postgres", "-c", f"max_connections={int(limits['db_max_connections'])}"]
    container: dict[str, Any] = {
        "name": "db",
        "image": image,
        "env": [
            {"name": "POSTGRES_USER", "value": "odoo"},
            {"name": "POSTGRES_DB", "value": "postgres"},
            {"name": "PGDATA", "value": "/var/lib/postgresql/data/pgdata"},
            {"name": "POSTGRES_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "db", "key": "password"}}},
        ],
        "ports": [{"name": "postgres", "containerPort": POSTGRES_PORT}],
        "volumeMounts": [{"name": "data", "mountPath": "/var/lib/postgresql/data"},
                         {"name": "run", "mountPath": "/var/run/postgresql"}],  # fmt: skip
        "readinessProbe": {
            "exec": {"command": ["pg_isready", "-q", "-h", "127.0.0.1", "-U", "odoo"]},
            "periodSeconds": 3,
            "failureThreshold": 3,
        },
        "resources": manifests.container_resources("db", limits, "128Mi"),
        "securityContext": manifests.restricted_container(),
        **({"args": args} if args else {}),
    }
    statefulset = manifests.meta("StatefulSet", "db", ns, name)
    statefulset["spec"] = {
        "serviceName": "db",
        "replicas": replicas,
        "selector": {"matchLabels": manifests.labels(name, "db")},
        "template": {
            "metadata": {"labels": manifests.labels(name, "db", "server")},
            "spec": {
                "automountServiceAccountToken": False,
                "enableServiceLinks": False,
                "securityContext": manifests.pod_security(POSTGRES_UID, POSTGRES_UID),
                "terminationGracePeriodSeconds": 60,
                "containers": [container],
                "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": "db-data"}},
                            {"name": "run", "emptyDir": {}}],  # fmt: skip
            },
        },
    }
    service = manifests.meta("Service", "db", ns, name)
    service["spec"] = {
        "type": "ClusterIP",
        "selector": manifests.labels(name, "db"),
        "ports": [{"name": "postgres", "port": POSTGRES_PORT, "targetPort": POSTGRES_PORT}],
    }
    return [statefulset, service]


# ---------------------------------------------------------------- Odoo


def odoo_pod_spec(name: str, image: str, limits: Mapping[str, Any], runner: bool = False) -> dict[str, Any]:
    """The pod of the instance's Odoo; a runner (runner=True) sleeps instead, so commands run in it through exec,
    with the add-ons volume writable (the panel copies the code into it)."""
    container: dict[str, Any] = {
        "name": "odoo",
        "image": image,
        "volumeMounts": [
            {"name": "config", "mountPath": "/etc/odoo", "readOnly": True},
            {"name": "data", "mountPath": FILESTORE_ROOT},
            {"name": "addons", "mountPath": ADDONS_MOUNT, "readOnly": not runner},
            {"name": "tmp", "mountPath": "/tmp"},
        ],
        "resources": manifests.container_resources("odoo", limits, "256Mi"),
        "securityContext": manifests.restricted_container(),
    }
    if runner:
        container["command"] = ["sleep", str(manifests.RUNNER_SECONDS)]
    else:
        container["ports"] = [
            {"name": "http", "containerPort": ODOO_HTTP},
            {"name": "gevent", "containerPort": ODOO_GEVENT},
        ]
        container["readinessProbe"] = {"tcpSocket": {"port": ODOO_HTTP}, "periodSeconds": 5, "failureThreshold": 3}
    return {
        "automountServiceAccountToken": False,
        "enableServiceLinks": False,
        "securityContext": manifests.pod_security(ODOO_UID, ODOO_GID),
        "terminationGracePeriodSeconds": 30,
        "containers": [container],
        "volumes": [
            {"name": "config", "secret": {"secretName": "odoo-config", "defaultMode": 0o440}},
            {"name": "data", "persistentVolumeClaim": {"claimName": "odoo-data"}},
            {"name": "addons", "persistentVolumeClaim": {"claimName": "addons"}},
            {"name": "tmp", "emptyDir": {}},
        ],
    }


def odoo(
    name: str, image: str, limits: Mapping[str, Any], replicas: int, conf_hash: str, ports: list[int]
) -> list[dict[str, Any]]:
    """The Deployment and the Service: the Service listens on the instance's own ports (ODOO_PORT, and
    ODOO_GEVENT_PORT with workers), so the gateway reaches it the way it reaches a Docker instance."""
    ns = manifests.namespace_of(name)
    deployment = manifests.meta("Deployment", "odoo", ns, name)
    deployment["spec"] = {
        "replicas": replicas,
        "strategy": {"type": "Recreate"},  # ReadWriteOnce volumes: never two Odoo at once
        "selector": {"matchLabels": manifests.labels(name, "odoo", "server")},
        "template": {
            "metadata": {
                "labels": manifests.labels(name, "odoo", "server"),
                "annotations": {"sudoo.sh/config-hash": conf_hash},  # a changed odoo.conf restarts Odoo
            },
            "spec": odoo_pod_spec(name, image, limits),
        },
    }
    service = manifests.meta("Service", "odoo", ns, name)
    service["spec"] = {
        "type": "ClusterIP",
        "selector": manifests.labels(name, "odoo", "server"),
        "ports": [
            {"name": "http", "port": ports[0], "targetPort": ODOO_HTTP},
            *([{"name": "gevent", "port": ports[1], "targetPort": ODOO_GEVENT}] if len(ports) > 1 else []),
        ],
    }
    return [deployment, service]


def runner_job(name: str, job_name: str, image: str, limits: Mapping[str, Any]) -> dict[str, Any]:
    """A short-lived Job whose pod sleeps beside Odoo with its volumes: odoo -i, odoo shell, the filestore of a
    backup or a restore, the code copied in, all through exec. Deleted when done; it ends by itself otherwise."""
    job = manifests.meta("Job", job_name, manifests.namespace_of(name), name)
    job["metadata"]["labels"] = manifests.labels(name, "odoo", "runner")
    job["spec"] = {
        "backoffLimit": 0,
        "activeDeadlineSeconds": manifests.RUNNER_SECONDS,
        "ttlSecondsAfterFinished": 300,
        "template": {
            "metadata": {"labels": manifests.labels(name, "odoo", "runner")},
            "spec": {**odoo_pod_spec(name, image, limits, runner=True), "restartPolicy": "Never"},
        },
    }
    return job


def pip_job(name: str, job_name: str, image: str, limits: Mapping[str, Any], seconds: int) -> dict[str, Any]:
    """A runner for pip, with a role of its own: the database's policy does not let it in, and manifests.pip_policy says what
    it reaches. A package may run its own code while it is installed, so the pod gets the folder of the Python
    libraries and nothing else of the instance: no odoo.conf, code, stored files or sessions."""
    job = runner_job(name, job_name, image, limits)
    spec = job["spec"]["template"]["spec"]
    job["metadata"]["labels"] = job["spec"]["template"]["metadata"]["labels"] = manifests.labels(name, "pip", "runner")
    job["spec"]["activeDeadlineSeconds"] = seconds
    spec["containers"][0]["volumeMounts"] = [
        {"name": "data", "mountPath": f"{FILESTORE_ROOT}/.local", "subPath": ".local"},
        {"name": "tmp", "mountPath": "/tmp"},
    ]
    spec["volumes"] = [volume for volume in spec["volumes"] if volume["name"] in ("data", "tmp")]
    return job
