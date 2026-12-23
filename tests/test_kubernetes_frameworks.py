"""The Kubernetes engine knows no application (engines/kubernetes/layout.py): what runs in a namespace, and which
services its commands accept, come from the instance's framework."""

from __future__ import annotations

import shutil
from collections.abc import Iterator, Mapping
from typing import Any

import pytest
from tests.sample_framework import SampleFramework, sample
from tests.test_kubernetes_engine import FakeApi, Job

from sudoo import engines, frameworks
from sudoo.core.jobs import JobError
from sudoo.engines.kubernetes import cli, engine, manifests
from sudoo.engines.kubernetes.layout import ClusterLayout, Workload
from sudoo.instances import python_requirements, store

NAME = "webonk"


class Layout(ClusterLayout):
    workloads = {"web": Workload("Deployment", "web", "the sample", "web")}
    host_key = "SAMPLE_HOST"

    def refusal(self, env: Mapping[str, str]) -> str | None:
        return "too old" if env["SAMPLE_VERSION"] == "0" else None

    def objects(
        self, name: str, env: Mapping[str, str], settings: Any, replicas: Mapping[str, int], nodes: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        ns = manifests.namespace_of(name)
        web = manifests.meta("Deployment", "web", ns, name)
        web["spec"] = {
            "replicas": replicas["web"],
            "template": {"metadata": {"labels": manifests.labels(name, "web", "server")}, "spec": {"containers": []}},
        }
        service = manifests.meta("Service", "web", ns, name)
        service["spec"] = {}
        return [manifests.namespace(name, env), manifests.role_binding(name), web, service]

    def runner(self, name: str, job_name: str, settings: Any) -> dict[str, Any]:
        return manifests.meta("Job", job_name, manifests.namespace_of(name), name)


@pytest.fixture
def cluster(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeApi]:
    fake = FakeApi()
    monkeypatch.setattr(engine, "api", lambda: fake)
    monkeypatch.setattr(engine, "wait", lambda what, check, timeout, every=1.0: None if check() else pytest.fail(what))
    monkeypatch.setitem(frameworks._REGISTRY._made, "sample", sample())
    store.folder(NAME).mkdir(parents=True)
    store.write_env(
        NAME, {"FRAMEWORK": "sample", "ENGINE": "kubernetes", "SAMPLE_VERSION": "1.0", "GATEWAY_PORT": 8900}
    )
    yield fake
    shutil.rmtree(store.folder(NAME), ignore_errors=True)


def test_a_framework_without_a_layout_is_refused(cluster: FakeApi) -> None:
    with pytest.raises(JobError, match="Sample cannot run on the Kubernetes engine"):
        engines.named("kubernetes").apply(Job(), NAME)  # type: ignore[arg-type]
    assert cluster.objects == {} and engines.named("kubernetes").observe([NAME]) == {}


def test_another_framework_s_instance_lives_on_the_cluster(cluster: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SampleFramework, "cluster_layout", lambda self: Layout())
    kube, ns = engines.named("kubernetes"), manifests.namespace_of(NAME)
    kube.apply(Job(), NAME)  # type: ignore[arg-type]
    env = store.read_env(NAME)
    assert env["SAMPLE_HOST"] == kube.host(env, "web") and "ODOO_HOST" not in env
    kube.up(Job(), NAME)  # type: ignore[arg-type]
    assert cluster.objects[("Deployment", ns, "web")]["spec"]["replicas"] == 1
    assert kube.run_cmd(NAME, "web", "true")[len(engine.CLI) :] == ["run", NAME, "--", "true"]
    with pytest.raises(JobError, match="service odoo"):
        kube.logs_cmd(NAME, "odoo", 5)
    with pytest.raises(JobError, match="no service db"):
        kube.stop(Job(), NAME, "db")  # type: ignore[arg-type]
    assert cli.main(["exec", NAME, "odoo", "--", "true"]) == 2
    kube.stop(Job(), NAME)  # type: ignore[arg-type]
    assert cluster.objects[("Deployment", ns, "web")]["spec"]["replicas"] == 0


def test_a_layout_says_what_it_cannot_run(cluster: FakeApi, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(SampleFramework, "cluster_layout", lambda self: Layout())
    store.update_env(NAME, SAMPLE_VERSION="0")
    with pytest.raises(JobError, match="too old"):
        engines.named("kubernetes").apply(Job(), NAME)  # type: ignore[arg-type]
    assert cluster.objects == {}


def test_an_application_without_python_libraries_of_its_own_never_gets_pip(
    cluster: FakeApi, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(SampleFramework, "cluster_layout", lambda self: Layout())
    assert not any(frameworks.named(name).supports("python_requirements") for name in ("sample", "frappe"))
    store.addons_dir(NAME).mkdir()
    (store.addons_dir(NAME) / "requirements.txt").write_text("inflection==0.5.1\n")
    job = Job()
    for kind in ("kubernetes", "docker"):
        store.update_env(NAME, ENGINE=kind)
        assert not python_requirements.enabled(NAME) and not python_requirements.wanted(NAME)
        assert python_requirements.apply(job, NAME) is None  # type: ignore[arg-type]
        python_requirements.ensure_site(job, NAME)  # type: ignore[arg-type]
        python_requirements.refuse_move(NAME, "kubernetes")
    store.update_env(NAME, ENGINE="kubernetes")
    assert cli.main(["pip", NAME, "--", "sh", "-c", "true"]) == 1
    assert "no Python libraries" in capsys.readouterr().err and cluster.objects == {} and cluster.created == []
