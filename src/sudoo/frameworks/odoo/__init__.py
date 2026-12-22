"""Odoo, the panel's first framework: a manifest that points at the code that runs it today. The code moves behind the
framework's hooks step by step (docs/FRAMEWORKS.md, section 11); every name an instance uses stays as it is."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..base import CAPABILITIES, Framework, Image, Manifest, ServiceSet


class OdooFramework(Framework):
    manifest = Manifest(
        id="odoo",
        name="Odoo",
        services=("odoo", "db"),
        editions=("community", "enterprise"),
        capabilities=CAPABILITIES,  # the list was made from what the panel does for Odoo
        code=(
            "sudoo.instances.odoo",
            "sudoo.instances.odoo_apps",
            "sudoo.core.odoo_args",
            "sudoo.addons",
            "sudoo.upgrades",
            "sudoo.starter_data",
            "sudoo.projects.odoosh_check",
            "sudoo.projects.odoosh_link",
            "sudoo.projects.odoosh_move",
            "sudoo.projects.odoosh_ssh",
            "sudoo.web.v1.odoosh_link",
            "sudoo.web.v1.odoosh_move",
            "sudoo.web.v1.odoosh_ssh",
            "sudoo.web.v1.upgrades",
        ),
    )

    def versions(self) -> list[str]:
        from sudoo.instances import odoo

        return odoo.versions()

    def images(self, version: str) -> tuple[Image, ...]:
        return (
            Image(f"{self.settings.odoo_image}:{version}", "Odoo", version),
            Image(self.settings.postgres_image, "the database server"),
        )

    def services(self, name: str, values: Mapping[str, str]) -> ServiceSet:
        from sudoo.instances import odoo, resources

        enterprise = values.get("ENTERPRISE_FOLDER")
        stage = resources.stage_of(name)
        limits = resources.effective(name, stage)
        gevent = values.get("ODOO_GEVENT_PORT") if resources.workers(limits) else None
        return odoo.services(
            name,
            odoo_image=values["ODOO_IMAGE_REF"],
            db_image=values["DB_IMAGE_REF"],
            odoo_port=values["ODOO_PORT"],
            db_password=values["DB_PASSWORD"],
            enterprise_folder=Path(enterprise) if enterprise else None,
            resources=resources.compose_keys(stage, limits),
            websocket_port=gevent or None,
        )

    def version_of(self, env: Mapping[str, str]) -> str:
        return env["ODOO_VERSION"]

    def edition_of(self, env: Mapping[str, str]) -> str | None:
        return env.get("EDITION", "community")
