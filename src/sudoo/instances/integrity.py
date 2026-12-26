"""Instances stay exactly as the panel made them: hardened containers, protected files, and changes made by hand
found, reported and (DRIFT_ACTION=restore) undone.

When the panel starts an instance it renders the instance's compose file (engines/compose.py, from the services its
framework names), pins the images by digest and keeps a record of what it applied (storage collection
"instance_integrity"): the values that shape the containers (Framework.inputs), the compose file and the application's
configuration file as written, the SHA-256 of every file it wrote, and the image of each container. The checks compare
with the record alone, whatever the instance runs; a record of an earlier release is read as it is. The values that shape the containers come from that record from then on, never from the .env file, so
a hand-edited .env cannot change an image, a port or a password; the panel changes them on purpose only (creation,
"Update Odoo").

Every INTEGRITY_CHECK_INTERVAL seconds (from the monitor) the panel compares, for each instance that is not busy:

    files       docker-compose.yml, the configuration file and .env against the hashes it recorded, and their modes
    containers  `docker inspect` of every recorded service against the rendering: image, capabilities, read-only system files,
                privileges, user, mounts, networks, published ports, environment, labels, limits, restart policy,
                log rotation, init process
    strangers   containers that carry the instance's label or Compose project but are not the panel's (a seamless
                update's candidate is the panel's while the instance's state "deploy" names one)
    connector   the instance's connector (when the exposure plugin has one): no privileges, mounts or added
                capabilities; reported only, never recreated (its public address would change)

A difference seen in two checks in a row is drift: it goes to the audit log, the live events (the instance shows a
banner), and an alert (alerts/: e-mail, webhooks, the bell). With DRIFT_ACTION=restore a "Restore the panel's
configuration" job then runs as soon as nothing else runs on the instance, at most DRIFT_RESTORE_PARALLEL (1) of them
at a time across the server, within the running limits (capacity.start_admitted) and not while the server's memory
is at or above CAPACITY_WARNING_PERCENT (the others wait for a later check): it backs the database up first when the
database container is affected, writes the panel's own files back, stops strange containers and recreates the
affected containers. The panel itself never applies a compose file or configuration file it did not write: before every
Compose command that creates or starts containers, a changed file is replaced by the recorded one.

Root, and anyone in the docker group, can still change everything on the server; see docs/SECURITY.md.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sudoo import frameworks
from sudoo.config import settings
from sudoo.core import audit, events, jobs
from sudoo.core.jobs import CommandFailed, Job, JobError
from sudoo.core.shared import SharedLock
from sudoo.core.shell import capture
from sudoo.core.state import STATE
from sudoo.engines import compose
from sudoo.instances import store
from sudoo.storage import storage

COLLECTION = "instance_integrity"
COMPOSE = "docker-compose.yml"
CONF = "config/odoo.conf"  # Odoo's configuration file, for the code that writes it
ENV = ".env"

_LOCK = SharedLock(
    "instance-files"
)  # every worker process; writing an instance's files and comparing them never overlap
FILES_LOCK = _LOCK  # taken before store.env_lock by every change of an instance's .env (store.change_env)
_SEEN: dict[str, tuple[str, ...]] = {}  # instance -> differences found by the previous check, not yet confirmed
_ATTEMPTED: dict[str, tuple[tuple[str, ...], float]] = {}  # instance -> (differences, when) of the last repair
_WAITING: dict[str, tuple[tuple[str, ...], str]] = {}  # instance -> (differences, why) of a repair told to wait
_last_check = 0.0
_IMAGES: dict[str, dict[str, Any]] = {}  # image id -> {"user", "env", "volumes"}
_DOCKER_VERSION: list[int] = []


@dataclass(frozen=True)
class Finding:
    """One difference between what the panel applied and what is there."""

    part: str  # a service, "files" or "stranger" (restorable); "env" or "connector" (reported only)
    text: str

    @property
    def restorable(self) -> bool:
        return self.part not in ("env", "connector")


# --------------------------------------------------------------------------- the record


def record(name: str) -> dict[str, Any] | None:
    """What the panel last applied to the instance, or None for an instance not started since this version."""
    return storage().get(COLLECTION, name)


def hardened(name: str) -> bool:
    return record(name) is not None


def _framework(name: str) -> frameworks.Framework | None:
    """What the instance runs; None when this panel does not have it: the checks go on with the record."""
    try:
        return frameworks.of(name)
    except frameworks.UnknownFramework:
        return None


def _config_file(name: str, found: dict[str, Any] | None = None) -> str:
    """The application's configuration file in the instance's folder ("" for none): the one the record holds."""
    recorded = found or record(name)
    if recorded is not None:
        return next((relative for relative in recorded.get("files", {}) if relative not in (COMPOSE, ENV)), "")
    framework = _framework(name)
    return framework.config_file if framework else ""


def _owner(framework: frameworks.Framework | None, values: Mapping[str, str]) -> str:
    """The "uid:gid" the configuration file belongs to ("": not known)."""
    return values.get(framework.owner_input, "") if framework else ""


def forget(name: str) -> None:
    """Remove the record (when the instance is deleted)."""
    storage().delete(COLLECTION, name)
    _SEEN.pop(name, None)
    _ATTEMPTED.pop(name, None)
    _WAITING.pop(name, None)


def _sha(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def note_written(name: str, relative: str) -> None:
    """The panel itself has just written `relative` (.env or config/odoo.conf): remember its new hash and text."""
    with _LOCK:
        found = record(name)
        if found is None:
            return
        path = store.folder(name) / relative
        found["files"][relative] = _sha(path)
        if relative == _config_file(name, found):
            found["conf"] = path.read_text()
        storage().put(COLLECTION, name, found)


@contextmanager
def writing(name: str, relative: str) -> Iterator[None]:
    """Around a write of the panel to `relative`: no check compares the file meanwhile; its hash is kept after."""
    with _LOCK:
        yield
        note_written(name, relative)


def rewrite_if_changed(name: str) -> list[str]:
    """Put back the compose file and the configuration file the panel wrote, if they were changed by hand. Called before every
    Compose command that creates or starts containers, so the panel never applies a file it did not write. Returns
    the files put back."""
    with _LOCK:
        found = record(name)
        if found is None:
            return []
        folder, restored = store.folder(name), []
        for relative, key in ((COMPOSE, "compose"), (_config_file(name, found), "conf")):
            path = folder / relative
            if found.get(key) is not None and _sha(path) != found["files"].get(relative):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(found[key])
                restored.append(relative)
        if restored:
            protect(name, _owner(_framework(name), found["inputs"]))
            audit.record("system", None, "configuration file put back", name, detail=", ".join(restored))
        return restored


# --------------------------------------------------------------------------- images


def _normal(repository: str) -> str:
    return repository.removeprefix("docker.io/").removeprefix("library/")


def _repository(reference: str) -> str:
    """ "odoo" of "odoo:18.0", "odoo:18.0@sha256:..." or "registry:5000/team/odoo:18.0"."""
    base = reference.split("@")[0]
    last = base.rsplit("/", 1)[-1]
    return base[: len(base) - len(last)] + last.split(":")[0]


def _image(reference: str) -> dict[str, Any] | None:
    found = capture(["docker", "image", "inspect", "--format", "{{json .}}", reference], timeout=60)
    try:
        return json.loads(found) if found else None
    except ValueError:
        return None


def pinned(reference: str, image: dict[str, Any]) -> str:
    """`reference` pinned to the digest of `image` (odoo:18.0@sha256:...); the reference as it is when the image
    has no digest from a registry (built on this server)."""
    repository = _repository(reference)
    digests = [d for d in image.get("RepoDigests") or [] if _normal(d.split("@")[0]) == _normal(repository)]
    if not digests:
        return reference
    return f"{reference.split('@')[0]}@{digests[0].split('@')[1]}"


def image_details(image_id: str) -> dict[str, Any]:
    """{"user", "env", "volumes"} of an image (what a container gets from it unless told otherwise)."""
    if image_id not in _IMAGES:
        image = _image(image_id) or {}
        config = image.get("Config") or {}
        _IMAGES[image_id] = {
            "user": config.get("User") or "",
            "env": list(config.get("Env") or []),
            "volumes": sorted(config.get("Volumes") or {}),
        }
    return _IMAGES[image_id]


def _container_image(container: str) -> str:
    """The image id an existing container runs ("" when there is no such container)."""
    return capture(["docker", "inspect", "--format", "{{.Image}}", container])


_LAYER_LINE = re.compile(r"^([0-9a-f]{12}): (.+)$")
_DOWNLOADED = ("Download complete", "Verifying Checksum", "Extracting", "Pull complete", "Already exists")


def present(reference: str) -> bool:
    """Whether the image is on this server already."""
    return _image(reference) is not None


_PULLING: set[str] = set()  # images a job is downloading now
_PULLING_LOCK = threading.Lock()


def pulling() -> bool:
    """Whether a job is downloading an image now (the background refresh waits for it to end)."""
    with _PULLING_LOCK:
        return bool(_PULLING)


def image_label(reference: str) -> str:
    """An image as people name it: "Odoo 19.0" for odoo:19.0, "PostgreSQL 16" for postgres:16, else its name and tag
    without the registry or digest."""
    repository = _repository(reference)
    tag = reference.split("@")[0][len(repository) :].lstrip(":")
    name = repository.rsplit("/", 1)[-1]
    if repository == _repository(settings.odoo_image) or name == "odoo":
        name = "Odoo"
    elif name == "postgres":
        name = "PostgreSQL"
    return f"{name} {tag}".strip()


def pull_progress(label: str, layers: dict[str, str]) -> tuple[str, int | None]:
    """The plain-language progress of a download (layers: layer id -> Docker's last word about it): the sentence and
    a percentage (None while the parts are not known yet). A part counts half when downloaded, whole when unpacked."""
    if not layers:
        return f"Downloading {label}", None
    total = len(layers)
    downloaded = sum(state in _DOWNLOADED for state in layers.values())
    unpacked = sum(state in ("Pull complete", "Already exists") for state in layers.values())
    percent = round(100 * (downloaded + unpacked) / (2 * total))
    if downloaded < total:
        return f"Downloading {label}: {downloaded} of {total} parts", percent
    return f"Unpacking {label}: {unpacked} of {total} parts", percent


def pull_image(job: Job, reference: str, timeout: float = 1800) -> None:
    """`docker pull reference`, its output in the job's technical log (the server's log), and how far it is as the
    step's progress ("Downloading Odoo 19.0: 2 of 5 parts"). Docker writes nothing while a large layer downloads, so
    every 10 seconds without news the log says how far it is too.

    When the download fails but the image is on this server already (no network), the job goes on with that one."""
    layers: dict[str, str] = {}
    started = time.monotonic()
    label = image_label(reference)

    def show() -> None:
        text, percent = pull_progress(label, layers)
        job.progress(text, percent)

    def follow(line: str) -> None:
        found = _LAYER_LINE.match(line.strip())
        # layers are announced ("Pulling fs layer", "Already exists"); other ids (the image's configuration) are not
        if found and (found[1] in layers or found[2] in ("Pulling fs layer", "Already exists")):
            layers[found[1]] = found[2]
            show()

    def progress() -> None:
        seconds = round(time.monotonic() - started)
        show()
        if not layers:
            job.write(f"Still downloading {reference} ({seconds} s)\n")
            return
        downloaded = sum(state in _DOWNLOADED for state in layers.values())
        unpacked = sum(state in ("Pull complete", "Already exists") for state in layers.values())
        job.write(
            f"Still downloading {reference}: {downloaded} of {len(layers)} layers downloaded, {unpacked} unpacked "
            f"({seconds} s)\n"
        )

    show()
    with _PULLING_LOCK:
        _PULLING.add(f"{job.id}:{reference}")
    try:
        code = job.run_watched(["docker", "pull", reference], timeout, follow, progress)
    finally:
        with _PULLING_LOCK:
            _PULLING.discard(f"{job.id}:{reference}")
        forget_local_digests()
    if code == 0:
        return
    if not present(reference):
        raise CommandFailed(f"command failed: docker pull {reference}")
    job.note(f"Could not download {label}; the copy already on this server is used.", "warning")


def ensure_image(job: Job, reference: str, timeout: float = 1800) -> bool:
    """The image on this server: the copy already here when there is one (newer versions arrive through the
    background refresh, background.py), else downloaded now. Returns whether it was downloaded."""
    if present(reference):
        job.write(f"{reference} is on this server already: using it.\n")
        return False
    pull_image(job, reference, timeout)
    return True


_LOCAL_DIGESTS: dict[str, tuple[float, str | None]] = {}  # image reference -> (when read, the local copy pinned)
_LOCAL_DIGEST_SECONDS = 60


def forget_local_digests() -> None:
    """After a download: read the local copies again."""
    _LOCAL_DIGESTS.clear()


def local_pinned(reference: str) -> str | None:
    """`reference` (name and tag) pinned to the digest of the copy on this server now; None when there is none.
    Read again at most once a minute, and after every download."""
    found = _LOCAL_DIGESTS.get(reference)
    if found is None or time.monotonic() - found[0] >= _LOCAL_DIGEST_SECONDS:
        image = _image(reference)
        found = (time.monotonic(), pinned(reference, image) if image else None)
        _LOCAL_DIGESTS[reference] = found
    return found[1]


def newer_odoo_image(name: str) -> bool:
    """Whether this server has a newer copy of the Odoo image the instance is pinned to (the same name and tag at
    another digest): "Update Odoo" (instances/odoo_updates.py) moves it to that copy without downloading anything."""
    current = ((record(name) or {}).get("inputs") or {}).get("ODOO_IMAGE_REF") or ""
    if "@" not in current:
        return False
    local = local_pinned(current.split("@")[0])
    return bool(local and "@" in local and local != current)


def pin_images(job: Job, name: str, pull: bool) -> dict[str, str]:
    """Image references of the instance, pinned by digest, written to its .env (the keys its framework names:
    ODOO_IMAGE_REF and DB_IMAGE_REF).

    pull=True ("Update images"): pin the newest copy of the images on this server (downloaded only when missing; the
    background refresh brings newer ones); an instance keeps the image names and tags it was made with.
    pull=False (first start of an instance made before images were pinned): pin what its containers run now, so
    nothing changes but the hardening; references already pinned stay."""
    env = store.read_env(name)
    framework = frameworks.of(name)
    services: dict[str, str] = {}  # .env key of an image: the first service that runs it
    for rule in framework.rules:
        services.setdefault(rule.image, rule.name)
    images = framework.images(framework.version_of(env))
    found = record(name)
    values: dict[str, str] = {}
    if framework.built_image:
        services.pop(framework.built_image)
        kept = (found or {}).get("inputs", {})  # a new image is recorded by who built it (put_back_images)
        built = kept.get(framework.built_image) or env.get(framework.built_image) or ""
        if not built or not present(built):
            raise JobError("the image of this instance's code is not on this server", hint="Deploy the instance again.")
        values[framework.built_image] = built
    for (key, service), offered in zip(services.items(), images, strict=True):
        configured = offered.reference
        current = (found or {}).get("inputs", {}).get(key) or env.get(key)
        if current and not pull:
            values[key] = current
            continue
        if current:  # keep the image name and tag the instance was made with (a new PostgreSQL major version
            configured = current.split("@")[0]  # could not open its data); only the digest is refreshed
        image: dict[str, Any] | None = None
        if pull:  # the newest copy on this server (the background refresh keeps it current), downloaded if missing
            ensure_image(job, configured)
        else:
            running = _container_image(store.container(name, service))
            image = _image(running) if running else None
            if image:  # the tag the old compose file named, at the digest the container runs
                configured = framework.earlier_image(name, service, env) or configured
        image = image or _image(configured)
        if image is None:
            pull_image(job, configured)
            image = _image(configured)
        if image is None:
            raise JobError(f"{configured} is not available on this server and could not be downloaded.")
        values[key] = pinned(configured, image)
        job.write(f"{service} image: {values[key]}\n")
    store.update_env(name, **values)
    return values


def odoo_user(reference: str) -> str:
    """ "uid:gid" of the user "odoo" in the Odoo image (owner of odoo.conf, so Odoo can read it and nobody else)."""
    command = ["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--entrypoint", "id", reference]
    found = re.match(
        r"uid=(\d+)\S* gid=(\d+)", capture(command, timeout=120)
    )  # one container: "uid=101(odoo) gid=101(odoo) ..."
    return f"{found[1]}:{found[2]}" if found else ""


def _docker_major() -> int:
    if not _DOCKER_VERSION:
        version = capture(["docker", "version", "--format", "{{.Server.Version}}"])
        _DOCKER_VERSION.extend(int(part) for part in re.findall(r"\d+", version)[:2] or ["0"])
    return _DOCKER_VERSION[0]


def isolated_networks() -> bool:
    """True when Docker can keep the server itself off an internal network (Docker 28 and later)."""
    return _docker_major() >= 28


def start_intervals() -> bool:
    """True when Docker can ask a service that starts more often than one that runs (Docker 25 and later)."""
    return _docker_major() >= 25


# --------------------------------------------------------------------------- applying


def inputs(name: str) -> dict[str, str]:
    """The values that shape the instance's containers: from the panel's record when there is one (a hand-edited
    .env changes nothing), else from .env."""
    env, framework = store.read_env(name), frameworks.of(name)
    kept = (record(name) or {}).get("inputs", {})
    found = {key: str(kept.get(key, env.get(key, ""))) for key in framework.inputs}
    for key in framework.late_inputs:
        found[key] = found[key] or env.get(key, "")
    return found


def unfinished(name: str) -> bool:
    """Whether the instance is a copy that was not made safe (Framework.copying_key): nothing may start it."""
    env = store.read_env(name)
    key = frameworks.copying_key(env)  # "" for a framework this panel does not have
    return bool(key and (env.get(key) or inputs(name).get(key)))


def begin_copy(name: str, db: str) -> None:
    """Before the data of another instance goes into database `db` of the instance: until copy_is_safe, nothing starts it,
    whatever happens to the job or the panel meanwhile."""
    store.update_env(name, **{frameworks.of(name).copying_key: db})


def copy_is_safe(name: str, databases: Iterable[str]) -> None:
    """Take the mark of begin_copy away: the marked database, one of `databases`, holds data the instance may run with."""
    key, held = frameworks.of(name).copying_key, set(databases)
    if store.read_env(name).get(key) in held:

        def clear(env: dict[str, str]) -> None:
            env.pop(key, None)

        store.modify_env(name, clear)


def render(name: str, values: dict[str, str], kept: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The compose document for `values`, checked against the most its framework's rules allow; `kept`: the inputs of
    the panel's record, which say what folders the panel chose for the instance."""
    framework = frameworks.of(name)
    wanted = framework.services(name, values)
    often = any(one.health and one.health.starting_every for one in wanted.services)
    spec = compose.document(
        name, wanted, isolated_network=isolated_networks(), start_interval=often and start_intervals()
    )

    def folder_allowed(source: str, target: str) -> bool:
        return framework.folder_allowed(name, source, target, kept)

    compose.check(name, spec, framework.rules, folder_allowed)
    return compose.stamp(spec)


