"""One result per deploy (projects/module_outcome.py): a build keeps what happened to the modules it upgraded next to
its code, read from Odoo's log of the job, so a green build never hides a failed module upgrade."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from sudoo.config import live, settings
from sudoo.core.jobs import Job
from sudoo.projects import builds, module_outcome

T = "2026-12-15 10:00:00,123 7"


def line(level: str, logger: str, text: str) -> str:
    return f"{T} {level} acme {logger}: {text}\n"


DONE = line("INFO", "odoo.modules.loading", "52 modules loaded in 3.21s, 0 queries") + line(
    "INFO", "odoo.modules.loading", "Modules loaded."
)


@pytest.fixture(autouse=True)
def defaults() -> Iterator[None]:
    yield
    live.change({"build_failed_modules_status": None})


def test_nothing_requested_is_not_run() -> None:
    assert module_outcome.summarise(DONE, None)["state"] == "not_run"
    assert module_outcome.summarise(DONE, [])["state"] == "not_run"


def test_a_finished_upgrade_lists_the_modules_as_upgraded() -> None:
    found = module_outcome.summarise(DONE, ["sale_custom", "acme_base"])
    assert found == {
        "state": "upgraded",
        "requested": ["acme_base", "sale_custom"],
        "upgraded": ["acme_base", "sale_custom"],
        "failed": [],
        "skipped": [],
        "view_errors": [],
        "schema_errors": [],
    }


def test_without_the_end_of_loading_the_result_is_unknown() -> None:
    assert module_outcome.summarise(line("INFO", "odoo.modules.loading", "loading 52 modules..."), ["a"])["state"] == (
        "unknown"
    )


def test_missing_dependencies_are_skipped_modules() -> None:
    log = DONE + line(
        "ERROR",
        "odoo.modules.loading",
        "Some modules are not loaded, some dependencies or manifest may be missing: ['acme_pos', 'acme_x']",
    )
    found = module_outcome.summarise(log, ["acme_base", "acme_pos"])
    assert found["skipped"] == ["acme_pos", "acme_x"] and found["upgraded"] == ["acme_base"]
    assert found["state"] == "failed"


def test_a_not_installable_module_is_skipped() -> None:
    log = DONE + line("WARNING", "odoo.modules.module", "module acme_old: not installable, skipped")
    found = module_outcome.summarise(log, ["acme_old", "acme_base"])
    assert found["skipped"] == ["acme_old"] and found["state"] == "failed"


def test_view_errors_name_the_module_from_the_file_path() -> None:
    log = (
        line("ERROR", "odoo.addons.base.models.ir_ui_view", "Error while validating view near:")
        + "odoo.tools.convert.ParseError: while parsing /mnt/extra-addons/acme_sale/views/order.xml:12\n"
        + line("CRITICAL", "odoo.service.server", "Failed to initialize database `acme`.")
    )
    found = module_outcome.summarise(log, ["acme_sale", "acme_base"])
    assert found["failed"] == ["acme_sale"] and found["state"] == "failed"
    assert found["view_errors"] == ["while parsing /mnt/extra-addons/acme_sale/views/order.xml:12"]
    assert found["upgraded"] == []  # the run stopped: nothing is known to be upgraded


def test_an_error_of_a_module_logger_fails_that_module() -> None:
    log = DONE + line("ERROR", "odoo.addons.acme_stock.models.move", "Something broke")
    found = module_outcome.summarise(log, ["acme_stock", "acme_base"])
    assert found["failed"] == ["acme_stock"] and found["upgraded"] == ["acme_base"]


def test_schema_warnings_are_kept() -> None:
    log = DONE + line("WARNING", "odoo.schema", "Table 'acme_thing': unable to set NOT NULL on column 'code'")
    found = module_outcome.summarise(log, ["acme_base"])
    assert found["schema_errors"] == ["Table 'acme_thing': unable to set NOT NULL on column 'code'"]
    assert found["state"] == "upgraded"  # a warning, not a failed module


def test_a_registry_that_fails_to_load_fails_every_requested_module() -> None:
    log = line("CRITICAL", "odoo.modules.registry", "Failed to load registry")
    found = module_outcome.summarise(log, ["b", "a"])
    assert found["failed"] == ["a", "b"] and found["state"] == "failed"


def test_lists_are_capped() -> None:
    log = "".join(f"odoo.tools.convert.ParseError: while parsing /x/m{i}/views/v.xml:1\n" for i in range(40))
    found = module_outcome.summarise(log, [f"m{i}" for i in range(40)])
    assert len(found["view_errors"]) == module_outcome.KEPT and len(found["failed"]) == 40


def _job(log: str, modules: list[str] | None, status: str = "success") -> Job:
    job = Job("acme-dev", "Update", "update", "t")
    job.log = [log]
    job.status = status
    if modules is not None:
        job.details["modules_upgrade"] = modules
    return job


def test_a_build_with_failed_modules_is_a_warning_by_default_and_failed_when_asked() -> None:
    assert settings.build_failed_modules_status == "warning"
    log = DONE + line("WARNING", "odoo.modules.module", "module acme_old: not installable, skipped")
    status, result, _ = builds.outcome(_job(log, ["acme_old"]), "push")
    assert status == "warning"
    live.change({"build_failed_modules_status": "failed"})
    status, result, _ = builds.outcome(_job(log, ["acme_old"]), "push")
    assert status == "failed" and result == "The code was deployed, but 1 module was not upgraded: acme_old."


def test_the_build_resource_carries_the_module_result(app: object) -> None:
    from sudoo.web.v1.project_build_history import history_resource

    found = module_outcome.summarise(DONE, ["acme_base"])
    entry = {"id": "b1", "type": "build", "project": "p", "branch": "main", "at": 1.0, "modules": found}
    assert history_resource(entry)["modules"] == found
    assert history_resource({**entry, "modules": None})["modules"] is None


def test_a_clean_build_is_unchanged() -> None:
    live.change({"build_failed_modules_status": "failed"})
    status, result, _ = builds.outcome(_job(DONE, ["acme_base"]), "push")
    assert status == "success" and result == "Built from the pushed commit"
    assert builds.modules_summary(_job(DONE, ["acme_base"]))["state"] == "upgraded"
    assert builds.modules_summary(_job(DONE, None))["state"] == "not_run"


def test_schema_errors_and_critical_module_errors_count() -> None:
    log = (
        DONE
        + line("ERROR", "odoo.models.schema", "Cannot add constraint")
        + line("CRITICAL", "odoo.addons.acme_sale.models", "Crashed")
        + line("ERROR", "odoo.addons.base.models.ir_model", "Not a module of the repository")
        + line("ERROR", "odoo.http", "Failed to load registry")  # not the registry's own logger
    )
    found = module_outcome.summarise(log, ["acme_sale", "acme_base"])
    assert found["schema_errors"] == ["Cannot add constraint"]
    assert found["failed"] == ["acme_sale"] and found["upgraded"] == ["acme_base"]


def test_long_lines_are_cut_to_300_characters_and_every_parse_error_counts() -> None:
    long = "x" * 400
    log = (
        DONE
        + line("WARNING", "odoo.schema", long)
        + f"odoo.tools.convert.ParseError: while parsing /x/m1/views/v.xml:1 {long}\n"
        + "odoo.tools.convert.ParseError: while parsing /x/m2/views/v.xml:1\n"
    )
    found = module_outcome.summarise(log, ["m1", "m2", "m3"])
    assert found["schema_errors"] == ["x" * 300] and len(found["view_errors"][0]) == 300
    assert found["failed"] == ["m1", "m2"] and found["upgraded"] == ["m3"]


def test_missing_dependencies_must_be_a_list() -> None:
    assert module_outcome._names("'acme'") == [] and module_outcome._names("['a', 1]") == ["a"]
