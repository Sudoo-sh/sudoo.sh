"""The Kubernetes engine (beta) against a fake API: the objects of an instance and their isolation, applying,
starting and stopping, the commands it runs, the join command, the API endpoints and the gateway's route.

The same paths against a real k3d cluster: tests/test_kubernetes_k3d.py (SUDOO_K3D_TESTS=1)."""

from __future__ import annotations

import base64
import contextlib
import copy
import json
import os
import shutil
import subprocess
import tarfile
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import engines
from sudoo.config import settings
from sudoo.engines.kubernetes import cli, cluster, engine, manifests, streams
from sudoo.engines.kubernetes.api import Access, AccessError, ApiError
from sudoo.frameworks.odoo import kubernetes as on_cluster
from sudoo.instances import gateway, gateway_service, store

NAME = "kube1"
NS = f"sudoo-{NAME}"
Client = tuple[FlaskClient, dict[str, str]]


class FakeApi:
    """The objects the panel applied, and pods that follow the replicas it asks for."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str | None, str], dict[str, Any]] = {}
        self.created: list[dict[str, Any]] = []
        self.deleted: list[tuple[str, str]] = []
        self.access = Access(server="https://k3s.test:6443", ca_pem="CA PEM\n", token="t")
        self.nodes = [
            {"metadata": {"name": "server-0", "labels": {"node-role.kubernetes.io/control-plane": "true"},
                          "creationTimestamp": "2026-11-23T10:00:00Z"},
             "spec": {"podCIDR": "10.42.0.0/24"},
             "status": {"conditions": [{"type": "Ready", "status": "True"}],
                        "allocatable": {"cpu": "4", "memory": "8Gi"},
                        "nodeInfo": {"kubeletVersion": "v1.36.6+k3s1"},
                        "addresses": [{"type": "InternalIP", "address": "10.0.0.2"}]}},
            {"metadata": {"name": "agent-0", "labels": {}}, "spec": {"podCIDRs": ["10.42.1.0/24"]},
             "status": {"conditions": [{"type": "Ready", "status": "False"}],
                        "capacity": {"cpu": "2", "memory": "4096Mi"}, "nodeInfo": {"kubeletVersion": "v1.36.6+k3s1"}}},
        ]  # fmt: skip

    def get(self, kind: str, name: str, namespace: str | None = None) -> dict[str, Any] | None:
        found = self.objects.get((kind, namespace, name))
        return copy.deepcopy(found) if found else None

    def list(self, kind: str, namespace: str | None = None, selector: str = "") -> list[dict[str, Any]]:
        if kind == "Node":
            return self.nodes
        if kind == "NodeMetrics":
            return [{"metadata": {"name": "server-0"}, "usage": {"cpu": "500m", "memory": "2Gi"}}]
        if kind == "PodMetrics":
            return [{"containers": [{"usage": {"cpu": "250000000n", "memory": "300Mi"}}]}]
        if kind == "Pod":
            wanted = dict(part.split("=") for part in selector.split(",")) if selector else {}
            return [
                p for p in self._pods(namespace) if all(p["metadata"]["labels"].get(k) == v for k, v in wanted.items())
            ]
        return [o for (k, ns, _), o in self.objects.items() if k == kind and ns == namespace]

    def _pods(self, namespace: str | None) -> list[dict[str, Any]]:
        pods = []
        for (kind, ns, role), found in sorted(self.objects.items(), key=lambda item: item[0][0]):
            if kind in ("Deployment", "StatefulSet") and ns == namespace and found["spec"]["replicas"]:
                labels = found["spec"]["template"]["metadata"]["labels"]
                pods.append({
                    "metadata": {"name": f"{role}-0", "namespace": namespace, "labels": labels},
                    "spec": found["spec"]["template"]["spec"],
                    "status": {"phase": "Running", "conditions": [{"type": "Ready", "status": "True"}],
                               "containerStatuses": [{"state": {"running": {"startedAt": "2026-11-23T10:00:00Z"}}}]},
                })  # fmt: skip
        return pods

    def apply(self, obj: dict[str, Any]) -> dict[str, Any]:
        stored = copy.deepcopy(obj)
        if obj["kind"] == "Service":
            stored["spec"]["clusterIP"] = "10.43.0.17" if obj["metadata"]["name"] == "odoo" else "10.43.0.18"
        self.objects[(obj["kind"], obj["metadata"].get("namespace"), obj["metadata"]["name"])] = stored
        return stored

    def patch(self, kind: str, name: str, namespace: str | None, changes: dict[str, Any]) -> dict[str, Any]:
        found = self.objects[(kind, namespace, name)]
        found["spec"].update(changes["spec"])
        return found

    def create(self, obj: dict[str, Any]) -> dict[str, Any]:
        self.created.append(obj)
        return obj

    def delete(self, kind: str, name: str, namespace: str | None = None) -> bool:
        self.deleted.append((kind, name))
        if kind == "Namespace":
            for key in [k for k in self.objects if k[1] == name or (k[0] == "Namespace" and k[2] == name)]:
                del self.objects[key]
        return True


class Job:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def write(self, text: str) -> None:
        self.lines.append(text)

    def step(self, text: str) -> None:
        self.lines.append(f"step: {text}")


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeApi:
    found = FakeApi()
    monkeypatch.setattr(engine, "api", lambda: found)
    monkeypatch.setattr(cluster, "api", lambda: found)
    monkeypatch.setattr(engine, "wait", lambda what, check, timeout, every=1.0: None if check() else pytest.fail(what))
    return found


@pytest.fixture
def instance() -> Iterator[str]:
    folder = store.folder(NAME)
    (folder / "config").mkdir(parents=True, exist_ok=True)
    (folder / "addons").mkdir(exist_ok=True)
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "DB_NAME": NAME, "DB_PASSWORD": "pw", "ODOO_PORT": 28555,
         "GATEWAY_PORT": 8555, "STAGE": "development", "ENGINE": "kubernetes"},
    )  # fmt: skip
    store.config_file(NAME).write_text("[options]\ndb_host = db\ndb_password = pw\n")
    engine.write_record(NAME, addons=engine._addons_fingerprint(store.addons_dir(NAME)))  # nothing to copy
    yield NAME
    shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- the objects and their isolation


def test_the_namespace_enforces_pod_security_restricted() -> None:
    found = manifests.namespace(NAME, {"STAGE": "production", "PROJECT": "acme"})
    labels = found["metadata"]["labels"]
    assert found["metadata"]["name"] == NS
    assert labels["pod-security.kubernetes.io/enforce"] == "restricted"
    assert labels["app.kubernetes.io/managed-by"] == "sudoo"
    assert labels["sudoo.sh/stage"] == "production" and labels["sudoo.sh/project"] == "acme"
    binding = manifests.role_binding(NAME)
    assert binding["roleRef"]["name"] == "sudoo-instance" and binding["metadata"]["namespace"] == NS


def test_network_policies_deny_by_default_and_open_only_the_instance_s_own_paths() -> None:
    blocks = manifests.node_blocks(FakeApi().nodes)
    assert blocks == ["10.42.0.0/32", "10.42.0.1/32", "10.42.1.0/32", "10.42.1.1/32"]
    policies = {p["metadata"]["name"]: p["spec"] for p in on_cluster.network_policies(NAME, blocks, [28555])}
    assert policies["default-deny"] == {"podSelector": {"matchLabels": {}}, "policyTypes": ["Ingress", "Egress"]}
    # the database: only from this namespace's Odoo pods, on 5432 (no namespaceSelector: never another namespace)
    db_from = policies["db-from-odoo"]["ingress"][0]
    assert db_from["from"] == [{"podSelector": {"matchLabels": {"sudoo.sh/role": "odoo"}}}]
    assert db_from["ports"] == [{"protocol": "TCP", "port": 5432}]
    assert policies["odoo-to-db"]["egress"][0]["to"] == [{"podSelector": {"matchLabels": {"sudoo.sh/role": "db"}}}]
    gateway_in = policies["odoo-from-gateway"]["ingress"][0]
    assert [b["ipBlock"]["cidr"] for b in gateway_in["from"]] == blocks
    assert gateway_in["ports"] == [{"protocol": "TCP", "port": 28555}]
    assert all("namespaceSelector" not in str(p) or name == "dns" for name, p in policies.items())


def _lookup(*addresses: str) -> Any:
    return lambda host, port, type=0: [(2, 1, 6, "", (address, 0)) for address in addresses]


def test_mail_blocks_name_only_the_mail_server_s_public_looking_addresses() -> None:
    assert manifests.mail_blocks("203.0.113.10") == ["203.0.113.10/32"]
    assert manifests.mail_blocks("[2001:db8::25]") == ["2001:db8::25/128"]
    found = manifests.mail_blocks("smtp.example.com", _lookup("203.0.113.9", "203.0.113.9", "2001:db8::1"))
    assert found == ["2001:db8::1/128", "203.0.113.9/32"]
    refused = _lookup("127.0.0.1", "169.254.169.254", "0.0.0.0", "224.0.0.1", "::1", "fe80::1")
    assert manifests.mail_blocks("smtp.example.com", refused) == []  # loopback, metadata, link-local, multicast
    assert manifests.mail_blocks("") == [] and manifests.mail_blocks("  ") == []

    def broken(host: str, port: Any, type: int = 0) -> Any:
        raise OSError("no such host")

    assert manifests.mail_blocks("smtp.example.com", broken) == []  # a name that does not resolve opens nothing


def test_mail_egress_follows_the_setting_the_stage_and_the_panel_s_mail_server() -> None:
    def egress(mode: str, stage: str, host: str = "203.0.113.10", port: int = 587) -> Any:
        values = {"kubernetes_mail_egress": mode, "smtp_host": host, "smtp_port": port}
        return manifests.mail_egress({"STAGE": stage}, _Settings(**values))

    assert settings.kubernetes_mail_egress == "off"  # the default: nothing leaves
    assert egress("off", "production") is None
    assert egress("production", "production") == (["203.0.113.10/32"], 587)
    assert egress("production", "staging") is None and egress("production", "") is None
    assert egress("all", "development") == (["203.0.113.10/32"], 587)
    assert egress("all", "production", host="") is None  # no mail server in the panel's settings
    assert egress("all", "production", port=465) == (["203.0.113.10/32"], 465)


def test_the_mail_policy_allows_only_the_mail_server_s_port_from_odoo_pods() -> None:
    def mail_policy(mail: Any) -> dict[str, Any]:
        found = {p["metadata"]["name"]: p["spec"] for p in on_cluster.network_policies(NAME, [], [28555], mail)}
        assert found["default-deny"]["policyTypes"] == ["Ingress", "Egress"]
        return found["odoo-to-mail"]

    closed = mail_policy(None)
    assert closed["egress"] == [] and closed["policyTypes"] == ["Egress"]  # no rule: allows nothing
    assert mail_policy(([], 587))["egress"] == []
    opened = mail_policy((["203.0.113.10/32", "2001:db8::25/128"], 587))
    assert opened["podSelector"] == {"matchLabels": {"sudoo.sh/role": "odoo"}}  # never the database
    assert opened["egress"] == [
        {"to": [{"ipBlock": {"cidr": "203.0.113.10/32"}}, {"ipBlock": {"cidr": "2001:db8::25/128"}}],
         "ports": [{"protocol": "TCP", "port": 587}]}
    ]  # fmt: skip
    assert "namespaceSelector" not in str(opened) and "0.0.0.0" not in str(opened)


def test_apply_opens_the_mail_server_only_when_the_setting_is_on(
    fake: FakeApi, instance: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    kube = engines.named("kubernetes")
    kube.apply(Job(), instance)  # type: ignore[arg-type]
    assert fake.objects[("NetworkPolicy", NS, "odoo-to-mail")]["spec"]["egress"] == []
    on = _Settings(kubernetes_mail_egress="all", smtp_host="203.0.113.10", smtp_port=2525)
    monkeypatch.setattr(engine, "settings", on)
    kube.apply(Job(), instance)  # type: ignore[arg-type]
    rule = fake.objects[("NetworkPolicy", NS, "odoo-to-mail")]["spec"]["egress"]
    assert rule[0]["to"] == [{"ipBlock": {"cidr": "203.0.113.10/32"}}]
    assert rule[0]["ports"] == [{"protocol": "TCP", "port": 2525}]
    monkeypatch.setattr(engine, "settings", _Settings(kubernetes_mail_egress="off"))
    kube.apply(Job(), instance)  # type: ignore[arg-type]
    assert fake.objects[("NetworkPolicy", NS, "odoo-to-mail")]["spec"]["egress"] == []  # closed again


def test_pods_run_restricted_without_a_service_account_token() -> None:
    limits = {"odoo_memory_limit": "2g", "odoo_cpu_limit": 1.5}
    deployment, service = on_cluster.odoo(NAME, "odoo:18.0", limits, 1, "abc", [28555, 28556])
    pod = deployment["spec"]["template"]["spec"]
    container = pod["containers"][0]
    assert pod["automountServiceAccountToken"] is False
    assert pod["securityContext"]["runAsNonRoot"] is True and pod["securityContext"]["runAsUser"] == 100
    assert pod["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}
    assert container["securityContext"] == {
        "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}, "runAsNonRoot": True,
    }  # fmt: skip
    assert container["resources"]["limits"] == {"memory": str(2 * 1024**3), "cpu": "1500m"}
    assert {"name": "addons", "mountPath": "/mnt/extra-addons", "readOnly": True} in container["volumeMounts"]
    assert deployment["spec"]["strategy"] == {"type": "Recreate"}
    assert [p["port"] for p in service["spec"]["ports"]] == [28555, 28556] and service["spec"]["type"] == "ClusterIP"
    runner = on_cluster.runner_job(NAME, "odoo-run-1", "odoo:18.0", {})
    runner_pod = runner["spec"]["template"]["spec"]
    assert runner_pod["containers"][0]["command"][0] == "sleep" and runner_pod["restartPolicy"] == "Never"
    assert runner["spec"]["template"]["metadata"]["labels"]["sudoo.sh/role"] == "odoo"  # reaches its database
    statefulset, _ = on_cluster.database(NAME, "postgres:16", {"db_max_connections": 80}, 0)
    db_pod = statefulset["spec"]["template"]["spec"]
    assert db_pod["securityContext"]["runAsUser"] == 999 and db_pod["automountServiceAccountToken"] is False
    assert db_pod["containers"][0]["args"] == ["postgres", "-c", "max_connections=80"]


def test_quota_and_limits_come_from_the_settings() -> None:
    resource_quota, limit_range = manifests.quota(NAME, settings, 30, 3, 2)
    hard = resource_quota["spec"]["hard"]
    assert hard["limits.memory"] == f"{settings.kubernetes_quota_memory_mb}Mi"
    assert hard["services.nodeports"] == "0" and hard["services.loadbalancers"] == "0"
    assert limit_range["spec"]["limits"][0]["default"]["memory"] == f"{settings.kubernetes_container_memory_mb}Mi"


# ---------------------------------------------------------------- applying, starting, stopping


def test_apply_writes_every_object_and_the_service_address(fake: FakeApi, instance: str) -> None:
    kube = engines.named("kubernetes")
    kube.apply(Job(), instance)  # type: ignore[arg-type]
    kinds = {key[0] for key in fake.objects}
    assert kinds >= {"Namespace", "RoleBinding", "ResourceQuota", "LimitRange", "NetworkPolicy", "Secret",
                     "PersistentVolumeClaim", "StatefulSet", "Deployment", "Service"}  # fmt: skip
    secret = fake.objects[("Secret", NS, "odoo-config")]
    assert "db_password = pw" in secret["stringData"]["odoo.conf"]
    assert fake.objects[("Deployment", NS, "odoo")]["spec"]["replicas"] == 0  # applying starts nothing
    assert store.read_env(instance)["ODOO_HOST"] == "10.43.0.17"
    assert kube.host(store.read_env(instance), "odoo") == "10.43.0.17"
    assert store.exists(instance) and instance in store.names()
    assert gateway.odoo_host(store.read_env(instance)) == "10.43.0.17"

    kube.up(Job(), instance)  # type: ignore[arg-type]
    assert fake.objects[("Deployment", NS, "odoo")]["spec"]["replicas"] == 1
    kube.apply(Job(), instance)  # type: ignore[arg-type]
    assert fake.objects[("StatefulSet", NS, "db")]["spec"]["replicas"] == 1  # applying keeps what runs
    seen = kube.observe([instance])[instance]
    assert seen.services == {"odoo", "db"} and seen.uptime.startswith("Up ")
    assert seen.cpu == 25.0 and seen.memory == 300 * 1024**2

    kube.stop(Job(), instance, "odoo", checked=False)  # type: ignore[arg-type]
    assert fake.objects[("Deployment", NS, "odoo")]["spec"]["replicas"] == 0
    kube.remove(Job(), instance)  # type: ignore[arg-type]
    assert ("Namespace", NS) in fake.deleted


def test_enterprise_is_refused(fake: FakeApi, instance: str) -> None:
    from sudoo.core.jobs import JobError

    store.update_env(instance, EDITION="enterprise")
    with pytest.raises(JobError, match="Enterprise"):
        engines.named("kubernetes").apply(Job(), instance)  # type: ignore[arg-type]


def test_commands_go_through_the_engine_s_command_line(instance: str) -> None:
    kube = engines.of(instance)
    assert kube.kind == "kubernetes"
    base = engine.CLI
    assert kube.exec_cmd(instance, "db", "psql", "-c", "SELECT 1") == [*base, "exec", NAME, "db", "--", "psql", "-c",
                                                                        "SELECT 1"]  # fmt: skip
    assert kube.exec_cmd(instance, "db", "psql", stdin=True)[len(base) :] == [
        "exec",
        "--stdin",
        NAME,
        "db",
        "--",
        "psql",
    ]
    assert kube.run_cmd(instance, "odoo", "odoo", "-i", "base")[len(base) :] == [
        "run",
        NAME,
        "--",
        "odoo",
        "-i",
        "base",
    ]
    assert kube.copy_out_cmd(instance, "odoo", "/var/lib/odoo/filestore/x")[len(base) :] == [
        "copy-out", NAME, "odoo", "/var/lib/odoo/filestore/x"
    ]  # fmt: skip
    assert kube.logs_cmd(instance, "odoo", 20, follow=True)[len(base) :] == ["logs", NAME, "--tail", "20", "--follow"]
    from sudoo.core.jobs import JobError
    from sudoo.instances import backups, logs, odoo

    for command in (kube.run_cmd, kube.logs_cmd):  # only the application has runners and a log there
        with pytest.raises(JobError, match="service db"):
            command(instance, "db", 5)  # type: ignore[operator]
    assert odoo.run_cmd(instance, "shell")[len(base) :] == ["run", NAME, "--", "odoo", "shell"]
    assert logs.odoo_log_command(instance, 5)[len(base) :] == ["logs", NAME, "--tail", "5"]
    assert backups.engines.of(instance).kind == "kubernetes"


def test_the_command_line_runs_exec_in_the_right_pod(
    fake: FakeApi, instance: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake.apply(on_cluster.database(NAME, "postgres:16", {}, 1)[0])
    ran: list[tuple[str, str, str, list[str], bool]] = []

    async def run(api: Any, namespace: str, pod: str, container: str, argv: list[str], stdin: Any, *_: Any) -> int:
        ran.append((namespace, pod, container, argv, stdin is not None))
        return 3

    monkeypatch.setattr(streams, "run", run)
    assert cli.main(["exec", NAME, "db", "--", "psql", "-c", "SELECT 1"]) == 3
    assert ran == [(NS, "db-0", "db", ["psql", "-c", "SELECT 1"], False)]
    assert cli.main(["exec", NAME, "odoo", "--", "true"]) == 1  # Odoo does not run: refused, with the reason
    assert cli.main(["exec", "../x", "db", "--", "true"]) == 2
    assert cli.main(["exec", NAME, "shell", "--", "true"]) == 2  # not a service of Odoo
    assert cli.main(["copy-out", NAME, "db", "/var/lib"]) == 2


class Cluster:
    """The add-ons volume, and what ran in the instance's one-off pods, with the code Odoo found there."""

    def __init__(self, fake: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
        self.volume: dict[str, str] = {}
        self.pods: list[str] = []
        self.ran: list[tuple[str, dict[str, str], str]] = []
        self.copies, self.refuses = 0, False
        self.switched: list[tuple[list[str], dict[str, str]]] = []
        self.refuses_libraries = False
        self.fake = fake
        monkeypatch.setattr(engine.subprocess, "run", self.copy)
        monkeypatch.setattr(cli, "Runner", self.runner)
        monkeypatch.setattr(streams, "run", self.stream)

    def runner(self, *_: Any, pip: bool = False) -> contextlib.AbstractContextManager[str]:
        return contextlib.nullcontext("pip" if pip else "runner")

    def copy(self, command: list[str], stdin: Any = None, **_: Any) -> subprocess.CompletedProcess[bytes]:
        if "sudoo-requirements" in command:
            self.switched.append((command[command.index("sudoo-requirements") + 1 :][:2], dict(self.volume)))
            return subprocess.CompletedProcess(command, int(self.refuses_libraries), b"", b"not installed")
        assert command[len(engine.CLI) :][:4] == ["run", NAME, "--", "sh"]
        self.copies += 1
        self.volume = {}  # emptied first
        with tarfile.open(fileobj=stdin, mode="r|") as archive:
            found = {m.name[2:]: archive.extractfile(m).read().decode() for m in archive if m.isfile()}  # type: ignore[union-attr]
        if self.refuses:
            return subprocess.CompletedProcess(command, 1, b"", b"no space left")
        self.volume = found
        return subprocess.CompletedProcess(command, 0, b"", b"")

    async def stream(self, api: Any, namespace: str, pod: str, container: str, argv: list[str], *_: Any) -> int:
        self.pods.append(pod)
        conf = self.fake.objects.get(("Secret", NS, "odoo-config"), {}).get("stringData", {}).get("odoo.conf", "")
        self.ran.append((argv[0], dict(self.volume), conf))
        return 0


@pytest.fixture
def one_off(fake: FakeApi, instance: str, monkeypatch: pytest.MonkeyPatch) -> Cluster:
    return Cluster(fake, monkeypatch)


def test_odoo_never_runs_once_on_code_the_cluster_does_not_have_yet(one_off: Cluster) -> None:
    code = store.addons_dir(NAME) / "sale_x" / "models.py"
    code.parent.mkdir()
    code.write_text("old")
    assert cli.main(["run", NAME, "--", "odoo", "-u", "sale_x"]) == 0
    code.write_text("new")
    linked = store.addons_dir(NAME) / ".sudoo-products" / "p" / "mod.py"  # git ignores it
    linked.parent.mkdir(parents=True)
    linked.write_text("product")
    store.config_file(NAME).write_text("[options]\naddons_path = /mnt/extra-addons/.sudoo-products/p\n")
    assert cli.main(["run", NAME, "--", "odoo", "-u", "sale_x"]) == 0
    assert [ran[1] for ran in one_off.ran] == [
        {"sale_x/models.py": "old"},
        {"sale_x/models.py": "new", ".sudoo-products/p/mod.py": "product"},
    ]
    assert "addons_path" in one_off.ran[1][2]  # and odoo.conf, which names the folders

    assert cli.main(["run", NAME, "--", "odoo", "shell"]) == 0 and one_off.copies == 2  # nothing changed
    linked.unlink()
    assert cli.main(["run", NAME, "--", "sh", "-c", "true"]) == 0 and one_off.copies == 2  # not Odoo
    assert cli.main(["run", NAME, "--", "odoo", "shell"]) == 0
    assert one_off.ran[-1][1] == {"sale_x/models.py": "new"}


def test_odoo_gets_new_libraries_with_the_new_code(one_off: Cluster) -> None:
    (store.addons_dir(NAME) / "models.py").write_text("new")
    engine.KubernetesEngine().next_libraries(NAME, "abc")
    one_off.refuses_libraries = True
    assert (
        cli.main(["run", NAME, "--", "odoo", "-u", "all"]) == 1 and one_off.ran == []
    )  # Odoo does not run without them
    one_off.refuses_libraries = False
    for _ in range(2):  # switched once
        assert cli.main(["run", NAME, "--", "odoo", "-u", "all"]) == 0
    assert one_off.switched == [(["activate", "abc"], {"models.py": "new"})] * 2


def test_pip_runs_in_a_pod_of_its_own_under_the_policy_of_now(one_off: Cluster, fake: FakeApi) -> None:
    from sudoo.config import live

    def policy() -> dict[str, Any]:
        assert cli.main(["pip", NAME, "--", "sh", "-c", "true"]) == 0
        found: dict[str, Any] = fake.objects[("NetworkPolicy", NS, "pip-to-index")]["spec"]
        assert found["podSelector"] == {"matchLabels": {"sudoo.sh/role": "pip"}} and found["policyTypes"] == ["Egress"]
        return found

    try:
        [rule] = policy()["egress"]
        assert rule["ports"] == [{"protocol": "TCP", "port": 443}]
        live.change({"kubernetes_requirements_internet": False})
        assert policy()["egress"] == []
        live.change({"kubernetes_requirements_addresses": "10.0.0.0/8", "kubernetes_requirements_ports": "8443"})
        [rule] = policy()["egress"]
        assert rule["ports"] == [{"protocol": "TCP", "port": 8443}]  # an index of one's own, but never the pods
        assert rule["to"] == [{"ipBlock": {"cidr": "10.0.0.0/8", "except": ["10.42.0.0/23"]}}]
    finally:
        live.change(dict.fromkeys(live.overrides()))
    assert one_off.pods == ["pip"] * 3 and one_off.copies == 0


def test_pip_reaches_public_addresses_only() -> None:
    import ipaddress

    from sudoo.config import settings

    nodes = [{"spec": {"podCIDR": "9.42.0.0/24"},
              "status": {"addresses": [{"type": "ExternalIP", "address": "8.9.10.11"},
                                       {"type": "Hostname", "address": "server-0"}]}}]  # fmt: skip
    [rule] = manifests.pip_policy(NAME, nodes, settings)["spec"]["egress"]
    blocks = [to["ipBlock"] for to in rule["to"]]

    def reached(address: str) -> bool:
        ip = ipaddress.ip_address(address)
        return any(
            ip in ipaddress.ip_network(b["cidr"]) and not any(ip in ipaddress.ip_network(e) for e in b["except"])
            for b in blocks
        )

    assert all(map(reached, ("151.101.0.223", "8.9.10.12", "2a04:4e42::223")))
    for address in ("10.43.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "127.0.0.1", "224.0.0.1",
                    "9.42.0.7", "8.9.10.11", "fd00::1", "fe80::1", "::1", "2002:a00:1::"):  # fmt: skip
        assert not reached(address), address


def test_the_pip_pod_sees_only_the_folder_of_the_libraries() -> None:
    job = on_cluster.pip_job(NAME, "odoo-pip-1", "odoo:18.0", {}, 900)
    template = job["spec"]["template"]
    assert template["metadata"]["labels"]["sudoo.sh/role"] == "pip" and job["spec"]["activeDeadlineSeconds"] == 900
    [container] = template["spec"]["containers"]
    assert container["volumeMounts"] == [
        {"name": "data", "mountPath": "/var/lib/odoo/.local", "subPath": ".local"},
        {"name": "tmp", "mountPath": "/tmp"},
    ]
    assert [volume["name"] for volume in template["spec"]["volumes"]] == ["data", "tmp"] and "env" not in container
    assert template["spec"]["automountServiceAccountToken"] is False


def test_a_link_to_another_folder_is_part_of_the_code(instance: str) -> None:
    addons = store.addons_dir(NAME)
    for target in ("one", "two"):
        (addons / target).mkdir()
    (addons / "sale_x").symlink_to("one")
    before = engine._addons_fingerprint(addons)
    (addons / "sale_x").unlink()
    (addons / "sale_x").symlink_to("two")
    assert engine._addons_fingerprint(addons) != before


def test_odoo_does_not_run_when_its_code_cannot_be_copied(one_off: Cluster, capsys: pytest.CaptureFixture[str]) -> None:
    code = store.addons_dir(NAME) / "models.py"
    code.write_text("old")
    times = (code.stat().st_atime_ns, code.stat().st_mtime_ns)
    assert cli.main(["run", NAME, "--", "odoo", "-u", "all"]) == 0
    code.write_text("new")
    one_off.refuses = True
    assert cli.main(["run", NAME, "--", "odoo", "-u", "all"]) == 1 and len(one_off.ran) == 1
    assert "no space left" in capsys.readouterr().err

    one_off.refuses = False
    code.write_text("old")  # put back: as the last copy that worked, but the volume was emptied since
    os.utime(code, ns=times)
    assert cli.main(["run", NAME, "--", "odoo", "shell"]) == 0 and one_off.ran[-1][1] == {"models.py": "old"}


def test_applying_copies_the_code_before_a_new_odoo_conf_restarts_odoo(
    one_off: Cluster, fake: FakeApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    (store.addons_dir(NAME) / "models.py").write_text("new")
    seen: list[dict[str, str]] = []
    apply = fake.apply
    monkeypatch.setattr(
        fake, "apply", lambda obj: (seen.append(one_off.volume) if obj["kind"] == "Deployment" else None, apply(obj))[1]
    )
    engines.named("kubernetes").apply(Job(), NAME)  # type: ignore[arg-type]
    assert seen == [{"models.py": "new"}]


def test_exit_codes_of_the_exec_status() -> None:
    assert streams.exit_code({"status": "Success"}) == 0
    failure = {"status": "Failure", "details": {"causes": [{"reason": "ExitCode", "message": "7"}]}}
    assert streams.exit_code(failure) == 7
    assert streams.exit_code({"status": "Failure", "message": "pod not found"}) == 1


# ---------------------------------------------------------------- access, nodes and joining


def test_access_comes_from_a_json_kubeconfig() -> None:
    config = {
        "current-context": "sudoo",
        "contexts": [{"name": "sudoo", "context": {"cluster": "k", "user": "u"}}],
        "clusters": [{"name": "k", "cluster": {"server": "https://127.0.0.1:6443/",
                                                "certificate-authority-data": base64.b64encode(b"CA").decode()}}],
        "users": [{"name": "u", "user": {"token": "secret-token"}}],
    }  # fmt: skip
    found = Access.from_kubeconfig(config)
    assert found.server == "https://127.0.0.1:6443" and found.ca_pem == "CA"
    assert found.headers() == {"Authorization": "Bearer secret-token"}
    with pytest.raises(AccessError):
        Access.from_kubeconfig({**config, "clusters": [{"name": "k", "cluster": {"server": "http://x"}}]})
    with pytest.raises(AccessError):
        Access.from_kubeconfig(config, "other")


def test_nodes_and_the_join_command(fake: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    found = cluster.nodes()
    assert [n["name"] for n in found] == ["server-0", "agent-0"]
    assert found[0]["roles"] == ["control-plane"] and found[0]["ready"] and found[0]["cpu"] == 4
    assert found[0]["memory_bytes"] == 8 * 1024**3 and found[0]["cpu_used"] == 0.5
    assert found[1]["roles"] == ["agent"] and not found[1]["ready"] and found[1]["cpu_used"] is None

    with pytest.raises(cluster.JoinError, match="KUBERNETES_JOIN_URL"):
        cluster.join_command()
    monkeypatch.setattr(cluster, "settings", _Settings(kubernetes_join_url="https://10.0.0.2:6443"))
    joined = cluster.join_command()
    secret = fake.created[-1]
    assert secret["type"] == "bootstrap.kubernetes.io/token" and secret["metadata"]["namespace"] == "kube-system"
    data = {k: base64.b64decode(v).decode() for k, v in secret["data"].items()}
    assert data["auth-extra-groups"] == cluster.TOKEN_GROUP and data["expiration"].endswith("Z")
    import hashlib

    token = f"K10{hashlib.sha256(b'CA PEM' + b'\n').hexdigest()}::{data['token-id']}.{data['token-secret']}"
    assert joined["command"] == (
        "curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION='v1.36.6+k3s1' K3S_URL='https://10.0.0.2:6443' "
        f"K3S_TOKEN='{token}' sh -s - agent"
    )


def test_a_join_token_never_lives_longer_than_a_day(fake: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime, timedelta

    for asked in (60, 1440, 10_000_000):  # a value past the setting's own limit is clamped anyway
        monkeypatch.setattr(
            cluster,
            "settings",
            _Settings(kubernetes_join_url="https://10.0.0.2:6443", kubernetes_join_token_minutes=asked),
        )
        cluster.join_command()
        data = {k: base64.b64decode(v).decode() for k, v in fake.created[-1]["data"].items()}
        expires = datetime.strptime(data["expiration"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        assert expires - datetime.now(UTC) <= timedelta(minutes=1440, seconds=5)
        if asked == 60:
            assert expires - datetime.now(UTC) > timedelta(minutes=59)


class _Settings:
    def __init__(self, **values: Any) -> None:
        self._values = values

    def __getattr__(self, name: str) -> Any:
        return self._values[name] if name in self._values else getattr(settings, name)


# ---------------------------------------------------------------- the gateway and the API


def test_the_gateway_service_takes_an_ip_address_only() -> None:
    edge = gateway_service.Edge("127.0.0.1", True, None)
    values = {key: getattr(settings, key) for key in gateway_service.ROUTED_SETTINGS}
    entry = {"gateway_port": 8555, "odoo_port": 28555, "switched_off": False, "odoo_host": "10.43.0.17"}
    good = json.loads(gateway_service.routes_document("service", edge, values, {NAME: entry}))
    assert gateway_service.parse_routes(good).instances[NAME][1] == gateway.Route(28555, False, None, "10.43.0.17")
    for bad in ("db.example.com", "10.43.0.17; rm", ""):
        with pytest.raises(ValueError):
            gateway_service.parse_routes({**good, "instances": {NAME: {**entry, "odoo_host": bad}}})


def test_the_api_while_the_beta_is_off(app: Any, admin: Client) -> None:
    client, headers = admin
    found = client.get("/api/v1/kubernetes").get_json()["data"]
    assert found["enabled"] is False and found["engines"] == ["docker"] and found["nodes"] == []
    assert client.post("/api/v1/kubernetes/join-command", json={}, headers=headers).status_code == 409
    plan = client.get("/api/v1/instance-plan?version=18.0&edition=community").get_json()["data"]
    assert plan["engines"] == ["docker"]
    refused = client.post(
        "/api/v1/instances", json={"version": "18.0", "edition": "community", "engine": "kubernetes"}, headers=headers
    )
    assert refused.status_code == 400 and "engine" in refused.get_json()["detail"]


def test_an_api_error_carries_its_status() -> None:
    error = ApiError("forbidden", 403, "Forbidden")
    assert error.status == 403 and error.reason == "Forbidden"


# ---------------------------------------------------------------- moving between engines


class FakeEngine:
    def __init__(self, kind: str, calls: list[str], fail_up: bool = False) -> None:
        self.kind, self.calls, self.fail_up = kind, calls, fail_up

    def __getattr__(self, method: str) -> Any:
        def record(*args: Any, **kwargs: Any) -> None:
            self.calls.append(f"{self.kind}.{method}")
            if method == "up" and self.fail_up:
                from sudoo.core.jobs import JobError

                raise JobError("does not start")

        return record


class StepsJob(Job):
    def expect(self, steps: int) -> None:
        pass

    def note(self, text: str, level: str = "info") -> None:
        self.lines.append(f"note: {text}")


@pytest.mark.parametrize("fails", [False, True])
def test_change_engine_moves_with_a_backup_and_puts_it_back_when_it_fails(
    instance: str, monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    from sudoo.core.jobs import JobError
    from sudoo.instances import backups, operations

    calls: list[str] = []
    store.update_env(instance, ENGINE="docker")
    monkeypatch.setattr(engines, "offered", lambda: ["docker", "kubernetes"])
    fakes = {"docker": FakeEngine("docker", calls), "kubernetes": FakeEngine("kubernetes", calls, fail_up=fails)}
    monkeypatch.setattr(engines, "named", lambda kind: fakes[kind])
    saved = store.folder(instance) / f"{NAME}__{NAME}__x__manual.zip"
    monkeypatch.setattr(
        backups, "create", lambda job, name, kind, comment="": calls.append(f"backup {kind}") or [saved]
    )
    monkeypatch.setattr(backups, "all_backups", lambda: [{"file": saved.name, "db": NAME}])
    monkeypatch.setattr(backups, "restore", lambda job, name, b, db: calls.append(f"restore {db}"))
    monkeypatch.setattr(operations, "_finish_restore", lambda job, name, strict=False: calls.append("start odoo"))
    monkeypatch.setattr(operations.mail_catcher, "detach", lambda name: True)
    monkeypatch.setattr(operations.integrity, "forget", lambda name: calls.append("forget docker record"))
    monkeypatch.setattr(operations.python_requirements, "apply", lambda job, name: calls.append("libraries"))
    moving = ["kubernetes.check_access", "docker.stop", "backup manual", "docker.stop", "docker.remove",
              "forget docker record", "kubernetes.prepare_images", "kubernetes.apply", "kubernetes.up"]  # fmt: skip
    job = StepsJob()
    if fails:
        with pytest.raises(JobError, match="runs on docker again"):
            operations.change_engine(job, instance, "kubernetes")  # type: ignore[arg-type]
        assert store.read_env(instance)["ENGINE"] == "docker"
        assert calls == [*moving, "kubernetes.stop", "kubernetes.remove", "docker.prepare_images", "docker.apply",
                         "docker.up", f"restore {NAME}", "libraries", "start odoo"]  # fmt: skip
    else:
        operations.change_engine(job, instance, "kubernetes")  # type: ignore[arg-type]
        assert store.read_env(instance)["ENGINE"] == "kubernetes"
        assert calls == [*moving, f"restore {NAME}", "libraries", "start odoo"]
    with pytest.raises(JobError, match="already"):
        operations.change_engine(job, instance, store.read_env(instance)["ENGINE"])  # type: ignore[arg-type]


@pytest.fixture
def moving(instance: str, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """`instance` on a Docker engine that only records its calls; the Kubernetes engine is the real one."""
    from sudoo.instances import backups, operations

    calls: list[str] = []
    operations.STATE.remove(instance)
    store.update_env(instance, ENGINE="docker")
    monkeypatch.setattr(engines, "offered", lambda: ["docker", "kubernetes"])
    named, docker = engines.named, FakeEngine("docker", calls)
    monkeypatch.setattr(engines, "named", lambda kind: docker if kind == "docker" else named(kind))
    saved = store.folder(instance) / f"{NAME}__{NAME}__x__manual.zip"
    monkeypatch.setattr(backups, "create", lambda job, name, kind, comment="": calls.append("backup") or [saved])
    monkeypatch.setattr(backups, "all_backups", lambda: [{"file": saved.name, "db": NAME}])
    monkeypatch.setattr(backups, "restore", lambda job, name, b, db: calls.append("restore"))
    monkeypatch.setattr(operations, "_finish_restore", lambda job, name, strict=False: calls.append("start odoo"))
    monkeypatch.setattr(operations, "_start_odoo", lambda job, name: calls.append("start odoo"))
    monkeypatch.setattr(operations.mail_catcher, "detach", lambda name: True)
    monkeypatch.setattr(operations.python_requirements, "apply", lambda job, name: calls.append("libraries"))
    return calls


def no_access() -> Any:
    raise AccessError("No kubeconfig here.")


def test_a_move_to_a_cluster_the_panel_cannot_reach_touches_nothing(
    moving: list[str], instance: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.core.jobs import JobError
    from sudoo.instances import operations

    monkeypatch.setattr(engine, "api", no_access)
    with pytest.raises(JobError, match="No kubeconfig here"):
        operations.change_engine(StepsJob(), instance, "kubernetes")  # type: ignore[arg-type]
    assert moving == [] and not operations.STATE.get(instance).get("switched_off")


def test_a_move_that_would_lose_libraries_touches_nothing(
    moving: list[str], instance: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.core.jobs import JobError
    from sudoo.instances import operations

    def refuse(name: str, kind: str) -> None:
        raise JobError("libraries would be missing: hijridate")

    monkeypatch.setattr(engine.KubernetesEngine, "check_access", lambda self: None)
    monkeypatch.setattr(operations.python_requirements, "refuse_move", refuse)
    with pytest.raises(JobError, match="hijridate"):
        operations.change_engine(StepsJob(), instance, "kubernetes")  # type: ignore[arg-type]
    assert moving == [] and not operations.STATE.get(instance).get("switched_off")


def test_a_move_whose_access_is_lost_on_the_way_is_put_back(
    moving: list[str], instance: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.core.jobs import JobError
    from sudoo.instances import operations

    monkeypatch.setattr(engine.KubernetesEngine, "check_access", lambda self: None)
    monkeypatch.setattr(engine, "api", no_access)
    with pytest.raises(JobError, match="runs on docker again"):
        operations.change_engine(StepsJob(), instance, "kubernetes")  # type: ignore[arg-type]
    assert store.read_env(instance)["ENGINE"] == "docker"
    assert moving[-5:] == ["docker.apply", "docker.up", "restore", "libraries", "start odoo"]


def test_odoo_starts_again_when_the_backup_before_a_move_fails(
    moving: list[str], instance: str, fake: FakeApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sudoo.core.jobs import JobError
    from sudoo.instances import backups, operations

    def full(*args: Any, **kwargs: Any) -> Any:
        raise JobError("the disk is full")

    monkeypatch.setattr(backups, "create", full)
    with pytest.raises(JobError, match="the disk is full"):
        operations.change_engine(StepsJob(), instance, "kubernetes")  # type: ignore[arg-type]
    assert moving == ["docker.stop", "start odoo"]


@pytest.mark.parametrize("starts", [True, False])
def test_an_instance_that_cannot_be_stopped_for_a_move_goes_on_where_it_was(
    moving: list[str], instance: str, fake: FakeApi, monkeypatch: pytest.MonkeyPatch, starts: bool
) -> None:
    from sudoo.core.jobs import JobError
    from sudoo.instances import operations

    def stuck(*args: Any, **kwargs: Any) -> None:
        raise JobError("the container does not stop")

    def start(job: Any, name: str) -> None:
        moving.append("start odoo")
        if not starts:
            raise JobError("nor does it start")

    monkeypatch.setattr(engines.named("docker"), "stop", stuck, raising=False)
    monkeypatch.setattr(operations, "_start_odoo", start)
    with pytest.raises(JobError, match="the container does not stop"):
        operations.change_engine(StepsJob(), instance, "kubernetes")  # type: ignore[arg-type]
    assert moving == ["start odoo"] and store.read_env(instance)["ENGINE"] == "docker"
    assert not operations.STATE.get(instance)["switched_off"]


class Unanswered:
    """A move after which Odoo starts and lets visitors in, but does not answer in time."""

    def __init__(self, instance: str, calls: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
        from sudoo.core.jobs import JobError
        from sudoo.instances import backups, operations

        self.calls, self.job, self.kept_fails = calls, StepsJob(), False
        kube = FakeEngine("kubernetes", calls)
        docker = engines.named("docker")
        monkeypatch.setattr(engines, "named", lambda kind: docker if kind == "docker" else kube)

        def finish(job: Any, name: str, strict: bool = False) -> None:
            on = store.read_env(name)["ENGINE"]
            calls.append(f"start on {on}")
            operations.STATE.update(name, switched_off=False)
            if on == "kubernetes" and strict:
                raise JobError("Odoo did not answer after it was started")

        def create(job: Any, name: str, kind: str, comment: str = "") -> list[Any]:
            on = store.read_env(name)["ENGINE"]
            calls.append(f"backup on {on}")
            if on == "kubernetes":
                assert operations.STATE.get(name)["switched_off"], "visitors still write"
                if self.kept_fails:
                    raise JobError("the disk is full")
            return [store.folder(name) / f"{on}.zip"]

        monkeypatch.setattr(operations, "_finish_restore", finish)
        monkeypatch.setattr(backups, "create", create)
        monkeypatch.setattr(
            backups, "all_backups", lambda: [{"file": f"{on}.zip", "db": NAME} for on in ("docker", "kubernetes")]
        )
        monkeypatch.setattr(backups, "restore", lambda job, name, b, db: calls.append(f"restore {b['file']}"))


@pytest.fixture
def unanswered(moving: list[str], instance: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Unanswered]:
    from sudoo.config import live

    yield Unanswered(instance, moving, monkeypatch)
    live.change({"engine_move_no_answer": None})


def test_a_move_after_which_odoo_does_not_answer_is_kept_by_default(unanswered: Unanswered, instance: str) -> None:
    from sudoo.instances import operations

    operations.change_engine(unanswered.job, instance, "kubernetes")  # type: ignore[arg-type]
    assert store.read_env(instance)["ENGINE"] == "kubernetes" and unanswered.calls[-1] == "start on kubernetes"


def test_a_move_after_which_odoo_does_not_answer_can_be_undone(unanswered: Unanswered, instance: str) -> None:
    from sudoo.config import live
    from sudoo.core.jobs import JobError
    from sudoo.instances import operations

    live.change({"engine_move_no_answer": "undo"})
    with pytest.raises(JobError, match="runs on docker again"):
        operations.change_engine(unanswered.job, instance, "kubernetes")  # type: ignore[arg-type]
    after = unanswered.calls[unanswered.calls.index("start on kubernetes") + 1 :]
    assert after[:4] == ["kubernetes.stop", "backup on kubernetes", "kubernetes.stop", "kubernetes.remove"]
    assert after[-3:] == ["restore docker.zip", "libraries", "start on docker"]  # never what arrived there
    assert store.read_env(instance)["ENGINE"] == "docker"
    assert any(line.startswith("note: ") and "kubernetes.zip" in line for line in unanswered.job.lines)


def test_what_visitors_wrote_is_never_removed_without_a_backup(unanswered: Unanswered, instance: str) -> None:
    from sudoo.config import live
    from sudoo.core.jobs import JobError
    from sudoo.instances import operations

    live.change({"engine_move_no_answer": "undo"})
    unanswered.kept_fails = True
    with pytest.raises(JobError, match="stays on kubernetes.*the disk is full"):
        operations.change_engine(unanswered.job, instance, "kubernetes")  # type: ignore[arg-type]
    assert "kubernetes.remove" not in unanswered.calls and unanswered.calls[-1] == "start odoo"
    assert store.read_env(instance)["ENGINE"] == "kubernetes"
    assert not operations.STATE.get(instance)["switched_off"]


def test_leaving_docker_forgets_the_libraries_of_the_volume_that_goes(moving: list[str], instance: str) -> None:
    from sudoo.instances import operations

    operations.STATE.update(instance, python_site="sha256:x", python_requirements={"key": "k"})
    operations._leave_engine(StepsJob(), instance, "docker")  # type: ignore[arg-type]
    state = operations.STATE.get(instance)
    assert not state.get("python_site") and not state.get("python_requirements")


# ---------------------------------------------------------------- the topology shared with Sudoo.sh


def test_the_topology_contributor_describes_nodes_and_instances(fake: FakeApi, instance: str) -> None:
    from sudoo.engines.kubernetes.topology import KubernetesTopology
    from sudoo.topology import engines as topology
    from sudoo.topology.contract import Replicas

    engines.named("kubernetes")
    assert isinstance(topology._CONTRIBUTORS.get("kubernetes"), KubernetesTopology)
    contributor = KubernetesTopology()
    nodes = contributor.nodes()
    assert [(n.name, n.role, n.online, n.cores) for n in nodes] == [("server-0", "control-plane", True, 4),
                                                                    ("agent-0", "worker", False, 2)]  # fmt: skip
    assert nodes[0].cpu_percent == 12.5 and nodes[0].memory_used_bytes == 2 * 1024**3
    kube = engines.named("kubernetes")
    kube.apply(Job(), instance)  # type: ignore[arg-type]
    kube.up(Job(), instance)  # type: ignore[arg-type]
    fake.objects[("Deployment", NS, "odoo")]["status"] = {"readyReplicas": 1}
    fake.objects[("Deployment", NS, "odoo")]["spec"]["template"]["spec"]["nodeName"] = "agent-0"
    facts = contributor.instance(instance, store.read_env(instance))
    assert facts is not None and facts.group == NS and facts.group_kind == "namespace" and facts.node == "agent-0"
    assert facts.replicas == {"odoo": Replicas(1, 1), "postgres": Replicas(0, 1)}