def apply(job: Job, name: str, pull: bool = False) -> None:
    """Render the instance's hardened compose file with the current settings and write it, protect the instance's
    files and record all of it. Containers change when Compose next starts them (the caller does that)."""
    framework = frameworks.of(name)
    refs = pin_images(job, name, pull)
    framework.prepare_inputs(name)
    env = store.read_env(name)
    with _LOCK:
        found = record(name)
        kept = None if found is None else found.get("inputs", {})
        values = framework.complete_inputs(name, inputs(name) | refs, kept, env, pull)
        store.update_env(name, **{k: v for k, v in values.items() if env.get(k) != v})
        spec = render(name, values, kept)
        framework.applied(name, spec)
        text = compose.compose_text(spec)
        folder, config = store.folder(name), framework.config_file
        (folder / COMPOSE).write_text(text)
        protect(name, _owner(framework, values))
        images = {}
        for rule in framework.rules:
            image = _image(values[rule.image])
            images[rule.name] = image["Id"] if image else ""
        storage().put(
            COLLECTION,
            name,
            {
                "inputs": values,
                "hash": compose.config_hash(spec),
                "spec": spec,
                "compose": text,
                "conf": (folder / config).read_text() if config and (folder / config).exists() else None,
                "files": {relative: _sha(folder / relative) for relative in (COMPOSE, config, ENV) if relative},
                "images": images,
                "applied_at": time.time(),
            },
        )
        _SEEN.pop(name, None)
    job.write(f"Configuration {compose.config_hash(spec)[:12]} written (hardened containers, pinned images).\n")


