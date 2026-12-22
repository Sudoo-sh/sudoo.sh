"""Rules that name the cause of a failed step (core/failure_rules.py) and how they join "Why it failed"."""

from __future__ import annotations

import pytest

from sudoo.core import failure, failure_rules

CASES = [
    (
        "odoo_unmet_dependency",
        "2026-01-01 10:00:00,000 7 WARNING db odoo.modules.graph: module sale_extra: Unmet dependencies: sale_base, crm_x",
        {"module": "sale_extra", "package": "sale_base, crm_x"},
    ),
    (
        "odoo_xml_parse_error",
        "odoo.tools.convert.ParseError: while parsing /mnt/extra-addons/shop/views/menu.xml:42, somewhere",
        {"file": "/mnt/extra-addons/shop/views/menu.xml", "line": "42"},
    ),
    (
        "odoo_external_id_missing",
        "ValueError: External ID not found in the system: shop.view_order_form",
        {"module": "shop", "file": "view_order_form"},
    ),
    (
        "python_syntax_error",
        'File "shop/models/order.py", line 17\n    def broken(:\n               ^\nSyntaxError: invalid syntax',
        {"file": "shop/models/order.py", "line": "17"},
    ),
    (
        "pip_no_matching_distribution",
        "ERROR: No matching distribution found for fancy-lib==9.9",
        {"package": "fancy-lib"},
    ),
    (
        "pip_no_matching_distribution",
        "ERROR: Could not find a version that satisfies the requirement other-lib>=3",
        {"package": "other-lib"},
    ),
    ("pip_conflict", "ERROR: ResolutionImpossible: for help visit the pip docs", {}),
    ("python_module_missing", "ModuleNotFoundError: No module named 'barcode_x'", {"package": "barcode_x"}),
    (
        "port_in_use",
        "Bind for 0.0.0.0:8069 failed: port is already allocated",
        {},
    ),
    ("access_csv_error", "ParseError: file shop/security/ir.model.access.csv could not be processed", {}),
    (
        "git_branch_not_found",
        "warning: Could not find remote branch v20_car_rent_demo to clone.\nfatal: Remote branch v20_car_rent_demo "
        "not found in upstream origin",
        {"branch": "v20_car_rent_demo"},
    ),
    ("git_branch_not_found", "fatal: couldn't find remote ref refs/heads/feature-x", {"branch": "feature-x"}),
    ("git_unreachable", "fatal: unable to access 'https://github.com/a/b/': Could not resolve host: github.com", {}),
    (
        "git_unreachable",
        "fatal: unable to access 'x': Failed to connect to github.com port 443: Network is unreachable",
        {},
    ),  # fmt: skip
    (
        "git_timeout",
        "fatal: unable to access 'x': Failed to connect to github.com port 443 after 130001 ms: Connection timed out",
        {},
    ),  # fmt: skip
    (
        "git_timeout",
        "error: RPC failed; curl 18 transfer closed with outstanding read data remaining\nfatal: early EOF",
        {},
    ),  # fmt: skip
    ("git_rate_limited", "fatal: unable to access 'x': The requested URL returned error: 429", {}),
    ("git_rate_limited", "error: RPC failed; HTTP 502 curl 22 The requested URL returned error: 502", {}),
    ("git_rate_limited", "remote: API rate limit exceeded for installation ID 1.", {}),
    ("git_auth", "remote: Repository not found.\nfatal: repository 'https://github.com/a/b/' not found", {}),
    ("git_auth", "fatal: Authentication failed for 'https://github.com/a/b/'", {}),
    ("git_auth", "fatal: could not read Username for 'https://github.com': terminal prompts disabled", {}),
    ("git_empty", "warning: You appear to have cloned an empty repository.", {}),
    ("git_empty", "error: src refspec main does not match any", {}),
]


