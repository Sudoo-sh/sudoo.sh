"""Instance folders made by hand for API tests (no Docker), removed again by the `made` list's owner."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from typing import Any

from sudoo.instances import store

_PORT = [39900]


def make_instance(made: list[str], name: str, stage: str, **env: Any) -> str:
    folder = store.folder(name)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docker-compose.yml").write_text("services: {}\n")
    _PORT[0] += 2
    store.write_env(
        name,
        {
            "ODOO_VERSION": "18.0",
            "EDITION": "community",
            "STAGE": stage,
            "DB_NAME": name.replace("-", "_"),
            "GATEWAY_PORT": _PORT[0],
            "ODOO_PORT": _PORT[0] + 1,
            "CREATED_AT": 1_800_000_000,
            **env,
        },
    )
    made.append(name)
    return name


def remove(made: list[str]) -> Iterator[None]:
    """A fixture's body: yields once, then removes the instances made."""
    yield
    clear(made)


def clear(made: list[str]) -> None:
    for name in made:
        shutil.rmtree(store.folder(name), ignore_errors=True)
    made.clear()