def retarget(job: Job, name: str, odoo_image: str, enterprise_folder: str) -> None:
    """Move the instance to another Odoo image (a database upgrade to a newer version, or putting it back), with the
    Enterprise add-ons of that version ("" for Community): the record's inputs change, then the instance's files are
    written again (apply). `odoo_image`: a reference pinned by digest (pinned_reference)."""
    with _LOCK:
        found = record(name)
        if found is not None:
            inputs = {**found.get("inputs", {}), "ODOO_IMAGE_REF": odoo_image, "ENTERPRISE_FOLDER": enterprise_folder}
            storage().put(COLLECTION, name, {**found, "inputs": inputs})
        store.update_env(name, ODOO_IMAGE_REF=odoo_image, ENTERPRISE_FOLDER=enterprise_folder)
    apply(job, name)


def _image_keys(name: str) -> set[str]:
    return {rule.image for rule in frameworks.of(name).rules}


def put_back_images(job: Job, name: str, refs: dict[str, str]) -> None:
    """Pin the instance to the Odoo and PostgreSQL references it had before (a failed Odoo update,
    instances/odoo_updates.py): the record's inputs change, then the instance's files are written again (apply)."""
    refs = {key: value for key, value in refs.items() if key in _image_keys(name) and value}
    if not refs:
        raise JobError("The Odoo the instance ran before is not known.")
    set_inputs(job, name, refs)


