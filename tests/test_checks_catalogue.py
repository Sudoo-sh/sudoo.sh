"""What the code checks are and how their settings read (checks/catalogue.py): pure parsing, no Docker."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sudoo.checks import catalogue
from sudoo.config import Settings


def test_check_lists_are_known_checks_in_their_order() -> None:
    assert catalogue.parse_ids("tests, lint,lint", catalogue.BUILTIN) == ["lint", "tests"]
    assert catalogue.parse_ids("", catalogue.BUILTIN) == []
    with pytest.raises(ValueError, match="unknown check: nope"):
        catalogue.parse_ids("lint,nope", catalogue.BUILTIN)


def test_tool_versions() -> None:
    found = catalogue.parse_versions(catalogue.DEFAULT_VERSIONS)
    assert set(found) == set(catalogue.TOOLS) and found["black"][0].isdigit()
    assert catalogue.parse_versions("black=24.1.0 , ruff=0.8.4")["ruff"] == "0.8.4"
    for bad in ("black", "black=", "rm=1.0", "black=1.0;rm -rf", "black=latest", "black=1.0,black=2.0"):
        with pytest.raises(ValueError):
            catalogue.parse_versions(bad)


def test_black_targets_per_series() -> None:
    targets = catalogue.parse_targets(catalogue.DEFAULT_TARGETS)
    assert targets["19.0"] == "py310" and targets["14.0"] == "py36"
    assert catalogue.black_target("19.0", targets) == "py310"
    assert catalogue.black_target("20.0", targets) is None  # unknown series: black decides
    for bad in ("19.0", "19.0=python3", "nineteen=py310", "19.0=py310,19.0=py311"):
        with pytest.raises(ValueError):
            catalogue.parse_targets(bad)


def test_custom_checks_are_named_bounded_argument_lists() -> None:
    found = catalogue.parse_custom('[{"name": "Upgrade notes", "command": "python3 -m tool --strict \'a b\'", '
                                   '"minutes": 3}]', limit_minutes=10)  # fmt: skip
    assert found == [{"id": "custom:upgrade-notes", "name": "Upgrade notes",
                      "command": ["python3", "-m", "tool", "--strict", "a b"], "minutes": 3}]  # fmt: skip
    assert catalogue.parse_custom("", limit_minutes=10) == []
    assert catalogue.parse_custom('[{"name": "x", "command": "true"}]', limit_minutes=10)[0]["minutes"] == 10
    long = catalogue.parse_custom('[{"name": "x", "command": "true", "minutes": 99}]', limit_minutes=10)
    assert long[0]["minutes"] == 10  # never longer than the server allows
    bad_cases = (
        "not json",
        '{"name": "x"}',
        '[{"name": "", "command": "true"}]',
        '[{"name": "x", "command": ""}]',
        '[{"name": "x", "command": "a \\"unclosed"}]',
        '[{"name": "x", "command": "true", "minutes": 0}]',
        '[{"name": "x", "command": "true", "minutes": "5"}]',
        '[{"name": "x", "command": "true"}, {"name": "X", "command": "false"}]',  # the same id twice
        "[" + ",".join(f'{{"name": "c{i}", "command": "true"}}' for i in range(21)) + "]",
        '[{"name": "x", "command": "true", "extra": 1}]',
        '[{"name": "x", "command": "' + "a" * 2001 + '"}]',
    )
    for bad in bad_cases:
        with pytest.raises(ValueError):
            catalogue.parse_custom(bad, limit_minutes=10)


def test_custom_ids_name_the_level() -> None:
    found = catalogue.parse_custom('[{"name": "Él Check!", "command": "true"}]', limit_minutes=5, prefix="project")
    assert found[0]["id"] == "project:el-check"


def test_settings_refuse_bad_check_values() -> None:
    assert Settings(_env_file=None, checks_default="lint").checks_default == "lint"
    for key, value in (
        ("checks_default", "lint,nope"),
        ("checks_locked", "nope"),
        ("checks_stages", "testing"),
        ("checks_tool_versions", "black=latest"),
        ("checks_black_targets", "19.0=python"),
        ("checks_custom", "[1]"),
        ("checks_image", "-x"),
    ):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **{key: value})


def test_commands_of_the_builtin_checks() -> None:
    targets = catalogue.parse_targets(catalogue.DEFAULT_TARGETS)
    assert catalogue.commands("formatting", "19.0", targets, "odoolint") == [
        ("black", ["black", "--check", "--diff", "--quiet", "--target-version", "py310", "."]),
        ("isort", ["isort", "--check-only", "--diff", "--profile", "black", "."]),
    ]
    assert catalogue.commands("formatting", "20.0", targets, "odoolint")[0][1] == ["black", "--check", "--diff",
                                                                                   "--quiet", "."]  # fmt: skip
    assert catalogue.commands("lint", "19.0", targets, "odoolint,manifest-required-author") == [
        ("ruff", ["ruff", "check", "--no-cache", "--output-format", "concise", "."]),
        ("pylint-odoo", ["pylint", "--load-plugins=pylint_odoo", "--disable=all",
                         "--enable=odoolint,manifest-required-author", "--valid-odoo-versions=19.0", "--score=n",
                         "--recursive=y", "."]),
    ]  # fmt: skip
    assert catalogue.commands("module", "19.0", targets, "x") == [
        ("module", ["python3", catalogue.INIMAGE, "module", "--code", ".", "--series", "19.0", "--known",
                    "/input/modules.txt"]),
    ]  # fmt: skip
    security = dict(catalogue.commands("security", "19.0", targets, "x"))
    assert security == {
        "secrets": ["python3", catalogue.INIMAGE, "secrets", "--code", "."],
        "debug": ["python3", catalogue.INIMAGE, "debug", "--code", "."],
    }
    assert catalogue.commands("frontend", "19.0", targets, "x") == [
        ("prettier", ["prettier", "--check", "--no-error-on-unmatched-pattern", f"--plugin={catalogue.XML_PLUGIN}",
                      "**/static/**/*.{js,scss,xml}"]),
        ("eslint", ["eslint", "--no-error-on-unmatched-pattern", "--no-warn-ignored", "-c", catalogue.ESLINT_CONFIG,
                    "**/static/**/*.js"]),
    ]  # fmt: skip
    assert catalogue.commands("repository", "19.0", targets, "x") == [
        ("pre-commit", ["pre-commit", "run", "--all-files", "--show-diff-on-failure", "--color", "never"])
    ]
    with pytest.raises(ValueError):
        catalogue.commands("tests", "19.0", targets, "x")  # the tests run in Odoo's own image, not here


def test_the_image_recipe_pins_every_tool_and_carries_the_scripts() -> None:
    versions = catalogue.parse_versions(catalogue.DEFAULT_VERSIONS)
    recipe = catalogue.dockerfile(versions)
    for tool, version in versions.items():
        assert f"{tool}@{version}" in recipe or f"{tool}=={version}" in recipe
    assert "USER 65534:65534" in recipe and catalogue.INIMAGE in recipe
    assert catalogue.image_tag(versions).startswith("sudoo-checks:")
    assert catalogue.image_tag(versions) != catalogue.image_tag({**versions, "black": "1.0"})
