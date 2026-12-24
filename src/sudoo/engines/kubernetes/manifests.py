"""The Kubernetes objects of one instance, as plain dicts (applied by engine.py with server-side apply).

Everything lives in the instance's namespace, sudoo-<name> (docs/KUBERNETES_ENGINE.md, section 4):

    Namespace (Pod Security restricted)   RoleBinding sudoo-panel   ResourceQuota + LimitRange sudoo
    NetworkPolicies: default deny, DNS; pip-to-index (made when Python libraries are installed: pip_policy)

These are the same for every instance. The workloads, secrets, volumes and the paths between them come from what the
instance runs (layout.py), made with the helpers here: pods never get a ServiceAccount token and run as their image's
own non-root user with every capability dropped.
"""

from __future__ import annotations

import hashlib
import ipaddress
import socket
from collections.abc import Mapping
from typing import Any

MANAGED = {"app.kubernetes.io/managed-by": "sudoo"}
PREFIX = "sudoo-"
SYSTEM_NAMESPACE = "sudoo-system"
PANEL_SERVICE_ACCOUNT = "sudoo-panel"
INSTANCE_ROLE = "sudoo-instance"  # the ClusterRole the panel binds in each of its namespaces (installer)

RUNNER_SECONDS = 6 * 3600  # longest a runner Job lives (a large restore or module installation)


def namespace_of(name: str) -> str:
    return f"{PREFIX}{name}"


def labels(name: str, role: str | None = None, component: str | None = None) -> dict[str, str]:
    found = {**MANAGED, "sudoo.sh/instance": name}
    if role:
        found["sudoo.sh/role"] = role
    if component:
        found["sudoo.sh/component"] = component
    return found


def meta(kind: str, name: str, namespace: str, instance: str, **extra: Any) -> dict[str, Any]:
    from .api import API_VERSIONS

    return {
        "apiVersion": API_VERSIONS.get(kind, "v1"),
        "kind": kind,
        "metadata": {"name": name, "namespace": namespace, "labels": labels(instance), **extra},
    }


def restricted_container() -> dict[str, Any]:
    return {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}, "runAsNonRoot": True}


def pod_security(uid: int, gid: int) -> dict[str, Any]:
    return {
        "runAsNonRoot": True,
        "runAsUser": uid,
        "runAsGroup": gid,
        "fsGroup": gid,
        "fsGroupChangePolicy": "OnRootMismatch",
        "seccompProfile": {"type": "RuntimeDefault"},
    }


def _memory(value: Any) -> str | None:
    from sudoo.instances.resources import memory_bytes

    found = memory_bytes(str(value or "0"))
    return f"{found}" if found else None


def container_resources(service: str, limits: Mapping[str, Any], requested: str) -> dict[str, Any]:
    """Requests and limits of a service's container, from the instance's resource limits
    (instances/resources.py, the same as with Docker): a limit only when one is set (else the LimitRange's)."""
    found: dict[str, dict[str, str]] = {"requests": {"cpu": "50m", "memory": requested}}
    memory = _memory(limits.get(f"{service}_memory_limit"))
    cpus = float(limits.get(f"{service}_cpu_limit") or 0)
    if memory or cpus:
        found["limits"] = {}
        if memory:
            found["limits"]["memory"] = memory
            from sudoo.instances.resources import memory_bytes

            if memory_bytes(requested.removesuffix("i")) > int(memory):  # "256Mi" in Docker units: "256M"
                found["requests"]["memory"] = memory
        if cpus:
            found["limits"]["cpu"] = f"{int(cpus * 1000)}m"
    return found


# ---------------------------------------------------------------- the namespace and its rules


def namespace(name: str, env: Mapping[str, str]) -> dict[str, Any]:
    return {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {
            "name": namespace_of(name),
            "labels": {
                **labels(name),
                "sudoo.sh/stage": env.get("STAGE", "") or "development",
                "sudoo.sh/project": env.get("PROJECT", "") or "",
                "pod-security.kubernetes.io/enforce": "restricted",
                "pod-security.kubernetes.io/enforce-version": "latest",
                "pod-security.kubernetes.io/warn": "restricted",
                "pod-security.kubernetes.io/audit": "restricted",
            },
        },
    }