def set_inputs(job: Job, name: str, values: Mapping[str, str]) -> None:
    """Change values that shape the instance's containers, in the panel's record, which decides, and in its .env."""
    with _LOCK:
        found = record(name)
        if found is not None:
            storage().put(COLLECTION, name, {**found, "inputs": {**found.get("inputs", {}), **values}})
        store.update_env(name, **values)
    apply(job, name)


def pinned_reference(job: Job, reference: str) -> str:
    """`reference` (an image name and tag) pinned by digest: the copy on this server, downloaded when missing."""
    ensure_image(job, reference)
    image = _image(reference)
    if image is None:
        raise JobError(f"{reference} is not available on this server and could not be downloaded.")
    return pinned(reference, image)


def protect(name: str, owner: str) -> None:
    """Instance folder 0700, .env and the compose file 0600; the configuration file 0600 in its folder 0700, owned by
    `owner` ("uid:gid", the user of the application's image), so the application (which gets the folder read-only)
    reads its configuration and nobody else on the server does. When the panel does not run as root (development), the
    file stays readable for everyone instead."""
    folder = store.folder(name)
    os.chmod(folder, 0o700)
    for relative in (ENV, COMPOSE):
        if (folder / relative).exists():
            os.chmod(folder / relative, 0o600)
    relative = _config_file(name)
    if not relative:
        return
    conf = folder / relative
    config = conf.parent
    uid, _, gid = owner.partition(":")
    try:
        if not (uid.isdigit() and gid.isdigit()):
            raise PermissionError("unknown owner")
        os.chown(config, int(uid), int(gid))
        if conf.exists():
            os.chown(conf, int(uid), int(gid))
            os.chmod(conf, 0o600)
        os.chmod(config, 0o700)
    except PermissionError:
        os.chmod(config, 0o755)
        if conf.exists():
            os.chmod(conf, 0o644)


