"""Hardened instances: the compose file the panel renders, what it refuses, and how changes made outside the panel
are found and undone. Docker is never run: image lookups are replaced, and containers are given as `docker inspect`
documents built from the rendering."""

from __future__ import annotations

import copy
import json
import shutil
import time
from collections.abc import Iterator
from typing import Any

import pytest

from sudoo.config import Settings, live
from sudoo.core import jobs
from sudoo.core.state import STATE
from sudoo.instances import integrity, odoo, operations, store

NAME = "hard"
_REAL_CONNECTOR_NAME = integrity._connector_name  # the fixture replaces it
IMAGE_IDS = {"odoo": "sha256:" + "a" * 64, "db": "sha256:" + "b" * 64}
REFS = {"ODOO_IMAGE_REF": "odoo:18.0@sha256:" + "1" * 64, "DB_IMAGE_REF": "postgres:16@sha256:" + "2" * 64}
IMAGE_ENV = {"odoo": ["PATH=/usr/bin", "ODOO_RC=/etc/odoo/odoo.conf"], "db": ["PATH=/usr/bin", "PGDATA=/x"]}


@pytest.fixture(autouse=True)
def instance(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    folder = store.folder(NAME)
    (folder / "config").mkdir(parents=True)
    (folder / "addons").mkdir()
    store.write_env(
        NAME,
        {"ODOO_VERSION": "18.0", "EDITION": "community", "ODOO_PORT": 28100, "GATEWAY_PORT": 8100,
         "DB_NAME": "hard", "DB_PASSWORD": "s3cret$pw", "AUTO_PAUSE": "false", "DELETE_AFTER_DAYS": 0,
         "CREATED_AT": int(time.time()), "GIT_BRANCH": "main", "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false"},
    )  # fmt: skip
    odoo.write_config(NAME, "hard", "s3cret$pw", "master")
    monkeypatch.setattr(integrity, "pin_images", lambda job, name, pull: store.update_env(name, **REFS) or REFS)
    monkeypatch.setattr(integrity, "odoo_user", lambda reference: "100:101")
    monkeypatch.setattr(integrity, "isolated_networks", lambda: True)
    monkeypatch.setattr(
        integrity, "_image", lambda ref: {"Id": IMAGE_IDS["odoo" if "odoo" in ref else "db"], "RepoDigests": []}
    )
    monkeypatch.setattr(
        integrity,
        "image_details",
        lambda image_id: {
            "user": "odoo" if image_id == IMAGE_IDS["odoo"] else "",
            "env": IMAGE_ENV["odoo" if image_id == IMAGE_IDS["odoo"] else "db"],
            "volumes": ["/var/lib/odoo", "/mnt/extra-addons"] if image_id == IMAGE_IDS["odoo"] else [],
        },
    )
    monkeypatch.setattr(integrity, "_connector_name", lambda name: None)
    yield
    shutil.rmtree(folder, ignore_errors=True)
    integrity.forget(NAME)
    STATE.remove(NAME)
    live.change(dict.fromkeys(live.overrides()))


def _apply() -> dict[str, Any]:
    integrity.apply(jobs.Job(NAME, "test", "test", "system"), NAME)
    found = integrity.record(NAME)
    assert found is not None
    return found


def _inspect(service: str, spec: dict[str, Any]) -> dict[str, Any]:
    """The `docker inspect` document of a container Compose made from service `service` of `spec`."""
    want = spec["services"][service]
    mounts = []
    for volume in want["volumes"]:
        source, destination, *mode = volume.split(":")
        if source.startswith("/"):
            mounts.append({"Type": "bind", "Source": source, "Destination": destination, "RW": not mode})
        else:
            mounts.append({"Type": "volume", "Name": f"odoo-{NAME}_{source}", "Destination": destination, "RW": True})
    ports: dict[str, Any] = {}
    for port in want.get("ports", []):
        address, host_port, inside = port.split(":")
        ports[f"{inside}/tcp"] = [{"HostIp": address, "HostPort": host_port}]
    return {
        "Name": "/" + store.container(NAME, service),
        "Image": IMAGE_IDS[service],
        "Config": {
            "Image": want["image"],
            "User": "odoo" if service == "odoo" else "",
            "Labels": {**want["labels"], "com.docker.compose.project": f"odoo-{NAME}"},
            "Env": IMAGE_ENV[service] + [f"{k}={v}" for k, v in want["environment"].items()],
        },
        "HostConfig": {
            "Privileged": False,
            "CapDrop": ["ALL"],
            "CapAdd": [f"CAP_{cap}" for cap in want.get("cap_add", [])] or None,
            "ReadonlyRootfs": True,
            "SecurityOpt": ["no-new-privileges:true"],
            "PidsLimit": want["pids_limit"],
            "Memory": integrity._memory(want.get("mem_limit")),
            "NanoCpus": int(want.get("cpus", 0) * 1e9),
            "CpuShares": want.get("cpu_shares", 0),
            "MemoryReservation": integrity._memory(want.get("mem_reservation")),
            "OomScoreAdj": want.get("oom_score_adj", 0),
            "RestartPolicy": {"Name": "unless-stopped"},
            "Init": True,
            "Tmpfs": dict.fromkeys(want["tmpfs"], ""),
            "LogConfig": {"Type": "json-file", "Config": want["logging"]["options"]},
            "PortBindings": ports,
            "IpcMode": "private",
        },
        "NetworkSettings": {"Networks": {f"odoo-{NAME}_{n}": {} for n in want["networks"]}},
        "Mounts": mounts,
    }


def _containers(spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {store.container(NAME, service): _inspect(service, spec) for service in ("odoo", "db")}


# ---------------------------------------------------------------- the rendering


def test_rendering_is_hardened_and_literal() -> None:
    kept = _apply()
    spec, text = kept["spec"], (store.folder(NAME) / "docker-compose.yml").read_text()
    for service in spec["services"].values():
        assert service["security_opt"] == ["no-new-privileges:true"] and service["cap_drop"] == ["ALL"]
        assert service["read_only"] is True and service["init"] is True and service["restart"] == "unless-stopped"
        assert service["labels"][odoo.LABEL_HASH] == kept["hash"] and service["labels"][odoo.LABEL_INSTANCE] == NAME
        assert service["logging"]["driver"] == "json-file" and service["pids_limit"] == 1024
    db, web = spec["services"]["db"], spec["services"]["odoo"]
    assert "ports" not in db and db["networks"] == ["backend"]
    assert set(db["cap_add"]) == {"CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"}
    assert "cap_add" not in web and web["ports"] == ["127.0.0.1:28100:8069"]
    assert spec["networks"]["backend"]["internal"] is True
    assert all(volume.endswith(":ro") for volume in web["volumes"] if volume.startswith("/"))
    assert web["image"] == REFS["ODOO_IMAGE_REF"] and db["image"] == REFS["DB_IMAGE_REF"]
    assert "${" not in text and '"s3cret$$pw"' in text  # literal values, "$" escaped for Compose
    assert "docker.sock" not in text


def test_unsafe_renderings_are_refused() -> None:
    spec = _apply()["spec"]
    changes = [
        lambda s: s["services"]["odoo"].update(privileged=True),
        lambda s: s["services"]["odoo"].update(network_mode="host"),
        lambda s: s["services"]["db"].update(ports=["5432:5432"]),
        lambda s: s["services"]["odoo"].update(ports=["0.0.0.0:8069:8069"]),
        lambda s: s["services"]["odoo"]["volumes"].append("/var/run/docker.sock:/var/run/docker.sock"),
        lambda s: s["services"]["odoo"]["volumes"].append("/srv/data:/mnt/data"),
        lambda s: s["services"]["odoo"]["volumes"].append("/srv/data:/mnt/data:ro"),
        lambda s: s["services"]["odoo"]["volumes"].append(f"/opt/odoo/manager:{odoo.ENTERPRISE_ADDONS_MOUNT}:ro"),
        lambda s: s["services"]["odoo"]["volumes"].append(f"{store.folder('other')}/config:/etc/other:ro"),
        lambda s: s["services"]["odoo"]["volumes"].append(
            f"/opt/odoo/enterprise/18.0/../..:{odoo.ENTERPRISE_ADDONS_MOUNT}:ro"
        ),
        lambda s: s["services"]["odoo"].update(cap_add=["SYS_ADMIN"]),
        lambda s: s["services"].update(shell={"image": "alpine"}),
        lambda s: s.update(configs={}),
    ]
    for change in changes:
        unsafe = copy.deepcopy(spec)
        change(unsafe)
        with pytest.raises(odoo.UnsafeCompose):
            odoo.check_spec(unsafe)


def test_only_the_instances_own_folders_and_enterprise_add_ons_are_mounted() -> None:
    spec = _apply()["spec"]
    for folder in ("/opt/odoo/enterprise/18.0", "/opt/odoo/enterprise/saas~17.1"):  # ENTERPRISE_PATH of a version
        allowed = copy.deepcopy(spec)
        allowed["services"]["odoo"]["volumes"].append(f"{folder}:{odoo.ENTERPRISE_ADDONS_MOUNT}:ro")
        odoo.check_spec(allowed)
    for target in ("/etc/odoo", "/mnt/data"):  # Enterprise add-ons only where Enterprise belongs
        moved = copy.deepcopy(spec)
        moved["services"]["odoo"]["volumes"].append(f"/opt/odoo/enterprise/18.0:{target}:ro")
        with pytest.raises(odoo.UnsafeCompose):
            odoo.check_spec(moved)


def test_env_cannot_give_a_hardened_community_instance_an_enterprise_mount() -> None:
    """The Enterprise folder of a hardened instance comes from the panel's record ("" for Community), never from
    lines added to .env."""
    kept = _apply()
    assert kept["inputs"]["ENTERPRISE_FOLDER"] == "" and kept["inputs"]["EDITION"] == "community"
    store.update_env(NAME, EDITION="enterprise", ENTERPRISE_FOLDER="/opt/odoo/manager")
    kept = _apply()
    volumes = kept["spec"]["services"]["odoo"]["volumes"]
    assert not any(odoo.ENTERPRISE_ADDONS_MOUNT in volume for volume in volumes)
    assert "/opt/odoo/manager" not in (store.folder(NAME) / "docker-compose.yml").read_text()
    assert kept["inputs"]["ENTERPRISE_FOLDER"] == "" and kept["inputs"]["EDITION"] == "community"
    assert store.read_env(NAME)["EDITION"] == "community"  # put back from the record


def test_instances_hardened_before_the_record_kept_the_edition() -> None:
    kept = _apply()
    kept["inputs"].pop("EDITION")
    integrity.storage().put(integrity.COLLECTION, NAME, kept)
    store.update_env(NAME, EDITION="enterprise", ENTERPRISE_FOLDER="/opt/odoo/manager")
    kept = _apply()
    assert kept["inputs"]["EDITION"] == "community" and kept["inputs"]["ENTERPRISE_FOLDER"] == ""


def test_plain_odoo_is_rendered_and_checked_the_same() -> None:
    """Plain Odoo (no repository): the same hardened rendering, its empty add-ons folder mounted read-only, and the
    watchdog finds no change in its containers."""
    store.update_env(NAME, SOURCE="plain", GIT_BRANCH="")
    found = _apply()
    spec = found["spec"]
    odoo.check_spec(spec)
    assert f"{store.addons_dir(NAME)}:{odoo.CUSTOM_ADDONS_MOUNT}:ro" in spec["services"]["odoo"]["volumes"]
    for service in ("odoo", "db"):
        assert not integrity.compare(NAME, service, spec, found, _inspect(service, spec))


def test_resource_settings_are_rendered() -> None:
    live.change({"development_odoo_memory_limit": "3g", "development_db_cpu_limit": 1, "container_pids_limit": 300})
    spec = _apply()["spec"]
    assert spec["services"]["odoo"]["mem_limit"] == "3g" and spec["services"]["db"]["cpus"] == 1
    assert "cpus" not in spec["services"]["odoo"] and "mem_limit" not in spec["services"]["db"]
    assert spec["services"]["db"]["pids_limit"] == 300
    with pytest.raises(ValueError):
        live.change({"development_odoo_memory_limit": "lots"})


def test_compose_commands_of_a_hardened_instance_ignore_its_env() -> None:
    assert "--env-file" not in store.compose(NAME, "ps")  # not hardened yet: the .env still fills in values
    _apply()
    command = store.compose(NAME, "ps")
    assert (
        command[command.index("-p") + 1] == f"odoo-{NAME}" and command[command.index("--env-file") + 1] == "/dev/null"
    )


# ---------------------------------------------------------------- files


def test_hand_edited_files_are_put_back_before_compose_starts_anything() -> None:
    kept = _apply()
    compose_file, conf = store.folder(NAME) / "docker-compose.yml", store.config_file(NAME)
    compose_file.write_text(kept["compose"].replace("127.0.0.1:28100", "0.0.0.0:28100"))
    conf.write_text(conf.read_text().replace("list_db = False", "list_db = True"))
    texts = [f.text for f in integrity.findings(NAME, _containers(kept["spec"]))]
    assert "docker-compose.yml was changed outside the panel" in texts
    assert "config/odoo.conf was changed outside the panel" in texts
    store.compose(NAME, "ps")  # reading: nothing is touched
    assert "0.0.0.0" in compose_file.read_text()
    store.compose(NAME, "up", "-d")
    assert compose_file.read_text() == kept["compose"] and "list_db = False" in conf.read_text()
    assert not integrity.findings(NAME, _containers(kept["spec"]))


def test_panel_writes_are_not_drift_but_hand_edits_of_env_are() -> None:
    kept = _apply()
    store.update_env(NAME, AUTO_PAUSE="true")
    odoo.set_addons_path(NAME, ["/mnt/extra-addons"])
    assert not integrity.findings(NAME, _containers(kept["spec"]))
    with open(store.folder(NAME) / ".env", "a") as env:
        env.write("ODOO_IMAGE_REF=evil:latest\n")
    found = integrity.findings(NAME, _containers(kept["spec"]))
    assert [(f.part, f.text, f.restorable) for f in found] == [("env", ".env was changed outside the panel", False)]
    assert integrity.inputs(NAME)["ODOO_IMAGE_REF"] == REFS["ODOO_IMAGE_REF"]  # the record decides, not .env


# ---------------------------------------------------------------- containers


def test_matching_containers_have_no_findings() -> None:
    kept = _apply()
    assert integrity.findings(NAME, _containers(kept["spec"])) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda c: c["HostConfig"].update(Memory=8 * 1024**3), "odoo: memory limit"),
        (lambda c: c["HostConfig"].update(Privileged=True), "odoo: privileged"),
        (lambda c: c["HostConfig"].update(CpuShares=262144), "odoo: processor weight"),
        (lambda c: c["HostConfig"].update(OomScoreAdj=-1000), "odoo: out-of-memory score"),
        (lambda c: c["HostConfig"].update(MemoryReservation=1), "odoo: memory reservation"),
        (lambda c: c["HostConfig"].update(CapAdd=["CAP_SYS_ADMIN"]), "odoo: added capabilities"),
        (lambda c: c["HostConfig"].update(ReadonlyRootfs=False), "odoo: read-only system files"),
        (lambda c: c["HostConfig"].update(RestartPolicy={"Name": "always"}), "odoo: restart policy"),
        (lambda c: c.update(Image="sha256:" + "c" * 64), "odoo: image"),
        (lambda c: c["HostConfig"]["PortBindings"].update({"8072/tcp": [{"HostIp": "", "HostPort": "8072"}]}),
         "odoo: published ports"),
        (lambda c: c["Mounts"].append({"Type": "bind", "Source": "/", "Destination": "/host", "RW": True}),
         "odoo: mounts"),
        (lambda c: c["Config"]["Env"].append("LD_PRELOAD=/tmp/x.so"), "odoo: environment variables changed"),
        (lambda c: c["NetworkSettings"]["Networks"].update(host={}), "odoo: networks"),
        (lambda c: c["Config"].update(User="root"), "odoo: user"),
    ],
)  # fmt: skip
def test_container_changes_are_found(change: Any, expected: str) -> None:
    kept = _apply()
    containers = _containers(kept["spec"])
    change(containers[store.container(NAME, "odoo")])
    texts = [f.text for f in integrity.findings(NAME, containers)]
    assert texts and texts[0].startswith(expected), texts  # a swapped image also brings its own user and variables