@pytest.mark.parametrize(("rule_id", "line", "captured"), CASES)
def test_each_rule_matches_its_sample_and_captures(rule_id: str, line: str, captured: dict[str, str]) -> None:
    found = failure_rules.match(line.splitlines())
    assert found is not None
    assert found["id"] == rule_id
    assert found["captured"] == captured or set(captured) <= set(found["captured"])  # type: ignore[arg-type]
    for key, value in captured.items():
        assert found["captured"][key] == value  # type: ignore[index]
    assert found["title"] and found["explanation"] and found["fix"]


@pytest.mark.parametrize(
    "line",
    [
        "Everything worked",
        'File "shop/models/order.py", line 17, in compute\n    value = 1 / 0\nZeroDivisionError: division by zero',
        "WARNING odoo.modules.graph: module shop: loaded",
    ],
)
def test_ordinary_lines_and_other_tracebacks_match_no_rule(line: str) -> None:
    assert failure_rules.match(line.splitlines()) is None


def test_every_rule_id_is_unique_and_has_text() -> None:
    ids = [rule.id for rule in failure_rules.RULES]
    assert len(ids) == len(set(ids))
    assert all(rule.title and rule.explanation and rule.fix for rule in failure_rules.RULES)


def test_describe_adds_the_rule_and_keeps_the_rest() -> None:
    log = "\n== Install requirements\n$ pip install -r requirements.txt\nERROR: No matching distribution found for fancy-lib\n"
    described = failure.describe("Install requirements", "Step failed", log)
    assert described["kind"] == "requirements"
    assert described["rule"]["id"] == "pip_no_matching_distribution"
    assert described["rule"]["captured"]["package"] == "fancy-lib"
    assert any("fancy-lib" in line for line in described["details"])


def test_describe_without_a_known_cause_has_no_rule_key() -> None:
    described = failure.describe("Start Odoo", "Step failed", "\n== Start Odoo\nsomething odd happened\n")
    assert "rule" not in described
    assert described["kind"] == "other"


def test_captured_values_are_cleaned_of_server_paths_and_tokens() -> None:
    log = (
        "\n== Install\nodoo.tools.convert.ParseError: while parsing "
        "/opt/sudoo/instances/abc/addons/shop/views/a.xml:7, ghp_" + "A" * 30 + "\n"
    )
    found = failure.describe("Install", "failed", log)["rule"]
    assert found["captured"]["file"] == "shop/views/a.xml"
    assert "ghp_" not in str(found)


def test_the_panel_english_text_is_the_servers_text() -> None:
    """web/src/i18n/failure.ts holds the same English as the rules (the Arabic is keyed by the same ids)."""
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "web/src/i18n/failure.ts").read_text(encoding="utf-8")
    english = source.split("const ar: typeof en")[0]
    arabic = source.split("const ar: typeof en")[1]
    for rule in failure_rules.RULES:
        assert f"{rule.id}: {{" in english and f"{rule.id}: {{" in arabic
        for text in (rule.title, rule.explanation, rule.fix):
            assert text in english.replace('\\"', '"'), (rule.id, text)


def test_the_card_can_point_at_the_matched_line_of_the_shown_excerpt() -> None:
    log = (
        "\n== Install requirements\n$ pip install -r requirements.txt\nCollecting a\n"
        "ERROR: No matching distribution found for fancy-lib\nERROR: other\n"
    )
    described = failure.describe("Install requirements", "Step failed", log)
    line = described["rule"]["excerpt_line"]
    assert "No matching distribution" in described["details"][line - 1]
    assert "matched" not in described["rule"]  # internal only


def test_no_excerpt_line_when_the_matched_text_is_not_among_the_shown_lines() -> None:
    log = "\n== Start\nWARNING odoo.modules.graph: module a: Unmet dependencies: b\nERROR odoo: failed x\n"
    described = failure.describe("Start", "Step failed", log)
    assert described["rule"]["id"] == "odoo_unmet_dependency"
    assert "excerpt_line" not in described["rule"]