def protect_again(name: str) -> None:
    """`protect`, with the owner the panel recorded."""
    protect(name, _owner(_framework(name), inputs(name)))


def _modes(name: str, owner: str, config_file: str) -> list[str]:
    """Files whose protection was loosened by hand."""
    folder = store.folder(name)
    expected = {"": 0o700, ENV: 0o600, COMPOSE: 0o600}
    if os.geteuid() == 0 and owner and config_file:
        expected |= {str(Path(config_file).parent): 0o700, config_file: 0o600}
    loose = []
    for relative, mode in expected.items():
        try:
            if (folder / relative).stat().st_mode & 0o777 != mode:
                loose.append(relative or "the instance folder")
        except OSError:
            continue
    return loose


# --------------------------------------------------------------------------- comparing


def _caps(values: list[str] | None) -> set[str]:
    return {value.upper().removeprefix("CAP_") for value in values or []}


def _memory(text: str | None) -> int:
    if not text or text == "0":
        return 0
    units = {"b": 1, "k": 1024, "m": 1024**2, "g": 1024**3}
    return int(float(text[:-1]) * units[text[-1].lower()])


def _expected_mounts(name: str, service: dict[str, Any]) -> set[tuple[str, str, str, bool]]:
    found = set()
    for source, destination, read_only in compose.mounts(service):
        if source.startswith("/"):
            found.add(("bind", source, destination, not read_only))
        else:
            found.add(("volume", f"{store.project(name)}_{source}", destination, True))
    return found


