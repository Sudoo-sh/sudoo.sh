"""Odoo, the panel's first framework: a manifest that points at the code that runs it today. The code moves behind the
framework's hooks step by step (docs/FRAMEWORKS.md, section 11); every name an instance uses stays as it is."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..base import CAPABILITIES, Framework, Image, Manifest, ServiceRules, ServiceSet

if TYPE_CHECKING:
    from sudoo.core.jobs import Job
    from sudoo.engines.kubernetes.layout import ClusterLayout


class OdooFramework(Framework):
    manifest = Manifest(
        id="odoo",
        name="Odoo",
        services=("odoo", "db"),
        editions=("community", "enterprise"),
        # the list was made from what the panel does for Odoo; its code is one repository, updated by a push without these
        capabilities=CAPABILITIES - {"push_updates", "repository_app"},
        code=(
            "sudoo.instances.odoo",
            "sudoo.instances.odoo_apps",
            "sudoo.instances.odoo_install",
            "sudoo.instances.odoo_stall",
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

    inputs = (
        "ODOO_IMAGE_REF", "DB_IMAGE_REF", "ODOO_PORT", "DB_PASSWORD", "ENTERPRISE_FOLDER", "ODOO_USER", "EDITION",
        "ODOO_GEVENT_PORT",
    )  # fmt: skip
    late_inputs = ("ODOO_GEVENT_PORT",)  # reserved the first time the instance has workers
    copying_key = "COPYING"  # the database that holds the copy; not an input: no container changes with it
    port_key = "ODOO_PORT"
    health_signals = Framework.health_signals | {  # all there are: the score was made for Odoo
        "restore_test", "code_checks", "odoo_version", "scheduled_actions",
    }  # fmt: skip
    config_file = "config/odoo.conf"
    owner_input = "ODOO_USER"
    switch = "odoo_enabled"
    own_settings = (
        "odoo_versions", "odoo_min_version", "prepull_images", "odoo_image_check_hours", "odoo_auto_update",
        "odoo_auto_update_production", "odoo_image", "postgres_image", "enterprise_source", "enterprise_path",
        "enterprise_git_url", "enterprise_git_branch", "enterprise_marker", "upgrade_methods", "openupgrade_repository",
        "openupgrade_refs", "openupgrade_lib", "upgrade_rollback_minutes", "upgrade_max_hours",
        "upgrade_rehearsal_keep_days", "upgrade_rehearsal_run_tests", "upgrade_rehearsals_kept", "upgrade_service_url",
        "odoo_admin_password", "odoo_admin_password_per_instance",
    )  # fmt: skip

    def offered(self) -> bool:
        return self.settings.odoo_enabled

    def needed(self) -> bool:
        from sudoo import products, projects

        return bool(products.all_products()) or any(
            projects.framework_of(one) == self.manifest.id for one in projects.all_projects()
        )

    def versions(self) -> list[str]:
        from sudoo.instances import odoo

        return odoo.versions()

    def images(self, version: str) -> tuple[Image, ...]:
        return (
            Image(f"{self.settings.odoo_image}:{version}", "Odoo", version),
            Image(self.settings.postgres_image, "the database server"),
        )

    def progress(self, name: str) -> dict[str, Any] | None:
        from sudoo.instances import odoo_stall

        return odoo_stall.progress(name)

    def database_works(self, name: str) -> bool:
        from sudoo.instances import odoo_stall

        return odoo_stall.database_works(name)

    def stall_cause(self, name: str) -> dict[str, Any] | None:
        from sudoo.instances import odoo_stall

        return odoo_stall.cause(name)

    def stall_ways(self, cause: dict[str, Any] | None) -> tuple[str, ...]:
        from sudoo.instances import odoo_stall

        return odoo_stall.ways(cause)

    def unblock(self, job: Job, name: str, way: str) -> None:
        from sudoo.instances import odoo_stall

        odoo_stall.unblock(job, name, way)

    def install_modules(self, job: Job, name: str, modules: list[str]) -> None:
        from sudoo.instances import odoo_install

        odoo_install.install(job, name, modules)

    def install_refusal(self, name: str, modules: list[str]) -> str:
        from sudoo.instances import odoo_apps, store

        return "" if store.read_env(name).get("EDITION") == "enterprise" else odoo_apps.enterprise_message(modules)

    def installing(self, name: str) -> dict[str, Any] | None:
        from sudoo.instances import odoo_install

        return odoo_install.running(name)

    def stop_installing(self, name: str) -> bool:
        from sudoo.instances import odoo_install

        return odoo_install.ask_to_stop(name)

    def recover_installations(self) -> list[str]:
        from sudoo.core import jobs
        from sudoo.instances import odoo_install

        return odoo_install.recover(jobs.start)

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

    @property
    def rules(self) -> tuple[ServiceRules, ...]:
        from sudoo.instances import odoo

        return odoo.RULES

    def folder_allowed(self, name: str, source: str, target: str, kept: Mapping[str, str] | None) -> bool:
        from sudoo.instances import odoo

        recorded = (kept or {}).get("ENTERPRISE_FOLDER")
        return odoo.enterprise_allowed(source, target, Path(recorded) if recorded else None)

    def prepare_inputs(self, name: str) -> None:
        from sudoo.instances import resources

        resources.websocket_port(name, resources.effective(name))

    def complete_inputs(
        self,
        name: str,
        values: Mapping[str, str],
        kept: Mapping[str, str] | None,
        env: Mapping[str, str],
        refresh: bool,
    ) -> dict[str, str]:
        from sudoo.instances import integrity, odoo

        found = dict(values)
        # The Enterprise folder is chosen when the instance is created (the Enterprise source's folder) and comes
        # from the record from then on, "" (Community) included: nothing written into .env adds or moves it. Only
        # instances hardened before the record kept it read it from .env or their compose file, once.
        if kept is None or "ENTERPRISE_FOLDER" not in kept:
            found["ENTERPRISE_FOLDER"] = odoo.enterprise_folder(name, env)
        if kept is not None and "EDITION" not in kept:  # recorded before the edition was: what the folder says
            found["EDITION"] = "enterprise" if found["ENTERPRISE_FOLDER"] else "community"
        if refresh or not found.get("ODOO_USER"):
            found["ODOO_USER"] = integrity.odoo_user(found["ODOO_IMAGE_REF"]) or found.get("ODOO_USER", "")
        return found

    def applied(self, name: str, spec: Mapping[str, Any]) -> None:
        from sudoo.instances import odoo, resources, store

        published = any(str(p).endswith(f":{odoo.ODOO_GEVENT_PORT}") for p in spec["services"]["odoo"]["ports"])
        workers = str(resources.workers(resources.effective(name)) if published else 0)
        if store.read_env(name).get("ODOO_WORKERS", "0") != workers:
            store.update_env(name, ODOO_WORKERS=workers)  # the gateway sends WebSockets to the gevent port

    def earlier_image(self, name: str, service: str, env: Mapping[str, str]) -> str | None:
        from sudoo.instances import odoo

        if service == "odoo":
            return f"{self.settings.odoo_image}:{env['ODOO_VERSION']}"
        return odoo.composed_image(name)

    def cluster_layout(self) -> ClusterLayout:
        from .kubernetes import OdooLayout

        return OdooLayout()

    def version_of(self, env: Mapping[str, str]) -> str:
        return env["ODOO_VERSION"]

    def edition_of(self, env: Mapping[str, str]) -> str | None:
        return env.get("EDITION", "community")