def test_a_rule_replaces_the_older_pattern_hint_so_one_failure_names_one_cause() -> None:
    from sudoo.core import hints

    for log in (
        "Traceback (most recent call last):\nModuleNotFoundError: No module named 'barcode'\n",
        "odoo.tools.convert.ParseError: while parsing /mnt/extra-addons/shop/views/menu.xml:42, somewhere\nXMLSyntaxError: bad\n",
    ):
        old = hints.friendly_hint(log)
        d = failure.describe("Update", old, log)
        assert "rule" in d
        assert d["reason"] == f"{d['rule']['title']}. {d['rule']['explanation']}"
        assert d["reason"] != old
        assert hints.GENERAL_HINT not in d["reason"]


def test_a_reason_that_is_not_a_pattern_hint_is_kept_next_to_a_rule() -> None:
    log = "ModuleNotFoundError: No module named 'barcode'\n"
    d = failure.describe("Update", "The update failed and was put back.", log)
    assert d["reason"] == "The update failed and was put back."
    assert d["rule"]["id"] == "python_module_missing"


def test_without_a_rule_the_older_hint_stays_exactly() -> None:
    from sudoo.core import hints

    log = "No space left on device\n"
    old = hints.friendly_hint(log)
    d = failure.describe("Update", old, log)
    assert "rule" not in d and d["reason"] == old


def test_without_a_rule_or_a_hint_the_last_line_is_the_reason() -> None:
    from sudoo.core import hints

    log = "something unrecognisable happened\n"
    d = failure.describe("Update", hints.friendly_hint(log), log)
    assert "rule" not in d and d["reason"].startswith('The step "Update" stopped because of an error')
    assert d["technical"] == "something unrecognisable happened"


def test_a_step_s_own_explanation_wins_over_a_rule() -> None:
    from sudoo.core import hints

    log = "ModuleNotFoundError: No module named 'barcode'" + hints.panel_hint("The disk is full.")
    d = failure.describe("Update", hints.friendly_hint(log), log)
    assert "rule" not in d and d["reason"] == "The disk is full."


def test_without_the_log_the_cause_keeps_its_text_but_not_what_it_captured() -> None:
    """Someone who may not read a branch's logs sees which cause it was, never the module, file or line it named."""
    from sudoo.web.v1.resources import failure_resource, failure_without_log

    log = "\n== Install requirements\nModuleNotFoundError: No module named 'secret_pkg'\n"
    shown = failure_resource(failure.describe("Install requirements", "Step failed", log))
    assert shown is not None and shown["rule"]["captured"] == {"package": "secret_pkg"}
    hidden = failure_without_log(shown)
    assert hidden["details"] == [] and hidden["repository"] is None
    assert hidden["rule"]["id"] == shown["rule"]["id"] and hidden["rule"]["title"] == shown["rule"]["title"]
    assert hidden["rule"]["captured"] == {} and "excerpt_line" not in hidden["rule"]
    assert "secret_pkg" not in str({k: v for k, v in hidden.items() if k != "reason"})
    assert failure_without_log(None) is None


@pytest.mark.parametrize(
    "line",
    [
        "Error response from daemon: all predefined address pools have been fully subnetted",
        "Network odoo-example_default Error all predefined address pools have been fully subnetted",
        "Error response from daemon: could not find an available, non-overlapping IPv4 address pool among the defaults "
        "to assign to the network",
    ],
)
def test_instance_creation_explains_docker_pool_exhaustion(line: str) -> None:
    from sudoo.core import hints

    found = failure.describe("Starting Odoo", hints.GENERAL_HINT, f"\n== Starting Odoo\n{line}\n")
    assert found["reason"].startswith("This server has no room for more instance networks")
    assert found["rule"]["id"] == "docker_network_pool_exhausted"
    rule = found["rule"]
    assert "administrator" in rule["fix"]
    assert not any(word in f"{rule['title']} {rule['explanation']} {rule['fix']}".lower()
                   for word in ("docker", "subnet", "sudo"))  # fmt: skip
    assert failure.kept_lines(f"\n== Starting Odoo\n{line}\n", 5)