def compare(name: str, service: str, spec: dict[str, Any], kept: dict[str, Any], c: dict[str, Any]) -> list[str]:
    """What differs between the container `c` (docker inspect) and service `service` of the rendering."""
    want = spec["services"][service]
    host, config = c.get("HostConfig") or {}, c.get("Config") or {}
    image = image_details(c.get("Image", ""))
    labels = config.get("Labels") or {}
    differences = []

    def differs(what: str, actual: Any, expected: Any) -> None:
        if actual != expected:
            differences.append(f"{what}: {actual!r} instead of {expected!r}")

    differs("image", c.get("Image"), kept["images"].get(service))
    differs("image reference", config.get("Image"), want["image"])
    for key, value in want["labels"].items():
        differs(f"label {key}", labels.get(key), value)
    differs("privileged", bool(host.get("Privileged")), False)
    differs("dropped capabilities", sorted(_caps(host.get("CapDrop"))), ["ALL"])
    differs("added capabilities", sorted(_caps(host.get("CapAdd"))), sorted(want.get("cap_add", [])))
    differs("read-only system files", bool(host.get("ReadonlyRootfs")), True)
    differs("security options", sorted(host.get("SecurityOpt") or []), sorted(want["security_opt"]))
    differs("process limit", host.get("PidsLimit") or 0, want["pids_limit"])
    differs("memory limit", host.get("Memory") or 0, _memory(want.get("mem_limit")))
    differs("processor limit", host.get("NanoCpus") or 0, int(float(want.get("cpus", 0)) * 1e9))
    differs("processor weight", host.get("CpuShares") or 0, int(want.get("cpu_shares", 0)))
    differs("memory reservation", host.get("MemoryReservation") or 0, _memory(want.get("mem_reservation")))
    differs("out-of-memory score", host.get("OomScoreAdj") or 0, int(want.get("oom_score_adj", 0)))
    differs("restart policy", (host.get("RestartPolicy") or {}).get("Name"), want["restart"])
    if "command" in want:
        differs("command", config.get("Cmd"), want["command"])
    if "entrypoint" in want:
        differs("entry point", config.get("Entrypoint"), want["entrypoint"])
    if "healthcheck" in want:
        differs("health check", (config.get("Healthcheck") or {}).get("Test"), want["healthcheck"]["test"])
    differs("init process", bool(host.get("Init")), True)
    differs("devices", host.get("Devices") or [], [])
    for mode in ("PidMode", "UsernsMode", "UTSMode"):
        differs(mode, host.get(mode) or "", "")
    if (host.get("IpcMode") or "private") not in ("private", "shareable"):
        differs("IpcMode", host.get("IpcMode"), "private")
    differs("in-memory folders", sorted(host.get("Tmpfs") or {}), sorted(want.get("tmpfs", [])))
    log = host.get("LogConfig") or {}
    differs("log driver", log.get("Type"), want["logging"]["driver"])
    differs("log rotation", log.get("Config") or {}, want["logging"]["options"])
    ports = {
        port: sorted((b.get("HostIp", ""), b.get("HostPort", "")) for b in bindings or [])
        for port, bindings in (host.get("PortBindings") or {}).items()
    }
    expected_ports: dict[str, list[tuple[str, str]]] = {}
    for port in want.get("ports", []):
        address, host_port, inside = port.split(":")
        expected_ports.setdefault(f"{inside}/tcp", []).append((address, host_port))
    differs("published ports", ports, expected_ports)
    networks = sorted((c.get("NetworkSettings") or {}).get("Networks") or {})
    differs("networks", networks, sorted(f"{store.project(name)}_{network}" for network in want["networks"]))
    mounts = set()
    for mount in c.get("Mounts") or []:
        anonymous = mount.get("Type") == "volume" and re.fullmatch(r"[0-9a-f]{64}", mount.get("Name", ""))
        if anonymous and mount.get("Destination") in image["volumes"]:
            continue  # an anonymous volume the image declares, for a folder the rendering does not mount
        key = mount.get("Name") if mount.get("Type") == "volume" else mount.get("Source")
        mounts.add((mount.get("Type", ""), key or "", mount.get("Destination", ""), bool(mount.get("RW"))))
    if mounts != _expected_mounts(name, want):
        added = sorted(mounts - _expected_mounts(name, want))
        missing = sorted(_expected_mounts(name, want) - mounts)
        differences.append(f"mounts: added {added or 'none'}, missing {missing or 'none'}")
    differs("user", config.get("User") or "", image["user"])
    expected_env = set(image["env"]) | {f"{key}={value}" for key, value in want["environment"].items()}
    actual_env = set(config.get("Env") or [])
    if actual_env != expected_env:
        names = sorted({entry.split("=")[0] for entry in actual_env ^ expected_env})
        differences.append(f"environment variables changed: {', '.join(names)}")
    return differences


def _connector_findings(c: dict[str, Any]) -> list[str]:
    host = c.get("HostConfig") or {}
    labels = (c.get("Config") or {}).get("Labels") or {}
    problems = []
    if host.get("Privileged"):
        problems.append("runs privileged")
    if c.get("Mounts"):
        problems.append(f"has mounts: {sorted(m.get('Destination', '') for m in c['Mounts'])}")
    if _caps(host.get("CapAdd")):
        problems.append(f"has added capabilities: {sorted(_caps(host.get('CapAdd')))}")
    if host.get("PortBindings"):
        problems.append("publishes ports")
    if labels.get(compose.LABEL_MANAGED) == "true":  # made by this version: hardened from the start
        if _caps(host.get("CapDrop")) != {"ALL"}:
            problems.append("no longer drops every capability")
        if not host.get("ReadonlyRootfs"):
            problems.append("no longer has read-only system files")
        if "no-new-privileges:true" not in (host.get("SecurityOpt") or []):
            problems.append("may gain privileges")
    return problems


def _inspect_all(full: bool = True) -> dict[str, dict[str, Any]]:
    """The containers the checks look at, by name: those of the instances' Compose projects, those labelled as
    Sudoo's, and the connectors (containers.py). `full`: list them first, to be certain of unknown ones."""
    from sudoo.instances import containers  # late: it asks this module for the connectors' names

    return containers.look(full)