def test_strangers_and_removed_containers_are_found() -> None:
    kept = _apply()
    containers = _containers(kept["spec"])
    containers["impostor"] = {"Config": {"Labels": {odoo.LABEL_INSTANCE: NAME}}, "State": {"Running": True}}
    containers["stopped"] = {"Config": {"Labels": {odoo.LABEL_INSTANCE: NAME}}, "State": {"Running": False}}
    del containers[store.container(NAME, "db")]
    found = integrity.findings(NAME, containers)
    assert {(f.part, f.restorable) for f in found} == {("stranger", True), ("db", True)}


def test_connectors_are_only_reported() -> None:
    connector = {"HostConfig": {"Privileged": True, "CapDrop": ["ALL"]}, "Config": {"Labels": {}}, "Mounts": []}
    assert integrity._connector_findings(connector) == ["runs privileged"]
    assert not integrity.Finding("connector", "x").restorable


def test_settings_changed_since_are_not_drift() -> None:
    kept = _apply()
    live.change({"development_odoo_memory_limit": "3g", "priority_cpu_weight_development": 512})
    assert integrity.findings(NAME, _containers(kept["spec"])) == []


# ---------------------------------------------------------------- reacting


def test_drift_is_confirmed_reported_once_and_repaired(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[Any] = []
    mails: list[Any] = []
    monkeypatch.setattr(
        jobs, "start", lambda instance, action, kind, fn, *args, user="", **kw: started.append((fn, args))
    )
    monkeypatch.setattr(integrity, "_notify", lambda name, items: mails.append(items))
    found = [integrity.Finding("odoo", "odoo: memory limit: 1 instead of 2")]
    integrity.handle(NAME, found)
    assert not STATE.get(NAME).get("drift") and not started  # seen once: not yet
    integrity.handle(NAME, found)
    time.sleep(0.05)  # the e-mail goes from its own thread
    drift = STATE.get(NAME)["drift"]
    assert drift["action"] == "restore" and drift["items"] == [found[0].text]
    assert started == [(operations.repair, (NAME,))] and mails == [[found[0].text]]
    integrity.handle(NAME, found)
    assert len(started) == 1 and len(mails) == 1  # not again for the same differences
    integrity.handle(NAME, [])
    assert STATE.get(NAME).get("drift") is None


def test_drift_restores_one_instance_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """A change made outside the panel to many instances at once (a `docker update` of every container) is put back
    one instance at a time (DRIFT_RESTORE_PARALLEL, 1): recreating them all at once spikes the server's memory."""
    from sudoo.instances import capacity

    assert Settings().drift_restore_parallel == 1
    running: list[jobs.Job] = []

    def start(instance: str, action: str, kind: str, fn: Any, *args: Any, **kw: Any) -> jobs.Job:
        job = jobs.Job(instance, action, kind, "system")
        job.status = "running"
        jobs.JOBS[job.id] = job
        running.append(job)
        return job

    monkeypatch.setattr(jobs, "start", start)
    monkeypatch.setattr(integrity, "_notify", lambda name, items: None)
    monkeypatch.setattr(capacity, "start_admitted", lambda name, begin: (begin(), None))  # no running limit here
    found = [integrity.Finding("odoo", "odoo: restart policy: always instead of unless-stopped")]
    others = ["hard-b", "hard-c"]
    try:
        for name in [NAME, *others]:
            integrity.handle(name, found)
            integrity.handle(name, found)
        assert [job.instance for job in running] == [NAME]  # the others wait for it
        running[0].status = "success"
        for name in others:
            integrity.handle(name, found)
        assert [job.instance for job in running] == [NAME, "hard-b"]
        live.change({"drift_restore_parallel": 3})
        integrity.handle("hard-c", found)
        assert [job.instance for job in running] == [NAME, "hard-b", "hard-c"]
    finally:
        for job in running:
            jobs.JOBS.pop(job.id, None)
        for name in others:
            integrity.forget(name)
            STATE.remove(name)


def test_the_same_differences_are_restored_again_after_the_time_set(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import capacity

    assert Settings().drift_restore_retry_minutes == 30
    started: list[str] = []
    monkeypatch.setattr(jobs, "start", lambda instance, *args, **kw: started.append(instance))
    monkeypatch.setattr(integrity, "_notify", lambda name, items: None)
    monkeypatch.setattr(integrity, "_ATTEMPTED", {})
    monkeypatch.setattr(capacity, "start_admitted", lambda name, begin: (begin(), None))  # no running limit here
    monkeypatch.setattr(integrity, "_repair_wait", lambda: None)
    found = [integrity.Finding("odoo", "odoo: memory limit: 1 instead of 2")]
    for _ in range(3):
        integrity.handle(NAME, found)
    assert started == [NAME]
    signature, when = integrity._ATTEMPTED[NAME]
    integrity._ATTEMPTED[NAME] = (signature, when - 10 * 60)
    integrity.handle(NAME, found)
    assert started == [NAME]  # ten of the 30 minutes
    live.change({"drift_restore_retry_minutes": 10})
    integrity.handle(NAME, found)
    assert started == [NAME, NAME]


def test_drift_restore_waits_while_memory_is_short(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.instances import capacity

    started: list[Any] = []
    monkeypatch.setattr(jobs, "start", lambda instance, *args, **kw: started.append(instance))
    monkeypatch.setattr(integrity, "_notify", lambda name, items: None)
    figures = {"memory_percent": 93.0, "warning_percent": 85.0}
    monkeypatch.setattr(capacity, "current", lambda: dict(figures))
    found = [integrity.Finding("odoo", "odoo: memory limit: 1 instead of 2")]
    integrity.handle(NAME, found)
    integrity.handle(NAME, found)
    assert started == []  # the server's memory is above its warning level: not now
    figures["memory_percent"] = 40.0
    integrity.handle(NAME, found)
    assert started == [NAME]


def test_warn_only_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[Any] = []
    monkeypatch.setattr(jobs, "start", lambda *args, **kwargs: started.append(args))
    monkeypatch.setattr(integrity, "_notify", lambda name, items: None)
    live.change({"drift_action": "warn"})
    found = [integrity.Finding("db", "db: privileged: True instead of False")]
    integrity.handle(NAME, found)
    integrity.handle(NAME, found)
    assert STATE.get(NAME)["drift"]["action"] == "warn" and not started


def test_drift_shows_on_the_instance(admin: Any) -> None:
    _apply()
    STATE.update(NAME, drift={"found_at": time.time(), "items": ["odoo: user"], "action": "warn"})
    client, _ = admin
    answer = client.get(f"/api/v1/instances/{NAME}").get_json()
    assert "data" in answer, answer
    shown = answer["data"]["drift"]
    assert shown["items"] == ["odoo: user"] and shown["action"] == "warn"


def test_drift_is_alerted(monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo import alerts
    from sudoo.mail.render import compose

    sent: list[alerts.Alert] = []
    monkeypatch.setattr(alerts, "send", lambda alert, now=None: sent.append(alert))
    integrity._notify(NAME, ["odoo: user"])
    assert (
        sent[0].type == "drift"
        and sent[0].details == ["odoo: user"]
        and "puts its own configuration back" in sent[0].text
    )
    record = {"title": sent[0].title, "text": sent[0].text, "hint": None, "details": sent[0].details, "count": 1,
              "severity": "problem"}  # fmt: skip
    message = compose("alert", alerts._mail_values(record, None))
    assert "odoo: user" in message.text and NAME in message.html


def test_record_survives_json() -> None:
    kept = _apply()
    assert json.loads(json.dumps(kept)) == kept


def test_connector_name_is_none_for_the_shared_named_tunnel(monkeypatch: pytest.MonkeyPatch) -> None:
    """The named tunnel has one connector for every instance: no instance owns it, and asking must not fail."""
    from sudoo import exposure
    from sudoo.exposure.named_tunnel import NamedTunnel

    monkeypatch.setattr(exposure, "provider", lambda: NamedTunnel(integrity.settings))
    assert _REAL_CONNECTOR_NAME("anything") is None


def test_a_new_input_of_the_framework_is_no_change(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = _apply()
    framework = type(integrity.frameworks.of(NAME))
    monkeypatch.setattr(framework, "inputs", (*framework.inputs, "ADDED_LATER"))
    assert "ADDED_LATER" not in kept["inputs"]
    assert integrity.findings(NAME, _containers(kept["spec"])) == []
