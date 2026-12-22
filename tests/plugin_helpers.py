"""An SDK-built plugin installed for a test, laid out exactly as a marketplace install leaves it."""

from __future__ import annotations

import contextlib
import importlib
import json
import shutil
import sys
from collections.abc import Iterator, Sequence
from typing import Any

import pytest

from sudoo import plugin_guard, plugin_manager, plugin_settings
from sudoo.storage import storage


@contextlib.contextmanager
def plugin(
    monkeypatch: pytest.MonkeyPatch,
    plugin_id: str,
    *,
    group: str,
    kind: str,
    source: str,
    target: str = "Plugin",
    permissions: Sequence[str] = (),
    **manifest: Any,
) -> Iterator[dict[str, Any]]:
    """The install record of the plugin `plugin_id`, whose module holds `source`; removed again afterwards."""
    module = plugin_id.replace(".", "_").replace("-", "_")
    entry = plugin_id.rsplit(".", 1)[-1]
    base = plugin_manager.plugins_dir() / plugin_id / "1.0.0"
    package = base / "package"
    shutil.rmtree(base, ignore_errors=True)
    package.mkdir(parents=True)
    (package / f"{module}.py").write_text(source)
    document = {
        "id": plugin_id,
        "name": entry.replace("-", " ").capitalize(),
        "version": "1.0.0",
        "type": kind,
        "entry_points": {group: {entry: f"{module}:{target}"}},
        "permissions": list(permissions),
        **manifest,
    }
    (package / "manifest.json").write_text(json.dumps(document))
    plugin_manager._write_meta(base / "meta", document)
    record = {key: document[key] for key in ("id", "name", "version", "type", "entry_points", "permissions")}
    storage().put(plugin_manager.COLLECTION, plugin_id, record)
    monkeypatch.setattr(plugin_manager, "LOADED", {*(plugin_manager.LOADED or set()), plugin_id})
    for path in (base / "meta", package):
        monkeypatch.syspath_prepend(str(path))
    importlib.invalidate_caches()
    try:
        yield record
    finally:
        sys.modules.pop(module, None)
        storage().delete(plugin_manager.COLLECTION, plugin_id)
        plugin_settings.forget(plugin_id)
        plugin_guard.forget_all()
        shutil.rmtree(plugin_manager.plugins_dir() / plugin_id, ignore_errors=True)


def change_record(plugin_id: str, **values: Any) -> None:
    """Change the install record (disabled, other permissions) as an update or an administrator does."""
    storage().change(plugin_manager.COLLECTION, plugin_id, lambda rec: rec and {**rec, **values})


def full_instance(made: list[str], name: str, stage: str, **env: Any) -> str:
    """An instance folder with every value the API shows of one."""
    from instance_helpers import make_instance

    shown = {"GIT_REPO": "", "GIT_BRANCH": "", "AUTO_UPDATE": "false", "AUTO_UPGRADE": "false", "AUTO_PAUSE": "false"}
    return make_instance(made, name, stage, **{**shown, "DELETE_AFTER_DAYS": 0, **env})