def _recorded_services(kept: dict[str, Any] | None) -> list[str]:
    """The services the panel applied to the instance."""
    return list((kept or {}).get("spec", {}).get("services", {}))


def findings(name: str, containers: dict[str, dict[str, Any]] | None = None) -> list[Finding]:
    """Every difference between what the panel applied to the instance and what is there now ([] for an instance
    the panel has not hardened yet)."""
    kept = record(name)
    if kept is None:
        return []
    containers = _inspect_all() if containers is None else containers
    framework = _framework(name)
    found: list[Finding] = []
    folder = store.folder(name)
    with _LOCK:
        config_file = _config_file(name, kept)
        for relative in filter(None, (COMPOSE, config_file, ENV)):
            if _sha(folder / relative) != kept["files"].get(relative):
                # .env shapes no container (the record does) and only a person can tell which values are right
                found.append(
                    Finding("env" if relative == ENV else "files", f"{relative} was changed outside the panel")
                )
        loose = _modes(name, _owner(framework, kept["inputs"]), config_file)
        if loose:
            found.append(Finding("files", f"protection loosened on {', '.join(loose)}"))
    spec = kept["spec"]  # what was applied; changed settings apply at the next start, they are not drift
    titles = {rule.name: rule.title for rule in framework.rules} if framework else {}
    for service in _recorded_services(kept):
        c = containers.get(store.container(name, service))
        if c is None:
            found.append(Finding(service, f"{titles.get(service, service)} was removed"))
            continue
        found += [Finding(service, f"{service}: {text}") for text in compare(name, service, spec, kept, c)]
    connector = _connector_name(name)
    for container in _strangers(name, containers, connector):
        found.append(Finding("stranger", f"something the panel did not start claims to belong to this instance: "
                                         f"{container}"))  # fmt: skip
    if connector and connector in containers:
        found += [
            Finding("connector", f"connector {connector} {p}") for p in _connector_findings(containers[connector])
        ]
    return found


def affected(name: str, found: Iterable[Finding]) -> set[str]:
    """The services to recreate for these findings: those that differ, or all when a file that shapes them does. With
    an application in an image built here, also those that start after them: they keep the address of what they
    talk to, and a recreated container gets another."""
    kept = record(name)
    recorded, parts = set(_recorded_services(kept)), {finding.part for finding in found}
    if "files" in parts:
        return recorded
    services = parts & recorded
    framework = _framework(name)
    if kept is None or framework is None or not framework.built_image:
        return services
    while True:
        after = {
            service for service, spec in kept["spec"]["services"].items() if services & set(spec.get("depends_on", ()))
        }
        if after <= services:
            return services
        services |= after


def _connector_name(name: str) -> str | None:
    from sudoo import exposure

    provider = exposure.provider()
    container = getattr(provider, "container", None)
    if container is None or getattr(provider, "shared_connector", False):
        return None  # no exposure, or one connector shared by every instance (the named tunnel)
    try:
        return str(container(exposure.target(name)))
    except (KeyError, ValueError, OSError):
        return None


# --------------------------------------------------------------------------- reacting


def check_all(force: bool = False) -> None:
    """Compare every instance that is not busy (at most every INTEGRITY_CHECK_INTERVAL seconds); report drift seen
    twice in a row, and start a repair when DRIFT_ACTION=restore."""
    global _last_check
    if not force and time.time() - _last_check < settings.integrity_check_interval_seconds:
        return
    _last_check = time.time()
    from sudoo.instances import built_code  # late: it imports this module

    containers = _inspect_all(full=False)  # an unknown one is there too: told by the stream, or listed
    for name in store.names():
        if jobs.busy(name):
            _SEEN.pop(name, None)
            continue
        try:
            # what an unfinished copy lacks was never started or was taken away: putting it back would start it
            if unfinished(name):
                handle(name, [])
                built_code.stop_unfinished(name)
            else:
                handle(name, findings(name, containers))  # [] for one not hardened yet
        except Exception:  # noqa: BLE001 - one instance's trouble never stops the check of the others
            logging.getLogger(__name__).exception("the configuration of %s could not be checked", name)


def handle(name: str, found: list[Finding]) -> None:
    signature = tuple(sorted(f.text for f in found))
    reported = STATE.get(name).get("drift")
    if not found:
        _SEEN.pop(name, None)
        if reported:
            STATE.update(name, drift=None)
            audit.record("system", None, "configuration matches the panel again", name)
            events.publish("instance", name)
        return
    if _SEEN.get(name) != signature:  # first sighting: containers may be changing state; confirm next time
        _SEEN[name] = signature
        return
    if not reported or tuple(reported.get("items", ())) != signature:
        restoring = settings.drift_action == "restore" and any(f.restorable for f in found)
        new = [item for item in signature if item not in (reported or {}).get("items", ())]
        STATE.update(
            name,
            drift={
                "found_at": (reported or {}).get("found_at") if not new else time.time(),
                "items": list(signature),
                "action": "restore" if restoring else "warn",
            },
        )
        events.publish("instance", name)
        if new:  # what was reported already (a connector that is only ever reported, say) is not sent again
            audit.record("system", None, "configuration changed outside the panel", name, ok=False,
                         detail="; ".join(new))  # fmt: skip
            threading.Thread(target=_notify, args=(name, new), daemon=True, name="drift-alert").start()
    _maybe_repair(name, found, signature)