def role_binding(name: str) -> dict[str, Any]:
    found = meta("RoleBinding", PANEL_SERVICE_ACCOUNT, namespace_of(name), name)
    found["roleRef"] = {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": INSTANCE_ROLE}
    found["subjects"] = [{"kind": "ServiceAccount", "name": PANEL_SERVICE_ACCOUNT, "namespace": SYSTEM_NAMESPACE}]
    return found


def quota(name: str, settings: Any, storage_gb: float, claims: int, services: int) -> list[dict[str, Any]]:
    """The most the namespace may hold: the volumes and services the instance has and the sizes in the settings."""
    ns = namespace_of(name)
    resource_quota = meta("ResourceQuota", "sudoo", ns, name)
    resource_quota["spec"] = {
        "hard": {
            "limits.cpu": str(settings.kubernetes_quota_cpu),
            "limits.memory": f"{int(settings.kubernetes_quota_memory_mb)}Mi",
            "requests.storage": f"{int(storage_gb)}Gi",
            "persistentvolumeclaims": str(claims),
            "pods": str(settings.kubernetes_quota_pods),
            "services": str(services),
            "services.nodeports": "0",
            "services.loadbalancers": "0",
        }
    }
    limit_range = meta("LimitRange", "sudoo", ns, name)
    limit_range["spec"] = {
        "limits": [
            {
                "type": "Container",
                "default": {"cpu": f"{int(settings.kubernetes_container_cpu * 1000)}m",
                            "memory": f"{int(settings.kubernetes_container_memory_mb)}Mi"},
                "defaultRequest": {"cpu": "50m", "memory": "128Mi"},
            }  # fmt: skip
        ]
    }
    return [resource_quota, limit_range]


def node_blocks(nodes: list[dict[str, Any]]) -> list[str]:
    """The addresses traffic from a node's own network stack has when it reaches a pod on another node (flannel's
    network address of that node's pod range, x.x.N.0, and its bridge, x.x.N.1): the gateway's path into a pod.
    Pods never get either address."""
    found: list[str] = []
    for node in nodes:
        cidrs = (node.get("spec") or {}).get("podCIDRs") or [(node.get("spec") or {}).get("podCIDR")]
        for cidr in cidrs:
            if not cidr:
                continue
            try:
                network = ipaddress.ip_network(cidr, strict=False)
            except ValueError:
                continue
            bits = 32 if network.version == 4 else 128
            for host in (network.network_address, network.network_address + 1):
                found.append(f"{host}/{bits}")
    return sorted(set(found))


def mail_blocks(host: str, resolve: Any = None) -> list[str]:
    """The addresses of the panel's outgoing mail server (SMTP_HOST), as /32 and /128 blocks: a network policy
    cannot name a host, so the name is looked up here, each time the instance is applied. A name that moves to
    another address is followed the next time. Loopback, link-local (cloud metadata), unspecified and multicast
    addresses are never allowed. Empty: no host, no address, or a name that does not resolve."""
    host = host.strip().strip("[]")
    if not host:
        return []
    try:
        found = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            infos = (resolve or socket.getaddrinfo)(host, None, type=socket.SOCK_STREAM)
        except OSError:
            return []
        found = []
        for info in infos:
            try:
                found.append(ipaddress.ip_address(info[4][0]))
            except ValueError:
                continue
    blocks = {
        f"{address}/{address.max_prefixlen}"
        for address in found
        if not (address.is_loopback or address.is_link_local or address.is_unspecified or address.is_multicast)
    }
    return sorted(blocks)


def network_policy(
    name: str, policy_name: str, selector: Mapping[str, str], types: list[str], **rules: Any
) -> dict[str, Any]:
    found = meta("NetworkPolicy", policy_name, namespace_of(name), name)
    found["spec"] = {"podSelector": {"matchLabels": dict(selector)}, "policyTypes": types, **rules}
    return found


def base_policies(name: str) -> list[dict[str, Any]]:
    """What every instance starts from: nothing in or out in either direction, except DNS for every pod."""
    dns = {
        "to": [
            {
                "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
                "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
            }
        ],
        "ports": [{"protocol": "UDP", "port": 53}, {"protocol": "TCP", "port": 53}],
    }
    return [
        network_policy(name, "default-deny", {}, ["Ingress", "Egress"]),
        network_policy(name, "dns", {}, ["Egress"], egress=[dns]),
    ]


# Never reached by pip: this network, loopback, private, link-local (cloud metadata), shared, test, multicast, reserved
_NOT_PUBLIC = tuple(
    ipaddress.ip_network(block)
    for block in (
        "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24",
        "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/4",
        "240.0.0.0/4", "2001:0:0::/32", "2001:db8::/32", "2002::/16",
    )
)  # fmt: skip
_PUBLIC = ("0.0.0.0/0", "2000::/3")  # IPv6: only what is given out as public


def _block(cidr: str, closed: list[Any]) -> dict[str, Any] | None:
    """An ipBlock for `cidr` without the networks `closed`; None when it lies in one of them."""
    network = ipaddress.ip_network(cidr, strict=False)
    same = [other for other in closed if other.version == network.version]
    if any(network.subnet_of(other) for other in same):
        return None
    inside = ipaddress.collapse_addresses(other for other in same if other.subnet_of(network))
    excepted = [str(other) for other in inside]
    return {"ipBlock": {"cidr": str(network), **({"except": excepted} if excepted else {})}}


def pip_policy(name: str, nodes: list[dict[str, Any]], settings: Any) -> dict[str, Any]:
    """Where the pod that installs Python libraries may connect (pip_job; it matches no other policy but DNS): public
    addresses (KUBERNETES_REQUIREMENTS_INTERNET) and the ranges in KUBERNETES_REQUIREMENTS_ADDRESSES, on
    KUBERNETES_REQUIREMENTS_PORTS. Never the cluster's pods, and its nodes only when they are in such a range."""
    pods, hosts = [], []
    for node in nodes:
        spec = node.get("spec") or {}
        pods += [ipaddress.ip_network(c, strict=False) for c in spec.get("podCIDRs") or [spec.get("podCIDR")] if c]
        for address in (node.get("status") or {}).get("addresses") or []:
            if address.get("type") in ("InternalIP", "ExternalIP"):
                hosts.append(ipaddress.ip_network(address["address"]))
    blocks = []
    if settings.kubernetes_requirements_internet:
        blocks += [_block(cidr, [*_NOT_PUBLIC, *pods, *hosts]) for cidr in _PUBLIC]
    blocks += [_block(cidr, pods) for cidr in settings.kubernetes_requirements_addresses.split(",") if cidr]
    to = [block for block in blocks if block]
    ports = [{"protocol": "TCP", "port": int(port)} for port in settings.kubernetes_requirements_ports.split(",")]
    policy = meta("NetworkPolicy", "pip-to-index", namespace_of(name), name)
    policy["spec"] = {
        "podSelector": {"matchLabels": {"sudoo.sh/role": "pip"}},
        "policyTypes": ["Egress"],
        "egress": [{"to": to, "ports": ports}] if to else [],
    }
    return policy


def config_hash(conf_text: str) -> str:
    return hashlib.sha256(conf_text.encode()).hexdigest()[:16]


def volume_claim(name: str, claim: str, size_gb: float, settings: Any) -> dict[str, Any]:
    found = meta("PersistentVolumeClaim", claim, namespace_of(name), name)
    found["spec"] = {
        "accessModes": ["ReadWriteOnce"],
        "resources": {"requests": {"storage": f"{int(size_gb)}Gi"}},
        **({"storageClassName": settings.kubernetes_storage_class} if settings.kubernetes_storage_class else {}),
    }
    return found


def mail_egress(env: Mapping[str, str], settings: Any, resolve: Any = None) -> tuple[list[str], int] | None:
    """The outgoing mail server the instance may reach, or None. Only with
    KUBERNETES_MAIL_EGRESS on for the instance's stage ("production": production only; "all": every stage; Docker's
    staging and development e-mail goes to the mail catcher, which the Kubernetes engine does not have yet) and a
    mail server in the panel's settings (SMTP_HOST and SMTP_PORT), whatever SMTP_SECURITY is."""
    mode = settings.kubernetes_mail_egress
    if mode == "off" or not settings.smtp_host:
        return None
    if mode == "production" and (env.get("STAGE") or "development") != "production":
        return None
    blocks = mail_blocks(settings.smtp_host, resolve)
    return (blocks, int(settings.smtp_port)) if blocks else None