def _maybe_repair(name: str, found: list[Finding], signature: tuple[str, ...]) -> None:
    if settings.drift_action != "restore" or not any(f.restorable for f in found) or jobs.busy(name):
        return
    if STATE.get(name).get("deploy"):  # a seamless update is being finished (seamless.recover): never in between
        return
    attempted = _ATTEMPTED.get(name)
    retry_seconds = settings.drift_restore_retry_minutes * 60
    if attempted and attempted[0] == signature and time.time() - attempted[1] < retry_seconds:
        return  # tried already for these very differences; again after a while, or when they change
    from sudoo.instances import capacity, operations

    waiting = _repair_wait()
    if waiting is not None:  # tried again at the next check; nothing is marked as attempted
        if _WAITING.get(name) != (signature, waiting):
            _WAITING[name] = (signature, waiting)
            audit.record("system", None, "repair waiting", name, detail=waiting[:200])
        return
    _WAITING.pop(name, None)
    _ATTEMPTED[name] = (signature, time.time())

    job, why = capacity.start_admitted(
        name,
        lambda: jobs.start(name, "Restore the panel's configuration", "repair", operations.repair, name, user="system",
                           holds_slot=True),
    )  # fmt: skip
    if (
        job is None
    ):  # a running limit (or the slot record) refuses it: said so, tried again when the differences change or after a while
        audit.record("system", None, "repair skipped (running limit)", name, ok=False, detail=str(why)[:200])


REPAIR_KIND = "repair"  # the kind of the job _maybe_repair starts


def _repair_wait() -> str | None:
    """Why a repair must wait for a later check, or None: DRIFT_RESTORE_PARALLEL repairs run already (in any worker
    process), or the server's memory is at or above CAPACITY_WARNING_PERCENT (instances/capacity.py). Recreating
    many instances at once after one change made outside the panel to all of them would spike the memory."""
    running = sum(1 for job in jobs.live() if job.kind == REPAIR_KIND)
    if running >= max(1, int(settings.drift_restore_parallel)):
        return f"{running} repair{'s' if running != 1 else ''} running (DRIFT_RESTORE_PARALLEL)"
    from sudoo.instances import capacity

    found = capacity.current() or {}
    used, warning = found.get("memory_percent"), found.get("warning_percent")
    if used is not None and warning is not None and float(used) >= float(warning):
        return f"memory at {float(used):g}% of the server (CAPACITY_WARNING_PERCENT {float(warning):g}%)"
    return None


def _notify(name: str, items: list[str]) -> None:
    """Alert (alerts/: e-mail to the super admins and ALERT_EMAILS, webhooks, the bell), unless ALERT_DRIFT is off."""
    from sudoo import alerts

    if settings.drift_action == "restore":
        then = (
            "The panel puts its own configuration back as soon as nothing else runs on the instance, backing the "
            "database up first when the database server is affected. Find out who made the change: only the "
            "server's administrators (root) can."
        )
    else:
        then = (
            "The panel only reports this (DRIFT_ACTION=warn). Undo the change, or restart the instance from the "
            "panel to start it again from the panel's configuration."
        )
    alerts.send(
        alerts.Alert(
            "drift",
            f"{name} was changed outside the panel",
            f"Instance {name} was changed outside the Sudoo.sh panel. {then}",
            instance=name,
            path=f"/i/{name}",
            details=items,
            key=f"drift:{name}:{'|'.join(sorted(items))}",
        )
    )


def _strangers(name: str, containers: dict[str, dict[str, Any]], connector: str | None) -> list[str]:
    """Running containers that carry the instance's label or Compose project but are neither its services nor its
    connector (a stopped one can do nothing; the panel stops them and keeps them for whoever looks into it). Without a
    record the services are the framework's; without either, nobody can tell, and none is a stranger."""
    kept, framework = record(name), _framework(name)
    if kept is None and framework is None:
        return []
    services = _recorded_services(kept) if kept is not None or framework is None else framework.manifest.services
    own = {store.container(name, service) for service in services}
    own |= {connector} if connector else set()
    if framework and STATE.get(name).get("deploy"):  # a seamless update's candidate (instances/seamless.py) is ours
        own.add(f"{store.candidate_project(name)}-{framework.manifest.services[0]}-1")
    found = []
    for container, c in sorted(containers.items()):
        labels = (c.get("Config") or {}).get("Labels") or {}
        ours = labels.get(compose.LABEL_INSTANCE) == name or labels.get("com.docker.compose.project") == store.project(
            name
        )
        running = (c.get("State") or {}).get("Running") or (c.get("State") or {}).get("Restarting")
        if ours and container not in own and running:
            found.append(container)
    return found


def stop_strangers(job: Job, name: str) -> list[str]:
    """Stop containers that pretend to belong to the instance (they are kept, stopped, for whoever looks into it)."""
    stopped = []
    for container in _strangers(name, _inspect_all(), _connector_name(name)):
        job.run_unchecked(["docker", "update", "--restart", "no", container])
        job.run_unchecked(["docker", "stop", container], timeout=120)
        stopped.append(container)
    return stopped


def accept_env(name: str) -> None:
    """Take the .env as it is now (after a repair reported it): the values that shape the containers still come from
    the record."""
    note_written(name, ENV)
